"""Seibu Railway: the timetable pages of the official website, read page by page and turned into a GTFS timetable.

The pages are invented (`tests/seibu_pages.py`): the structure of the website's, with trains and times made up."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date, datetime
from email.utils import formatdate
from functools import partial

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.public_transport import journeys
from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.coordinator import load_networks
from custom_components.public_transport.providers import (
    PROVIDERS,
    ProviderRateLimitError,
    create_provider,
    journey_networks,
    station_pages,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.gtfs import GtfsStatic
from custom_components.public_transport.providers.gtfs_build import Call
from custom_components.public_transport.providers.gtfs_jp import NETWORKS as GTFS_JP_NETWORKS
from custom_components.public_transport.providers.japan import japan_holidays
from custom_components.public_transport.providers.odpt import KEY_PARAM
from custom_components.public_transport.providers.odpt import NETWORKS as ODPT_NETWORKS
from custom_components.public_transport.providers.seibu import LINES, NETWORK, STATIONS, SeibuProvider
from custom_components.public_transport.providers.station_pages import Page, PageData, StationPagesProvider

from .journey_data import zip_bytes
from .seibu_pages import BY_NAME, REVISION, Piece, Site, clock, html, mock_site, page_of, trains, url_of
from .test_journey_entry import _step, entity_id, requested, setup

KEY = "test-key"
KONAN = GTFS_JP_NETWORKS[0]
METRO = ODPT_NETWORKS[1]
KEY_OF = "seibu:seibu"


@pytest.fixture(autouse=True)
def fresh(hass, tmp_path, monkeypatch):
    """Each test reads into its own folder, with no delay between two requests, and nothing kept in memory."""
    hass.config.config_dir = str(tmp_path)
    monkeypatch.setattr(StationPagesProvider, "request_interval", 0.0)
    caches = (
        gtfs_module._STATIC,
        gtfs_module._LOCKS,
        journeys._NETWORKS,
        journeys._WALKS,
        station_pages._STORES,
        station_pages._SITES,
        station_pages._FAILED,
    )
    for cache in caches:
        cache.clear()
    yield
    for cache in caches:
        cache.clear()


def provider_for(hass, tmp_path, *, language: str | None = "en", key: str | None = None) -> SeibuProvider:
    return create_provider(
        "seibu",
        async_get_clientsession(hass),
        key,
        network=NETWORK.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language=language,
    )


def pages_requested(aioclient_mock) -> set[tuple[str, str]]:
    """The (code, direction) of the pages asked for (the requests to the site of Seibu)."""
    found = set()
    for call in aioclient_mock.mock_calls:
        if call[1].host != "seibu.ekitan.com":
            continue
        parts = call[1].path.rstrip("/").split("/")
        assert dict(call[1].query) == {"dw": "0"}
        found.add((parts[-2], parts[-1].removeprefix("d")))
    return found


def minutes_from_now(moment: datetime) -> float:
    return (moment - dt_util.now()).total_seconds() / 60


def reader() -> SeibuProvider:
    """A provider with no session: for what reads and joins pages, with nothing on the network."""
    return SeibuProvider.__new__(SeibuProvider)


def trains_of(site: Site) -> list[station_pages.PageTrip]:
    pages = {page: PageData(0.0, "2025-03-15", rows) for page, rows in site.rows.items()}
    return reader().assemble(pages)


def assemble(site: Site) -> dict[str, station_pages.PageTrip]:
    """The trains of some pages, by their number and day type."""
    return {f"{trip.number}/{trip.service}": trip for trip in trains_of(site)}


def seen(trip: station_pages.PageTrip) -> list[tuple[str, int]]:
    """The (station, minute of the day) of the calls of a train, the estimated arrival marked with a sign."""
    names = {s.id: s.name for s in STATIONS}
    return [(names[call.station] + ("" if call.board else "*"), call.departure // 60) for call in trip.calls]


def at(hours: int, minutes: int) -> int:
    return hours * 60 + minutes


# ── The stations and the lines ──────────────────────────────────────────────────────────────────────────────────────
def test_the_stations_and_lines_are_consistent() -> None:
    assert len(STATIONS) == 92
    assert len({s.id for s in STATIONS}) == len({s.name for s in STATIONS}) == 92
    # Where the stations are is known for all of them (Wikidata), the English name too; the kana but for one.
    assert all(s.latitude and s.longitude and s.en for s in STATIONS)
    assert min(s.latitude for s in STATIONS) > 35.6 and max(s.latitude for s in STATIONS) < 36.1
    assert min(s.longitude for s in STATIONS) > 139.0 and max(s.longitude for s in STATIONS) < 139.8
    assert [s.name for s in STATIONS if not s.kana] == ["練馬"]
    ids = {s.id for s in STATIONS}
    pages = [Page(stop.code, digit) for line in LINES for stop in line.stops for digit in (stop.up, stop.down) if digit]
    assert (len(LINES), len(pages), len(set(pages))) == (12, 189, 189)
    assert {stop.station for line in LINES for stop in line.stops} == ids
    assert all(digit in ("", "1", "2") for line in LINES for stop in line.stops for digit in (stop.up, stop.down))
    assert len({stop.code for line in LINES for stop in line.stops}) == 105
    # Every station of a line has a page one way at least, and the ends of a line, but Agano, one way only.
    assert all(stop.up or stop.down for line in LINES for stop in line.stops)
    assert [(line.id, line.stops[0].station) for line in LINES if line.stops[0].up] == [("2", BY_NAME["吾野"].id)]


def test_seibu_is_a_provider_of_journeys() -> None:
    assert issubclass(SeibuProvider, StationPagesProvider)
    assert PROVIDERS["seibu"] is SeibuProvider
    assert SeibuProvider.journeys and SeibuProvider.needs_network and SeibuProvider.api_key_mode == "optional"
    assert SeibuProvider.networks == (NETWORK,)
    assert not NETWORK.realtime_urls and not NETWORK.alerts_urls
    assert ("seibu", "seibu") in [(c.id, n.id) for c, n in journey_networks()]
    assert "seibu.ekitan.com" in SeibuProvider.__new__(SeibuProvider).attribution


# ── Reading a page ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_page_is_read() -> None:
    rows = [
        ["9990110-1000-9001", "0", "4:57", "準急", "西武新宿"],
        ["9990110-1002-9003_2", "1", "0:05", "特急ちちぶ", "西武秩父"],
    ]
    assert reader().parse_page(html(rows)) == ("2025-03-15", rows)
    # No revision date on the page: none kept.
    bare = html(rows).replace(f'<div class="ekrevisiondate"><span>{REVISION}</span></div>', "")
    assert reader().parse_page(bare) == ("", rows)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<html><body>Service unavailable</body></html>",
        html([]),
        # An item that cannot be read makes the page unreadable, whatever the others.
        html([["9990110-1000-9001", "0", "4:57", "準急", "西武新宿"]]).replace("ekldeptime", "ekldeparture"),
        html([["9990110-1000-9001", "0", "25:10", "準急", "西武新宿"]]),
        html([["9990110-1000-9001", "3", "5:10", "準急", "西武新宿"]]),
        html([["abc", "0", "5:10", "準急", "西武新宿"]]),
        html([["9990110-1000-9001", "0", "5:10", "", "西武新宿"]]),
    ],
)
def test_a_page_that_cannot_be_read(text: str) -> None:
    assert reader().parse_page(text) is None


def test_the_hours_after_midnight_belong_to_the_day_before() -> None:
    site = Site().add(
        Piece(
            "5",
            "down",
            "9990100-2000-8001",
            (("田無", "23:50"), ("花小金井", "23:55"), ("小平", "0:02"), ("久米川", "0:10")),
            "本川越",
        )
    )
    trip = assemble(site)["8001/weekday"]
    assert seen(trip) == [("田無", at(23, 50)), ("花小金井", at(23, 55)), ("小平", at(24, 2)), ("久米川", at(24, 10))]
    assert trip.calls[-1].departure == 24 * 3600 + 10 * 60
    # Both kinds of day have it, each its own.
    assert {key.split("/")[1] for key in assemble(site)} == {"weekday", "holiday"}


def test_the_type_the_destination_and_the_number_are_kept() -> None:
    trip = assemble(
        Site().add(Piece("5", "down", "9990100-2000-8001", (("田無", "9:00"), ("小平", "9:05")), "本川越", "急行"))
    )
    one = trip["8001/weekday"]
    assert (one.headsign, one.headsign_en, one.number, one.line, one.direction) == (
        "急行 本川越",
        "Express Hon-Kawagoe",
        "8001",
        "5",
        0,
    )
    # A semi-express that runs local in the Tokyo Metro territory: the type of Seibu's own.
    other = assemble(
        Site().add(
            Piece(
                "1",
                "up",
                "9990110-2000-8002",
                (("所沢", "9:00"), ("秋津", "9:03")),
                "新木場",
                "準急:東京メトロ線内各停",
            )
        )
    )
    assert (other["8002/weekday"].headsign, other["8002/weekday"].headsign_en, other["8002/weekday"].direction) == (
        "準急 新木場",
        "Semi-Express 新木場",
        1,
    )


# ── Joining the trains ──────────────────────────────────────────────────────────────────────────────────────────────
def through_trains(*, second_number: str = "7001") -> Site:
    """From Tokorozawa to Nerima on the Ikebukuro line and on to Kotake-mukaihara on the Yurakucho line (the identifier
    changes at Nerima), and a train the other way (Kotake-mukaihara to Nerima, with the time the stretch takes)."""
    return Site().add(
        Piece(
            "1",
            "up",
            "9990110-1000-7001",
            (("所沢", "8:00"), ("石神井公園", "8:10"), ("練馬", "8:18")),
            "小竹向原",
            "準急",
        ),
        Piece("3", "up", f"9990110-1002-{second_number}", (("練馬", "8:18"), ("新桜台", "8:21")), "小竹向原", "準急"),
        Piece(
            "3",
            "down",
            "9990100-3000-7100",
            (("小竹向原", "9:00"), ("新桜台", "9:03"), ("練馬", "9:06")),
            "所沢",
            "準急",
        ),
    )


def test_the_pieces_of_a_train_are_joined_across_a_change_of_identifier() -> None:
    trips = assemble(through_trains())
    # One train: the pieces of the two lines, with the junction once; and its arrival at the destination, which no
    # page shows, from the other way's running time (3 minutes) plus one.
    assert seen(trips["7001/weekday"]) == [
        ("所沢", at(8, 0)),
        ("石神井公園", at(8, 10)),
        ("練馬", at(8, 18)),
        ("新桜台", at(8, 21)),
        ("小竹向原*", at(8, 25)),
    ]
    trip = trips["7001/weekday"]
    assert [c.board for c in trip.calls] == [True, True, True, True, False]
    assert (trip.line, trip.number, trip.headsign) == ("1", "7001", "準急 小竹向原")
    assert "7100/weekday" in trips


def test_another_number_is_another_train() -> None:
    trips = assemble(through_trains(second_number="7002"))
    assert seen(trips["7001/weekday"])[-1][0] == "練馬"
    assert seen(trips["7002/weekday"]) == [("練馬", at(8, 18)), ("新桜台", at(8, 21)), ("小竹向原*", at(8, 25))]


@pytest.mark.parametrize(
    ("ident", "destination", "later"),
    [
        ("9990110-1010-7001", "小竹向原", "8:21"),  # the middle is too far from the first one's
        ("9990111-1002-7001", "小竹向原", "8:21"),  # another direction
        ("9990110-1002-7001", "所沢", "8:21"),  # another destination
        ("9990110-1002-7001", "小竹向原", "9:30"),  # more than an hour later
        ("9990110-1002-7001", "小竹向原", "8:10"),  # before
    ],
)
def test_pieces_that_are_not_the_same_train(ident: str, destination: str, later: str) -> None:
    site = Site().add(
        Piece("1", "up", "9990110-1000-7001", (("所沢", "8:00"), ("練馬", "8:18")), "小竹向原"),
        Piece("3", "up", ident, (("新桜台", later),), destination),
    )
    assert len([trip for trip in trains_of(site) if trip.service == "weekday"]) == 2


def test_a_train_that_stops_at_the_same_station_twice_is_two_trains() -> None:
    site = Site().add(
        Piece("1", "up", "9990110-1000-7001", (("所沢", "8:00"), ("練馬", "8:18")), "池袋"),
        Piece("1", "down", "9990110-1001-7001", (("練馬", "8:30"), ("所沢", "8:50")), "池袋"),
    )
    assert len([trip for trip in trains_of(site) if trip.service == "weekday"]) == 2


def test_the_arrival_at_the_destination_is_estimated_or_not() -> None:
    # A train that ends at Nerima: from the 6 minutes trains take from Ishii-koen to Nerima... here the stretch before
    # (Nakamurabashi to Nerima: 2 minutes, by a train that goes on).
    site = Site().add(
        Piece("1", "up", "9990110-1000-7001", (("中村橋", "8:00"),), "練馬", "各駅停車"),
        Piece("1", "up", "9990110-1000-7002", (("中村橋", "8:10"), ("練馬", "8:12")), "池袋", "各駅停車"),
        Piece("1", "up", "9990110-1000-7003", (("中村橋", "8:20"), ("練馬", "8:24")), "池袋", "急行"),
        Piece("1", "up", "9990110-1000-7004", (("中村橋", "8:30"),), "練馬", "急行"),
        Piece("1", "up", "9990110-1000-7005", (("中村橋", "8:40"),), "池袋", "各駅停車"),
        Piece("1", "up", "9990110-1000-7006", (("中村橋", "8:50"),), "飯能", "各駅停車"),
    )
    trips = assemble(site)
    # The running time of the same type of train, else of any type.
    assert seen(trips["7001/weekday"]) == [("中村橋", at(8, 0)), ("練馬*", at(8, 2))]
    assert seen(trips["7004/weekday"]) == [("中村橋", at(8, 30)), ("練馬*", at(8, 34))]
    # A train that goes on, one with a destination out of the pages' stretch: the departures, nothing guessed.
    assert seen(trips["7005/weekday"]) == [("中村橋", at(8, 40))]
    assert seen(trips["7006/weekday"]) == [("中村橋", at(8, 50))]


def test_a_train_that_goes_on_to_the_metro_arrives_where_it_leaves_seibu() -> None:
    def leaving(number: str, kind: str, *calls: tuple[str, str]) -> Piece:
        return Piece("3", "up", f"9990310-1000-{number}", calls, "新木場", kind)

    site = Site().add(
        leaving("9001", "各駅停車", ("練馬", "9:00"), ("新桜台", "9:03")),
        leaving("9002", "Ｆライナー", ("練馬", "9:10")),
        leaving("9003", "Ｓ−ＴＲＡＩＮ", ("練馬", "9:20")),
        Piece("3", "down", "9990320-1000-9004", (("小竹向原", "10:00"), ("新桜台", "10:02")), "保谷"),
        Piece("3", "down", "9990320-1000-9006", (("小竹向原", "10:10"),), "保谷", "快速"),
        Piece("1", "down", "9990320-1002-9006", (("練馬", "10:15"), ("石神井公園", "10:19")), "保谷", "快速"),
        # On the Ikebukuro line only, nothing says yet that it leaves Seibu there.
        Piece("1", "up", "9990110-1000-9005", (("石神井公園", "9:30"),), "新木場"),
    )
    trains = {trip.number: trip.calls[-1] for trip in trains_of(site)}
    assert trains["9001"] == Call("2121", at(9, 6) * 60, at(9, 6) * 60, board=False)
    assert trains["9002"].station == "2121" and trains["9002"].departure == at(9, 16) * 60
    assert trains["9003"].board and trains["9005"].board


def test_a_partial_reading_keeps_the_departures_of_every_train() -> None:
    """Pages of two stations only: each train is seen there, or at one of them, never joined to another."""
    site = Site().add(
        Piece("1", "down", "9990110-1000-9001", (("石神井公園", "8:00"), ("所沢", "8:21")), "飯能"),
        Piece("1", "down", "9990110-1000-9002", (("石神井公園", "8:30"),), "所沢"),
        Piece("1", "down", "9990110-1000-9003", (("所沢", "8:40"),), "飯能"),
    )
    trips = assemble(site)
    assert seen(trips["9001/weekday"]) == [("石神井公園", at(8, 0)), ("所沢", at(8, 21))]
    # Ends at Tokorozawa, which is not on the page of this train: its arrival, from the 21 minutes the other train took.
    assert seen(trips["9002/weekday"]) == [("石神井公園", at(8, 30)), ("所沢*", at(8, 51))]
    assert seen(trips["9003/weekday"]) == [("所沢", at(8, 40))]


# ── The days ────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_national_holidays() -> None:
    assert sorted(japan_holidays(2026)) == [
        date(2026, m, d)
        for m, d in (
            (1, 1), (1, 12), (2, 11), (2, 23), (3, 20), (4, 29), (5, 3), (5, 4), (5, 5), (5, 6), (7, 20), (8, 11),
            (9, 21), (9, 22), (9, 23), (10, 12), (11, 3), (11, 23),
        )
    ]  # fmt: skip
    # A Sunday holiday moves to the Monday (March 2027), a day between two holidays is one (September 2026).
    assert date(2027, 3, 22) in japan_holidays(2027)
    assert date(2026, 9, 22) in japan_holidays(2026)
    assert date(2027, 1, 11) in japan_holidays(2027)
    assert len(japan_holidays(2027)) == 17


async def test_the_weekdays_and_the_days_off(hass, aioclient_mock, tmp_path, monkeypatch) -> None:
    """The weekday timetable runs on weekdays that are not national holidays; the other on Saturdays, Sundays and
    holidays (Seibu's 土休日)."""
    monkeypatch.setattr(station_pages, "_wall", lambda: datetime(2026, 12, 23, 12, 0).timestamp())
    site = Site().add(
        Piece("5", "down", "9990100-2000-8001", (("田無", "9:00"), ("小平", "9:05")), "本川越", days=("0",))
    )
    site.add(Piece("5", "down", "9990100-2001-8002", (("田無", "9:10"), ("小平", "9:15")), "本川越", days=("1",)))
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    stop = (await provider.search_stops("田無"))[0]
    provider.follow([stop])
    static = await provider.timetable()
    services = {trip_id: trip[1] for trip_id, trip in static.trips.items() if not trip_id.startswith("map-")}
    assert set(services.values()) == {"HOLIDAY", "WEEKDAY"}
    # Monday January 11, 2027 is Coming-of-Age Day; the Tuesday after, a weekday; and a Saturday; a Sunday.
    assert not static.runs("WEEKDAY", date(2027, 1, 11)) and static.runs("HOLIDAY", date(2027, 1, 11))
    assert static.runs("WEEKDAY", date(2027, 1, 12)) and not static.runs("HOLIDAY", date(2027, 1, 12))
    assert static.runs("HOLIDAY", date(2027, 1, 16)) and not static.runs("WEEKDAY", date(2027, 1, 16))
    assert static.runs("HOLIDAY", date(2027, 1, 17)) and not static.runs("WEEKDAY", date(2027, 1, 17))
    # The year end: the holiday timetable from Wednesday, December 30 to January 3.
    for day in (date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3)):
        assert static.runs("HOLIDAY", day) and not static.runs("WEEKDAY", day)
    assert static.runs("WEEKDAY", date(2026, 12, 29)) and static.runs("WEEKDAY", date(2027, 1, 4))
    # Christmas Eve is a Thursday: weekday. The holiday exceptions cover more than a year.
    assert static.runs("WEEKDAY", date(2026, 12, 24)) and static.runs("WEEKDAY", date(2028, 1, 14))


# ── No page before a station is chosen ──────────────────────────────────────────────────────────────────────────────
async def test_the_search_needs_no_page(hass, aioclient_mock, tmp_path) -> None:
    provider = provider_for(hass, tmp_path)
    await provider.prepare()
    for query in ("tokorozawa", "所沢", "ところざわ", "TOKOROZAWA"):
        found = await provider.search_stops(query)
        # The stations of the same name: Nishi-Tokorozawa and Shin-Tokorozawa too, by their own names.
        assert [s.name for s in found if s.name in ("Tokorozawa", "所沢")] != []
    [stop] = [s for s in await provider.search_stops("Tokorozawa") if s.name == "Tokorozawa"]
    assert (stop.id, stop.mode) == (BY_NAME["所沢"].id, "train")
    assert (stop.latitude, stop.longitude) == (BY_NAME["所沢"].latitude, BY_NAME["所沢"].longitude)
    lines = await provider.lines_at_stop(stop)
    assert [line.short_name for line in lines] == ["Ikebukuro Line", "Seibu Shinjuku Line"]
    assert await provider.served_lines([stop]) == {stop.key: ["Ikebukuro Line", "Seibu Shinjuku Line"]}
    assert aioclient_mock.call_count == 0
    assert (tmp_path / "seibu.zip").is_file()
    # In Japanese, the names as written.
    japanese = provider_for(hass, tmp_path, language="ja")
    [found] = [s for s in await japanese.search_stops("所沢") if s.name == "所沢"]
    assert sorted(line.short_name for line in await japanese.lines_at_stop(found)) == ["新宿線", "池袋線"]
    assert aioclient_mock.call_count == 0


# ── Departures of a station ─────────────────────────────────────────────────────────────────────────────────────────
async def test_the_departures_of_a_followed_station(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    provider.follow([stop])
    result = (await provider.departures([stop]))[stop.key]
    first = result[0]
    assert (first.line, first.destination, first.train_number, first.realtime) == (
        "Ikebukuro Line",
        "Local Hannō",
        "9001",
        False,
    )
    assert 9 <= minutes_from_now(first.departure) <= 10.1
    assert [d.train_number for d in result] == ["9001", "9031"]
    # Both directions of the station, and nothing else.
    assert pages_requested(aioclient_mock) == {("235-9", "1"), ("235-9", "2")}
    assert all(call[3]["User-Agent"].startswith("ha-public-transport") for call in aioclient_mock.mock_calls)
    # Asked again: nothing is read again.
    aioclient_mock.mock_calls.clear()
    await provider.departures([stop])
    assert aioclient_mock.call_count == 0


async def test_two_entries_of_a_company_share_the_pages(hass, aioclient_mock, tmp_path) -> None:
    """A station added later reads its own pages only, and the pages of the first stay in the timetable."""
    mock_site(aioclient_mock, Site().add(*trains(10)))
    first, second = provider_for(hass, tmp_path), provider_for(hass, tmp_path)
    [shakujii] = [s for s in await first.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    [tokorozawa] = [s for s in await second.search_stops("Tokorozawa") if s.name == "Tokorozawa"]
    first.follow([shakujii])
    await first.departures([shakujii])
    assert pages_requested(aioclient_mock) == {("235-9", "1"), ("235-9", "2")}
    aioclient_mock.mock_calls.clear()
    second.follow([tokorozawa])
    await second.departures([tokorozawa])
    # Tokorozawa is on two lines: its four pages, and none of Shakujii-koen's.
    assert pages_requested(aioclient_mock) == {("235-16", "1"), ("235-16", "2"), ("238-21", "1"), ("238-21", "2")}
    # The first one's pages are still there, and its station still has its trains (the zip holds both).
    again = (await first.departures([shakujii]))[shakujii.key]
    assert [d.train_number for d in again] == ["9001", "9031"]
    assert len(list((tmp_path / "seibu.pages").glob("*_*.json"))) == 6
    assert aioclient_mock.call_count == 4


# ── Polite reading ──────────────────────────────────────────────────────────────────────────────────────────────────
async def test_one_request_at_a_time_and_two_seconds_apart(hass, aioclient_mock, tmp_path, monkeypatch) -> None:
    """Whatever the entries: the same clock for all of them."""
    now = [100.0]
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(station_pages, "_clock", lambda: now[0])
    monkeypatch.setattr(station_pages, "_sleep", sleep)
    monkeypatch.setattr(StationPagesProvider, "request_interval", 2.0)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    first, second = provider_for(hass, tmp_path), provider_for(hass, tmp_path)
    [shakujii] = [s for s in await first.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    [tokorozawa] = [s for s in await second.search_stops("Tokorozawa") if s.name == "Tokorozawa"]
    first.follow([shakujii])
    second.follow([tokorozawa])
    await asyncio.gather(first.departures([shakujii]), second.departures([tokorozawa]))
    # Six requests in all, five waits of two seconds: the second entry went on from the first one's last request.
    assert aioclient_mock.call_count == 6
    assert sleeps == [2.0] * 5


async def test_a_refusal_stops_the_reading_for_a_day(hass, aioclient_mock, tmp_path, monkeypatch, caplog) -> None:
    """403: the page read before stays, no more request goes to the site, even after a restart, for 24 hours."""
    wall = [datetime(2026, 12, 23, 9, 0).timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    mock_site(aioclient_mock, Site().add(*trains(10)), {page_of("1", "石神井公園", "down"): {"status": 403}})
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    provider.follow([stop])
    with caplog.at_level(logging.WARNING):
        result = await provider.departures([stop])
    # The up page (read first) is kept; the refused one is not read; nothing invented.
    assert pages_requested(aioclient_mock) == {("235-9", "1"), ("235-9", "2")}
    assert [d.train_number for d in result[stop.key]] == ["9999"]
    assert "HTTP 403" in caplog.text and "Nothing works around the refusal" in caplog.text
    # Not another request, for any station, while the day lasts.
    aioclient_mock.mock_calls.clear()
    other = provider_for(hass, tmp_path)
    [tokorozawa] = [s for s in await other.search_stops("Tokorozawa") if s.name == "Tokorozawa"]
    other.follow([tokorozawa])
    await other.departures([tokorozawa])
    with pytest.raises(ProviderRateLimitError, match="refused the requests"):
        await other.read_pages()
    # A restart forgets the memory, not the refusal.
    for cache in (station_pages._STORES, station_pages._SITES, gtfs_module._STATIC):
        cache.clear()
    restarted = provider_for(hass, tmp_path)
    restarted.follow([tokorozawa])
    await restarted.departures([tokorozawa])
    assert aioclient_mock.call_count == 0
    # A day later it reads again.
    wall[0] += 86400 + 60
    await restarted.departures([tokorozawa])
    assert pages_requested(aioclient_mock) == {("235-16", "1"), ("235-16", "2"), ("238-21", "1"), ("238-21", "2")}


async def test_too_many_requests_and_retry_after(hass, aioclient_mock, tmp_path, monkeypatch, caplog) -> None:
    """429 as well; `Retry-After` is followed when it asks for longer than a day, as seconds or as a date."""
    wall = [datetime(2026, 12, 23, 9, 0).timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    for value, hours in (("172800", 48), (formatdate(wall[0] + 3 * 86400, usegmt=True), 72), ("60", 24), ("soon", 24)):
        aioclient_mock.clear_requests()
        aioclient_mock.get(url_of(page_of("1", "石神井公園", "up")), status=429, headers={"Retry-After": value})
        for cache in (station_pages._STORES, station_pages._SITES):
            cache.clear()
        folder = tmp_path / value.replace(" ", "").replace(":", "")[:8]
        provider = provider_for(hass, folder)
        [stop] = [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
        provider.follow([stop])
        with caplog.at_level(logging.ERROR):
            await provider.departures([stop])
        store = provider._store()
        assert store.blocked_until == pytest.approx(wall[0] + hours * 3600, abs=2), value
        assert f"No page is read from it for {hours} hours" in caplog.text
        assert "HTTP 429" in caplog.text
        assert aioclient_mock.call_count == 1


async def test_a_page_in_failure_or_that_changed_keeps_the_last_one(
    hass, aioclient_mock, tmp_path, monkeypatch, caplog
) -> None:
    """A page that cannot be read, or that shows no departure where it showed some: the last version stays, a
    warning says so, and no time is invented."""
    site = Site().add(*trains(10))
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    provider.follow([stop])
    before = [d.train_number for d in (await provider.departures([stop]))[stop.key]]
    assert before == ["9001", "9031"]
    page = page_of("1", "石神井公園", "down")
    store = provider._store()
    rows = list(store.pages[Page(page.code, page.direction)].rows)
    for answer in (
        {"status": 503},
        {"text": html([])},
        {"text": "<html><body>The site has changed</body></html>"},
        {"text": html([["9990110-1000-9001", "0", "99:99", "各駅停車", "飯能"]])},
    ):
        # A week later, the page is read again (and what failed lately is asked for again after an hour).
        for read in store.pages.values():
            read.at = datetime.now().timestamp() - 8 * 86400
        station_pages._FAILED.clear()
        aioclient_mock.clear_requests()
        mock_site(aioclient_mock, site, {page: answer})
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            await provider._load_static(refresh=True)
        assert pages_requested(aioclient_mock) >= {("235-9", "2")}, answer
        # The page and the timetable made from it are those of before.
        assert store.pages[Page(page.code, page.direction)].rows == rows, answer
        assert {trip[4] for trip in provider._static.trips.values()} >= {"9001", "9031"}, answer
        assert caplog.text, answer
    assert "keeping the last version" in caplog.text or "503" in caplog.text


async def test_pages_are_renewed_a_few_at_a_time_and_dropped_when_old(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    wall = [datetime.now().timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider = provider_for(hass, tmp_path)
    stops = [s for s in await provider.search_stops("Tokorozawa") if s.name == "Tokorozawa"]
    stops += [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    provider.follow(stops)
    await provider.departures(stops)
    assert aioclient_mock.call_count == 6
    # Seven days later, in the daily refresh: four of the six are read again, then the other two.
    aioclient_mock.mock_calls.clear()
    wall[0] += 7 * 86400 + 1
    await provider._load_static(refresh=True)
    assert aioclient_mock.call_count == 4
    wall[0] += 86400
    await provider._load_static(refresh=True)
    assert aioclient_mock.call_count == 6
    # Not read again before they are old: nothing the day after.
    wall[0] += 86400
    await provider._load_static(refresh=True)
    assert aioclient_mock.call_count == 6
    # A page not renewed for 30 days is no longer used: it is a page to read.
    wall[0] += 31 * 86400
    aioclient_mock.mock_calls.clear()
    await provider._load_static()
    assert aioclient_mock.call_count == 6


def test_a_page_whose_revision_stays_older_is_not_asked_for_again() -> None:
    now = 1_000_000.0
    store = station_pages._Store(None)
    # Read after the newer revision came out, or in the same reading: the site shows it so.
    store.pages = {
        Page("a", "1"): PageData(now, "2025-03-15", [["x"]]),
        Page("b", "1"): PageData(now - 7200, "2026-03-14", [["x"]]),
        Page("c", "1"): PageData(now - 7300, "2025-03-15", [["x"]]),
    }
    assert set(store.usable(now)) == set(store.pages)


def test_pages_of_another_revision_are_not_mixed() -> None:
    now = 1_000_000.0
    store = station_pages._Store(None)
    store.pages = {
        Page("a", "1"): PageData(now - 86400, "2025-03-15", [["x"]]),
        Page("b", "1"): PageData(now, "2026-03-14", [["x"]]),
        Page("c", "1"): PageData(now, "", [["x"]]),
        Page("d", "1"): PageData(now - 31 * 86400, "2026-03-14", [["x"]]),
    }
    assert set(store.usable(now)) == {Page("b", "1"), Page("c", "1")}


# ── The key ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_no_key_is_ever_sent_to_the_site(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider = provider_for(hass, tmp_path, key=KEY)
    [stop] = [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    provider.follow([stop])
    await provider.departures([stop])
    assert aioclient_mock.call_count == 2
    for call in aioclient_mock.mock_calls:
        assert KEY not in str(call[1]) and "consumerKey" not in str(call[1])
        assert set(call[3]) == {"User-Agent", "Accept"}
        assert KEY not in "".join(call[3].values())


# ── The journeys ────────────────────────────────────────────────────────────────────────────────────────────────────
def place(name: str, *stops: tuple[str, str]) -> journeys.Place:
    return journeys.Place(name, stops)


def seibu_place(name: str) -> journeys.Place:
    return place(name, (KEY_OF, BY_NAME[name].id))


async def plan(hass, providers, origin: journeys.Place, destination: journeys.Place) -> list[journeys.Journey]:
    networks, _ = await load_networks(hass, providers, scope=(origin, destination))
    return await hass.async_add_executor_job(
        partial(journeys.plan, networks, {}, origin.stops, destination.stops, dt_util.now(), count=3)
    )


def pages(line: str, way: str, *names: str) -> set[tuple[str, str]]:
    return {(page_of(line, name, way).code, page_of(line, name, way).direction) for name in names}


async def test_a_direct_journey_reads_the_pages_of_its_way_only(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider = provider_for(hass, tmp_path)
    await provider.prepare()
    found = await plan(hass, [provider], seibu_place("石神井公園"), seibu_place("所沢"))
    [train] = found[0].trains
    assert (train.network, train.line.short_name, train.origin, train.destination) == (
        KEY_OF,
        "Ikebukuro Line",
        "Shakujii-kōen",
        "Tokorozawa",
    )
    assert 9 <= minutes_from_now(train.departure) <= 10.1 and 30 <= minutes_from_now(train.arrival) <= 31.1
    # The eight stations from one to the other, toward the end of the line, and no other page.
    way = ("石神井公園", "大泉学園", "保谷", "ひばりケ丘", "東久留米", "清瀬", "秋津", "所沢")
    assert pages_requested(aioclient_mock) == pages("1", "down", *way)
    assert len(found) == 2


async def test_a_journey_with_a_change(hass, aioclient_mock, tmp_path) -> None:
    """From Tanashi on the Shinjuku line to Shakujii-koen on the Ikebukuro line: the change is at Tokorozawa."""
    site = Site().add(
        Piece(
            "5",
            "down",
            "9990100-2000-8001",
            tuple(
                (n, clock(10 + i * 3)) for i, n in enumerate(("田無", "花小金井", "小平", "久米川", "東村山", "所沢"))
            ),
            "本川越",
        ),
        Piece(
            "1",
            "up",
            "9990110-3000-8101",
            tuple(
                (n, clock(35 + i * 3))
                for i, n in enumerate(
                    ("所沢", "秋津", "清瀬", "東久留米", "ひばりケ丘", "保谷", "大泉学園", "石神井公園")
                )
            ),
            "池袋",
        ),
    )
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    found = await plan(hass, [provider], seibu_place("田無"), seibu_place("石神井公園"))
    assert [(t.line.short_name, t.origin, t.destination) for t in found[0].trains] == [
        ("Seibu Shinjuku Line", "Tanashi", "Tokorozawa"),
        ("Ikebukuro Line", "Tokorozawa", "Shakujii-kōen"),
    ]
    assert found[0].changes == 1
    shinjuku = ("田無", "花小金井", "小平", "久米川", "東村山", "所沢")
    ikebukuro = ("所沢", "秋津", "清瀬", "東久留米", "ひばりケ丘", "保谷", "大泉学園", "石神井公園")
    assert pages_requested(aioclient_mock) == pages("5", "down", *shinjuku) | pages("1", "up", *ikebukuro)


async def test_a_journey_with_another_network_of_japan(hass, aioclient_mock, tmp_path) -> None:
    """Seibu, then a walk and a change to an ODPT company (which has a key) that has a stop of the same name: only the
    pages toward the stations where the change can be made are read, and the key goes to the ODPT server alone."""
    nerima = BY_NAME["練馬"]
    stops = {"X": ("練馬", nerima.latitude, nerima.longitude), "Y": ("Delta", 35.0, 139.0)}
    aioclient_mock.get(
        METRO.gtfs_url,
        content=zip_bytes(stops, {"k1": ("Ginza", "DAILY", "Delta", [("X", clock(40)), ("Y", clock(60))])}),
    )
    way = ("石神井公園", "練馬高野台", "富士見台", "中村橋", "練馬")
    site = Site().add(
        Piece("1", "up", "9990110-3000-8101", tuple((n, clock(10 + i * 3)) for i, n in enumerate(way)), "池袋")
    )
    mock_site(aioclient_mock, site)
    seibu = provider_for(hass, tmp_path, key=KEY)
    metro = create_provider(
        "odpt",
        async_get_clientsession(hass),
        KEY,
        network=METRO.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="en",
    )
    origin, destination = seibu_place("石神井公園"), place("Delta", ("odpt:tokyo-metro", "Y"))
    found = await plan(hass, [seibu, metro], origin, destination)
    assert [(leg.kind, leg.origin, leg.destination) for leg in found[0].legs] == [
        ("train", "Shakujii-kōen", "Nerima"),
        ("walk", "Nerima", "練馬"),
        ("train", "練馬", "Delta"),
    ]
    assert pages_requested(aioclient_mock) == pages("1", "up", *way)
    # The key is in the ODPT address, and nowhere else.
    odpt = [call for call in aioclient_mock.mock_calls if call[1].host == "api.odpt.org"]
    assert [call[1].query[KEY_PARAM] for call in odpt] == [KEY]
    for call in aioclient_mock.mock_calls:
        if call not in odpt:
            assert KEY not in str(call[1]) and set(call[3]) <= {"User-Agent", "Accept"}


async def test_the_gateways_of_a_network(hass, aioclient_mock, tmp_path) -> None:
    """The stops a walk away from another timetable's: the same name within 800 m, or any within 400 m."""
    stops = {
        "X": ("練馬", BY_NAME["練馬"].latitude + 0.005, BY_NAME["練馬"].longitude),  # same name, 560 m
        "Y": ("Elsewhere", BY_NAME["所沢"].latitude + 0.003, BY_NAME["所沢"].longitude),  # 330 m
        "Z": ("Far", 35.0, 139.0),
    }
    aioclient_mock.get(
        KONAN.gtfs_url,
        content=zip_bytes(stops, {"k1": ("Konan", "DAILY", "Far", [("X", "08:00"), ("Z", "08:30"), ("Y", "08:40")])}),
    )
    konan = create_provider(
        "gtfs-jp",
        async_get_clientsession(hass),
        None,
        network=KONAN.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
    )
    static = await konan.timetable()
    assert journeys.gateways(reader().station_points(), [static]) == {BY_NAME["練馬"].id, BY_NAME["所沢"].id}
    assert journeys.gateways(reader().station_points(), []) == set()


def test_the_pages_of_a_way_are_the_map_alone() -> None:
    """The pages a journey needs come from the map of the lines, with no request."""
    where = reader().line_map

    def ids(*names: str) -> set[str]:
        return {BY_NAME[name].id for name in names}

    def found(origin: tuple[str, ...], destination: tuple[str, ...]) -> set[tuple[str, str]]:
        return {(p.code, p.direction) for p in where.pages_between(ids(*origin), ids(*destination))}

    way = (
        "練馬",
        "練馬高野台",
        "石神井公園",
        "大泉学園",
        "保谷",
        "ひばりケ丘",
        "東久留米",
        "清瀬",
        "秋津",
        "所沢",
        "中村橋",
        "富士見台",
    )
    # Toward the end of the line from Nerima to Tokorozawa, the other pages for the way back.
    assert found(("練馬",), ("所沢",)) == pages("1", "down", *way)
    assert found(("所沢",), ("練馬",)) == pages("1", "up", *way)
    # Several stations at each end: the ways between any of them.
    assert found(("練馬", "中村橋"), ("所沢",)) == pages("1", "down", *way)
    # No way between the two lines that the map has: nothing (a journey over another company's network has gateways).
    assert found(("多磨",), ("田無",)) == set()
    # A way that ends where no page goes on (the end of a line): the other direction's pages of the last stations too,
    # for the estimate of the arrivals.
    ends = ("西武新宿", "高田馬場", "下落合", "中井", "新井薬師前", "沼袋", "野方")
    assert found(("高田馬場",), ("西武新宿",)) == pages("5", "up", "高田馬場") | pages("5", "down", *ends)
    # The pages of stations: both directions of every line.
    assert {(p.code, p.direction) for p in where.pages_of(ids("所沢"))} == {
        ("235-16", "1"),
        ("235-16", "2"),
        ("238-21", "1"),
        ("238-21", "2"),
    }
    assert where.pages_of({"nowhere"}) == set()


# ── The flow and the entry ──────────────────────────────────────────────────────────────────────────────────────────
async def test_the_departures_flow(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10)))
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    options = result["data_schema"].schema["provider"].config["options"]
    assert [o["label"] for o in options if o["value"] == "seibu"] == ["Seibu Railway — Japan"]
    result = await _step(hass, result, {"provider": "seibu"})
    assert (result["type"], result["step_id"]) == (FlowResultType.MENU, "scope")
    result = await _step(hass, result, {"next_step_id": "station"})
    assert result["step_id"] == "operator"
    assert [o["value"] for o in result["data_schema"].schema["network"].config["options"]] == ["seibu"]
    result = await _step(hass, result, {"network": "seibu"})
    # The search and the lines of a station need no page.
    assert result["step_id"] == "search"
    assert aioclient_mock.call_count == 0
    result = await _step(hass, result, {"query": "Shakujii"})
    options = result["data_schema"].schema["stop"].config["options"]
    assert [o["label"] for o in options] == [
        "Kami-Shakujii · Train · Seibu Shinjuku Line · → Hon-Kawagoe / Seibu-Shinjuku",
        "Shakujii-kōen · Train · Ikebukuro Line · → Agano / Ikebukuro",
    ]
    stop = next(o["value"] for o in options if o["label"].startswith("Shakujii-kōen"))
    result = await _step(hass, result, {"stop": stop})
    assert result["step_id"] == "lines"
    assert aioclient_mock.call_count == 0
    result = await _step(hass, result, {"lines": ["1"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == f"seibu:seibu_train:{BY_NAME['石神井公園'].id}"
    assert result["data"]["network"] == NETWORK.as_dict()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["result"].state is ConfigEntryState.LOADED
    # Set up: its two pages are read, then its departures are there.
    assert pages_requested(aioclient_mock) == {("235-9", "1"), ("235-9", "2")}
    state = hass.states.get("sensor.seibu_railway_shakujii_koen_next_departure")
    assert [d["train_number"] for d in state.attributes["departures"]] == ["9001", "9031"]
    assert state.attributes["attribution"].count("seibu.ekitan.com") == 1


async def _journey_flow(hass, origin: str, destination: str):
    """The flow of a journey over Seibu alone, up to the arrival chosen."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": "seibu"})
    result = await _step(hass, result, {"next_step_id": "journey"})
    options = result["data_schema"].schema["companies"].config["options"]
    assert {"value": "seibu:seibu", "label": "Seibu Railway — Tokyo, Saitama"} in options
    result = await _step(hass, result, {"companies": ["seibu:seibu"]})
    assert result["step_id"] == "origin_search"
    for query in (origin, destination):
        result = await _step(hass, result, {"query": query})
        options = result["data_schema"].schema["station"].config["options"]
        station = next(o["value"] for o in options if o["label"].startswith(f"{query} · Seibu Railway"))
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"station": station})
    return result


async def test_a_journey_flow_shows_the_reading_of_the_pages(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10)))
    result = await _journey_flow(hass, "Shakujii-kōen", "Tokorozawa")
    # The pages are read under a progress, the journey checked, the entry made.
    assert (result["type"], result["step_id"], result["progress_action"]) == (
        FlowResultType.SHOW_PROGRESS,
        "pages",
        "pages",
    )
    assert result["description_placeholders"] == {"network": "Seibu Railway"}
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY, (result.get("errors"), result.get("step_id"))
    assert result["title"] == "Shakujii-kōen → Tokorozawa"
    assert result["data"]["origin"] == {"name": "Shakujii-kōen", "stops": [[KEY_OF, BY_NAME["石神井公園"].id]]}
    assert "api_key" not in result["data"]
    way = ("石神井公園", "大泉学園", "保谷", "ひばりケ丘", "東久留米", "清瀬", "秋津", "所沢")
    assert pages_requested(aioclient_mock) == pages("1", "down", *way)
    await hass.async_block_till_done(wait_background_tasks=True)
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert state.attributes["journeys"][0]["legs"][0]["line"] == "Ikebukuro Line"
    assert "seibu.ekitan.com" in state.attributes["attribution"]
    # Set up from the pages already read: none read again.
    assert aioclient_mock.call_count == 8


async def test_a_journey_flow_whose_pages_cannot_be_read(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10)), {page_of("1", "石神井公園", "down"): {"status": 429}})
    result = await _journey_flow(hass, "Shakujii-kōen", "Tokorozawa")
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert (result["type"], result["step_id"], result["errors"]) == (
        FlowResultType.FORM,
        "destination",
        {"base": "cannot_connect"},
    )


async def test_a_journey_entry_reads_its_pages_in_the_background(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10)))
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Shakujii-kōen → Tokorozawa",
        unique_id="journey_seibu",
        data={
            "kind": "journey",
            "companies": [{"provider": "seibu", "network": NETWORK.as_dict()}],
            "origin": {"name": "Shakujii-kōen", "stops": [[KEY_OF, BY_NAME["石神井公園"].id]]},
            "destination": {"name": "Tokorozawa", "stops": [[KEY_OF, BY_NAME["所沢"].id]]},
            "api_key": KEY,
        },
    )
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert 9 <= minutes_from_now(datetime.fromisoformat(state.state)) <= 10.1
    assert len(requested(aioclient_mock, "https://seibu.ekitan.com")) == 8
    assert all(KEY not in str(call[1]) for call in aioclient_mock.mock_calls)


def test_the_map_of_the_lines_has_no_departure(tmp_path) -> None:
    """A timetable with no page read: the stations and their lines, and no train that runs."""
    path = tmp_path / "map.zip"
    path.write_bytes(station_pages.build_zip(NETWORK, STATIONS, LINES, [], date(2026, 12, 23)))
    static = GtfsStatic.load(path, frozenset(BY_NAME[name].id for name in ("所沢", "池袋")), "en")
    assert len(static.stops) == 92 and len(static.lines) == 12
    assert static.stop_routes[BY_NAME["所沢"].id] == {"1", "5"}
    assert static.stop_routes[BY_NAME["池袋"].id] == {"1"}
    assert static.stops[BY_NAME["所沢"].id][0] == "Tokorozawa"
    assert static.lines["12"].short_name == "Yamaguchi Line"
    assert not any(static.runs(trip[1], date(2026, 12, 24)) for trip in static.trips.values())
    assert static.stop_calls() == {}
    assert static.timetable is not None and not static.timetable.passages


# ── The whole network ───────────────────────────────────────────────────────────────────────────────────────────────
ALL_PAGES = {(page.code, page.direction) for page in station_pages.LineMap(LINES).pages_of(s.id for s in STATIONS)}
TOKOROZAWA_PAGES = {("235-16", "1"), ("235-16", "2"), ("238-21", "1"), ("238-21", "2")}


async def followed_tokorozawa(hass, tmp_path, *, whole: bool = True):
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Tokorozawa") if s.name == "Tokorozawa"]
    provider.follow([stop])
    provider.whole_network = whole
    return provider, stop


def option_default(flow) -> bool:
    """The default of the whole network's field of an options form."""
    return next(key for key in flow["data_schema"].schema if key == "whole_network").default()


def page_key(call) -> tuple[str, str]:
    parts = call[1].path.rstrip("/").split("/")
    return parts[-2], parts[-1].removeprefix("d")


async def test_without_the_option_only_the_pages_that_are_needed_are_read(hass, aioclient_mock, tmp_path, monkeypatch):
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 20)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider, stop = await followed_tokorozawa(hass, tmp_path, whole=False)
    await provider.departures([stop])
    await provider.departures([stop])
    await provider._load_static(refresh=True)
    assert pages_requested(aioclient_mock) == TOKOROZAWA_PAGES
    assert aioclient_mock.call_count == 4


async def test_the_whole_network_is_read_a_batch_at_a_time_nearest_first(hass, aioclient_mock, tmp_path, monkeypatch):
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 20)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider, stop = await followed_tokorozawa(hass, tmp_path)
    await provider.departures([stop])
    # The followed station's pages first, and all of them; then twenty pages of the network, no more.
    assert {page_key(call) for call in aioclient_mock.mock_calls[:4]} == TOKOROZAWA_PAGES
    first = pages_requested(aioclient_mock)
    assert len(first) == 24 and first > TOKOROZAWA_PAGES
    # The nearest stations (by lines) are those read: none left out is nearer than one read.
    costs = provider.line_map.reach({stop.id})
    where = {(page.code, page.direction): info.station for page, info in provider.line_map.info.items()}
    far = 1 << 20  # the stations no line of the map joins to Tokorozawa come last
    assert max(costs.get(where[p], far) for p in first - TOKOROZAWA_PAGES) <= min(
        costs.get(where[p], far) for p in ALL_PAGES - first
    )
    assert max(costs[where[p]] for p in first - TOKOROZAWA_PAGES) < far
    # Each reading goes on from the last: never more than the batch, and the whole network in the end.
    for _ in range(20):
        before = pages_requested(aioclient_mock)
        await provider.departures([stop])
        assert len(pages_requested(aioclient_mock) - before) <= 20
    assert pages_requested(aioclient_mock) == ALL_PAGES
    assert aioclient_mock.call_count == len(ALL_PAGES)
    # Nothing is left: the next reading asks for nothing.
    await provider.departures([stop])
    assert aioclient_mock.call_count == len(ALL_PAGES)
    assert not provider._network_todo(provider._store(), station_pages._wall())


async def test_pages_of_the_network_not_read_yet_are_no_error(hass, aioclient_mock, tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 10)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider, stop = await followed_tokorozawa(hass, tmp_path)
    with caplog.at_level(logging.DEBUG):
        for _ in range(3):
            result = await provider.departures([stop])
            assert {"9001", "9031"} <= {d.train_number for d in result[stop.key]}
        # The strict reading (the flow's) says nothing of them either.
        await provider.read_pages()
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    assert not any("could not be read" in r.getMessage() for r in caplog.records)
    assert len(pages_requested(aioclient_mock)) == 4 + 40


async def test_a_refusal_during_the_filling_stops_it_and_keeps_the_followed_station(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 30)
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    provider.follow([stop])
    provider.whole_network = True
    # The 81st page of the network is refused: the filling gets there in the third batch and stops.
    refused = provider._network_todo(provider._store(), station_pages._wall())[80]
    mock_site(aioclient_mock, Site().add(*trains(10)), {refused: {"status": 403}})
    for _ in range(8):
        result = await provider.departures([stop])
    assert provider._store().blocked_until > station_pages._wall()
    assert {"9001", "9031"} <= {d.train_number for d in result[stop.key]}
    count = aioclient_mock.call_count
    assert (refused.code, refused.direction) in pages_requested(aioclient_mock)
    assert count == 2 + 81
    # Not another request while the day lasts, and the followed station keeps its trains.
    result = await provider.departures([stop])
    assert aioclient_mock.call_count == count
    assert {"9001", "9031"} <= {d.train_number for d in result[stop.key]}


async def test_the_pages_of_the_network_are_renewed_when_old_in_the_same_budget(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    wall = [datetime.now().timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 500)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider, stop = await followed_tokorozawa(hass, tmp_path)
    await provider.departures([stop])
    assert aioclient_mock.call_count == len(ALL_PAGES)
    # A week later, every page is old; five of the network's are older still.
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 50)
    wall[0] += 8 * 86400
    oldest = [Page(*p) for p in sorted(ALL_PAGES - TOKOROZAWA_PAGES)[:5]]
    for page in oldest:
        provider._store().pages[page].at -= 86400
    aioclient_mock.mock_calls.clear()
    await provider.departures([stop])
    again = pages_requested(aioclient_mock)
    # Fifty of the network, the oldest first, not the followed station's (renewed with the daily refresh).
    assert len(again) == 50 and not again & TOKOROZAWA_PAGES
    assert {(p.code, p.direction) for p in oldest} <= again
    await provider.departures([stop])
    assert len(pages_requested(aioclient_mock)) == 100
    assert aioclient_mock.call_count == 100


async def test_the_zip_is_not_made_at_each_batch_but_at_once_for_a_needed_page(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    wall = [datetime(2026, 12, 23, 9, 0).timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 20)
    made: list[float] = []
    original = SeibuProvider._write_zip

    def counting(self, path, store, now):
        made.append(now)
        return original(self, path, store, now)

    monkeypatch.setattr(SeibuProvider, "_write_zip", counting)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    provider, stop = await followed_tokorozawa(hass, tmp_path)
    wall[0] += 1
    await provider.departures([stop])
    assert len(made) == 2  # the map of the search, then the followed station
    # Five more batches, a minute apart: only pages of the network came, the zip stays.
    for _ in range(5):
        wall[0] += 60
        await provider.departures([stop])
    assert len(made) == 2 and len(pages_requested(aioclient_mock)) == 4 + 120
    # A needed page (another station followed) makes it at once.
    [other] = [s for s in await provider.search_stops("Shakujii") if s.name == "Shakujii-kōen"]
    wall[0] += 60
    await provider.departures([stop, other])
    assert len(made) == 3
    # After the interval, the pages read since are in it.
    wall[0] += 16 * 60
    await provider.departures([stop, other])
    assert len(made) == 4
    # Filled up: the zip holds the last pages read once the interval has passed again, and is not made again after.
    for _ in range(10):
        wall[0] += 1
        await provider.departures([stop, other])
    wall[0] += 16 * 60
    await provider.departures([stop, other])
    count = len(made)
    meta = json.loads(provider._paths()[1].read_text())
    assert meta["signature"] == provider._signature(provider._store(), wall[0])
    wall[0] += 60
    await provider.departures([stop, other])
    assert len(made) == count
    # A new way of putting the trains together makes it again from the same pages, once.
    monkeypatch.setattr(SeibuProvider, "build_version", 1)
    for _ in range(2):
        wall[0] += 16 * 60
        await provider.departures([stop, other])
    assert len(made) == count + 1
    assert json.loads(provider._paths()[1].read_text())["build"] == 1


async def test_the_option_of_an_entry_reaches_the_provider_of_its_network(hass, aioclient_mock, tmp_path, monkeypatch):
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 10)
    mock_site(aioclient_mock, Site().add(*trains(10)))

    def station_entry(name: str, station: str, **options) -> MockConfigEntry:
        return MockConfigEntry(
            domain=DOMAIN,
            title=name,
            unique_id=f"seibu:seibu_train:{BY_NAME[station].id}",
            data={
                "provider": "seibu",
                "stop_id": BY_NAME[station].id,
                "stop_name": name,
                "mode": "train",
                "network": NETWORK.as_dict(),
                "line_names": {"1": "Ikebukuro Line"},
            },
            options={"lines": ["1"], **options},
        )

    values = {"lines": ["1"], "scan_interval": 60, "max_departures": 6, "alert_sources": ["network"]}
    plain = station_entry("Shakujii-kōen", "石神井公園")
    asking = station_entry("Tokorozawa", "所沢", whole_network=True)
    await setup(hass, plain)
    provider = plain.runtime_data.provider
    assert provider.whole_network is False
    assert len(pages_requested(aioclient_mock)) == 2
    # One entry of the network asking is enough: the provider is shared.
    await setup(hass, asking)
    assert asking.runtime_data.provider is provider and provider.whole_network is True
    # The option is in the options flow of an entry of a company read from pages.
    flow = await hass.config_entries.options.async_init(plain.entry_id)
    assert option_default(flow) is False
    flow = await hass.config_entries.options.async_init(asking.entry_id)
    assert option_default(flow) is True
    result = await hass.config_entries.options.async_configure(flow["flow_id"], {**values, "whole_network": False})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert asking.options["whole_network"] is False
    # Off for every entry: the behaviour of before.
    assert asking.runtime_data.provider.whole_network is False
    # And on again from the other entry; unloaded, the entry no longer asks.
    flow = await hass.config_entries.options.async_init(plain.entry_id)
    await hass.config_entries.options.async_configure(flow["flow_id"], {**values, "whole_network": True})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert plain.runtime_data.provider.whole_network is True
    assert await hass.config_entries.async_unload(plain.entry_id)
    assert asking.runtime_data.provider.whole_network is False
