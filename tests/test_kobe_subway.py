"""The Kobe Municipal Subway: the timetable pages of the Transportation Bureau's website, read page by page.

The pages are invented (`tests/kobe_subway_pages.py`): the structure of the website's, with trains and times made up."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta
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
    kobe_subway,
    station_pages,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.kobe_subway import LINES, NETWORK, STATIONS, KobeSubwayProvider
from custom_components.public_transport.providers.odpt import KEY_PARAM
from custom_components.public_transport.providers.odpt import NETWORKS as ODPT_NETWORKS
from custom_components.public_transport.providers.station_pages import Page, PageData, StationPagesProvider

from .gtfs_data import gtfs_time
from .journey_data import zip_bytes
from .kobe_subway_pages import BY_NAME, Run, Site, clock, html, mock_site, page_of, tab, url_of
from .test_journey_entry import _step, entity_id, setup

KEY = "test-key"
KEY_OF = "kobe-subway:kobe-subway"
METRO = ODPT_NETWORKS[1]
# The Seishin-Yamate line from Sannomiya to Shin-Nagata, toward the end of its list.
WEST = ("三宮", "県庁前", "大倉山", "湊川公園", "上沢", "長田", "新長田")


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


def provider_for(hass, tmp_path, *, key: str | None = None) -> KobeSubwayProvider:
    return create_provider(
        "kobe-subway",
        async_get_clientsession(hass),
        key,
        network=NETWORK.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="en",
    )


def reader() -> KobeSubwayProvider:
    return KobeSubwayProvider.__new__(KobeSubwayProvider)


def pages_requested(aioclient_mock) -> set[str]:
    """The pages of the stations asked for (the website's names for them)."""
    return {
        call[1].path.rstrip("/").rsplit("/", 1)[-1]
        for call in aioclient_mock.mock_calls
        if call[1].host == kobe_subway.HOST
    }


def slugs(*names: str) -> set[str]:
    return {page_of(name).code for name in names}


def minutes_from_now(moment: datetime) -> float:
    return (moment - dt_util.now()).total_seconds() / 60


def at(hours: int, minutes: int) -> int:
    return hours * 60 + minutes


def trains_of(site: Site, unread: tuple[Page, ...] = ()) -> list[station_pages.PageTrip]:
    pages = {page: PageData(0.0, "", reader().parse_page(site.html(page))[1]) for page in site.rows}
    for page in unread:
        pages.pop(page, None)
    return reader().assemble(pages)


def calls(trip: station_pages.PageTrip) -> list[tuple[str, int, bool]]:
    names = {s.id: kobe_subway.SHORT[s.id] for s in STATIONS}
    return [(names[call.station], call.departure // 60, call.board) for call in trip.calls]


def ride(line: str, way: str, names: tuple[str, ...], start: int, destination: str, gap: int = 2, **kw) -> Run:
    return Run(line, way, tuple((name, start + i * gap) for i, name in enumerate(names)), destination, **kw)


# ── The stations and the lines ──────────────────────────────────────────────────────────────────────────────────────
def test_the_stations_and_lines_are_consistent() -> None:
    assert len(STATIONS) == 27 and len({s.id for s in STATIONS}) == 27
    assert [(line.id, len(line.stops)) for line in LINES] == [("S", 17), ("K", 10)]
    assert {stop.station for line in LINES for stop in line.stops} == {s.id for s in STATIONS}
    # A page for each station, both directions in it: the same digit both ways.
    assert all(stop.up == stop.down == "1" for line in LINES for stop in line.stops)
    assert len({stop.code for line in LINES for stop in line.stops}) == 27
    # Sannomiya and Sannomiya-Hanadokeimae, and the two Shin-Nagata: two stations each, as on the website.
    assert BY_NAME["三宮"].id == "S03" and BY_NAME["三宮・花時計前"].id == "K01"
    assert [s.id for s in STATIONS if s.name.startswith("新長田")] == ["S09", "K10"]
    assert kobe_subway.PAGES["S09"] == "s-shinnagata" and kobe_subway.PAGES["K10"] == "k-shinnagata"
    # Where the stations are (Wikidata): all but Itayado, whose only item there has no name.
    assert [s.name for s in STATIONS if s.latitude is None] == ["板宿"]
    assert [s.name for s in STATIONS if not s.en] == ["谷上", "板宿"]
    assert all(34.6 < s.latitude < 34.8 and 135 < s.longitude < 135.3 for s in STATIONS if s.latitude)
    assert kobe_subway.SHORT["S08"] == "長田" and kobe_subway.SHORT["S09"] == "新長田"


def test_the_kobe_subway_is_a_provider_of_journeys() -> None:
    assert issubclass(KobeSubwayProvider, StationPagesProvider)
    assert PROVIDERS["kobe-subway"] is KobeSubwayProvider
    assert KobeSubwayProvider.journeys and KobeSubwayProvider.needs_network
    assert KobeSubwayProvider.api_key_mode == "optional" and KobeSubwayProvider.networks == (NETWORK,)
    assert not NETWORK.realtime_urls and not NETWORK.alerts_urls
    assert ("kobe-subway", "kobe-subway") in [(c.id, n.id) for c, n in journey_networks()]
    assert "kotsu.city.kobe.lg.jp" in reader().attribution
    assert reader().page_url(Page("sannomiya", "1")) == "https://kotsu.city.kobe.lg.jp/subway/timetable1/sannomiya/"


# ── Reading a page ──────────────────────────────────────────────────────────────────────────────────────────────────
def a_page() -> str:
    toward_start = tab(
        "谷上方面行",
        {"weekday": [(at(5, 46), "谷上"), (at(5, 57), "谷上")], "holiday": [(at(24, 7), "谷上"), (at(5, 45), "谷上")]},
        "谷上",
    )
    toward_end = tab(
        "三宮・名谷・西神中央方面行",
        {
            "weekday": [(at(8, 13), "名谷"), (at(8, 20), "西神中央"), (at(8, 24), "名谷")],
            "holiday": [(at(9, 0), "西神中央")],
        },
        "西神中央",
    )
    return html("S02", "新神戸", [toward_start, toward_end])


def test_a_page_is_read() -> None:
    revision, found = reader().parse_page(a_page())
    assert revision == ""
    # [way, kind of day, minute of the service day, destination, its English name]: the way from the label, the day from
    # the table's label, the destination from the legend of the direction (a mark is nothing before it).
    assert found == [
        ["2", "0", at(5, 46), "谷上", "Tanigami"],
        ["2", "0", at(5, 57), "谷上", "Tanigami"],
        ["2", "1", at(5, 45), "谷上", "Tanigami"],
        ["2", "1", at(24, 7), "谷上", "Tanigami"],
        ["1", "0", at(8, 13), "名谷", "Myodani"],
        ["1", "0", at(8, 20), "西神中央", "Seishin-chuo"],
        ["1", "0", at(8, 24), "名谷", "Myodani"],
        ["1", "1", at(9, 0), "西神中央", "Seishin-chuo"],
    ]


def test_the_mark_of_a_direction_is_that_of_its_own_legend() -> None:
    """The same mark, another meaning in the other direction: nothing is coded for a symbol."""
    page = html(
        "S12",
        "名谷",
        [
            tab("谷上・三宮方面行", {"weekday": [(at(8, 0), "三宮"), (at(8, 10), "谷上")], "holiday": []}, "谷上"),
            tab(
                "西神中央方面行",
                {"weekday": [(at(8, 5), "西神中央"), (at(8, 15), "西神南")], "holiday": []},
                "西神中央",
            ),
        ],
    )
    # Both directions have the mark ● for their second destination: Sannomiya one way, Seishin-minami the other.
    assert page.count("●：") == 2
    rows = reader().parse_page(page)[1]
    assert {(row[0], row[3]) for row in rows} == {("2", "三宮"), ("2", "谷上"), ("1", "西神中央"), ("1", "西神南")}


@pytest.mark.parametrize(
    "mutate",
    [
        lambda text: "",
        lambda text: "<html><body>Service unavailable</body></html>",
        # No title, an unknown station, a mark the legend does not explain, no legend, a direction that does not tell,
        # a table with no label, a cell that cannot be read.
        lambda text: text.replace("S02", "X99"),
        lambda text: text.replace("S02　", ""),
        lambda text: text.replace("●13", "◆13", 1),
        lambda text: text.replace('class="box"', 'class="other"'),
        lambda text: text.replace("谷上方面行", "どこか方面行", 1),
        lambda text: text.replace("平日", "月", 1),
        lambda text: text.replace('8</td>\n<td width="559">', '8</td>\n<td width="559">?', 1),
    ],
)
def test_a_page_that_cannot_be_read(mutate) -> None:
    text = a_page()
    assert reader().parse_page(text) is not None
    assert reader().parse_page(mutate(text)) is None


def test_which_way_a_tab_goes() -> None:
    way = reader()._way
    # From the stations the label names, by the place of the station of the page on its line.
    assert way("谷上方面行", "S02") == "2" and way("三宮・名谷・西神中央方面行", "S02") == "1"
    assert way("新長田方面行", "S08") == "1" and way("長田方面行", "S09") == "2"
    # Shin-Nagata is not Nagata; a name with a dot in it (the Kaigan line) is one name.
    assert way("三宮・花時計前方面行", "K05") == "2" and way("新長田方面行", "K05") == "1"
    # No station that tells, or stations on both sides: the page cannot say, nothing is guessed.
    assert (
        way("どこか方面行", "S02") is None
        and way("谷上・西神中央方面行", "S05") is None
        and way("名谷方面行", "S12") is None
    )


# ── Joining the trains ──────────────────────────────────────────────────────────────────────────────────────────────
def trains(minutes: float = 0, count: int = 4) -> tuple[Run, ...]:
    """Trains from Sannomiya to Shin-Nagata, every ten minutes, to Seishin-chuo (every other one to Myodani)."""
    start = clock(minutes)
    return tuple(
        ride("S", "1", WEST, start + shift * 10, "名谷" if shift % 2 else "西神中央", gap=2) for shift in range(count)
    )


def test_the_departures_are_joined_into_trains() -> None:
    found = [t for t in trains_of(Site().add(*trains(0, 4))) if t.service == "weekday"]
    assert len(found) == 4
    for trip in found:
        assert [name for name, _, _ in calls(trip)] == list(WEST)
        assert all(board for _, _, board in calls(trip))
    assert {t.headsign for t in found} == {"名谷", "西神中央"}
    # The English name of the destination is the legend's, else the station's.
    assert {t.headsign_en for t in found} == {"Myodani", "Seishin-chuo"}
    assert {(t.line, t.direction, t.service) for t in found} == {("S", 0, "weekday")}


def test_a_train_does_not_go_further_than_its_destination() -> None:
    """A train to Kamisawa shows no departure there: it ends there, 2 minutes after Minatogawa-koen as the trains that
    go on take, and nobody boards it."""
    names = WEST[:5]
    site = Site().add(
        ride("S", "1", names[:4], 600, "上沢"),
        *(ride("S", "1", names, 610 + 10 * n, "西神中央") for n in range(3)),
    )
    by_start = {calls(t)[0][1]: calls(t) for t in trains_of(site) if t.service == "weekday"}
    assert by_start[600] == [
        ("三宮", 600, True),
        ("県庁前", 602, True),
        ("大倉山", 604, True),
        ("湊川公園", 606, True),
        ("上沢", 608, False),
    ]
    assert all(
        len(calls) == 5 and all(board for _, _, board in calls) for start, calls in by_start.items() if start > 600
    )


def test_a_station_whose_page_was_not_read_is_not_the_end_of_the_line() -> None:
    site = Site().add(*trains(0, 4))
    unread = tuple(page_of(name) for name in WEST[3:])
    found = [t for t in trains_of(site, unread) if t.service == "weekday"]
    assert len(found) == 4 and all([n for n, _, _ in calls(t)] == list(WEST[:3]) for t in found)
    assert all(board for t in found for _, _, board in calls(t))


def test_the_end_of_a_line_has_one_direction_and_the_arrival_is_estimated() -> None:
    """At Seishin-chuo (the end) the page shows one direction: the other way has no departure, and the trains that
    reach it end there, with an arrival estimated from the way back (3 minutes between the two stations, plus one)."""
    names = ("西神南", "西神中央")
    site = Site().add(
        *(ride("S", "1", names[:1], 600 + 10 * n, "西神中央", gap=3) for n in range(4)),
        *(ride("S", "2", names[::-1], 604 + 10 * n, "谷上", gap=3) for n in range(4)),
    )
    toward_end = next(t for t in trains_of(site) if t.service == "weekday" and calls(t)[0][1] == 600)
    assert calls(toward_end) == [("西神南", 600, True), ("西神中央", 604, False)]
    assert "西神中央" in {name for t in trains_of(site) for name, _, _ in calls(t)}


# ── Which pages ─────────────────────────────────────────────────────────────────────────────────────────────────────
def place(name: str, *stops: tuple[str, str]) -> journeys.Place:
    return journeys.Place(name, stops)


def at_station(name: str) -> journeys.Place:
    return place(name, (KEY_OF, BY_NAME[name].id))


async def plan(hass, providers, origin: journeys.Place, destination: journeys.Place) -> list[journeys.Journey]:
    networks, _ = await load_networks(hass, providers, scope=(origin, destination))
    return await hass.async_add_executor_job(
        partial(journeys.plan, networks, {}, origin.stops, destination.stops, dt_util.now(), count=3)
    )


async def test_a_direct_journey_reads_the_pages_of_the_stations_along_it(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    provider = provider_for(hass, tmp_path)
    found = await plan(hass, [provider], at_station("三宮"), at_station("新長田"))
    [train] = found[0].trains
    assert (train.network, train.origin, train.destination) == (KEY_OF, "Sannomiya", "Shin-Nagata")
    assert train.line.short_name == "Seishin-Yamate Line / Hokushin Line"
    assert 9 <= minutes_from_now(train.departure) <= 10.1 and 21 <= minutes_from_now(train.arrival) <= 22.1
    # The seven stations from one to the other, and no other page (a page holds both directions).
    assert pages_requested(aioclient_mock) == slugs(*WEST)


async def test_a_journey_between_the_two_lines_changes_on_foot_at_sannomiya(hass, aioclient_mock, tmp_path) -> None:
    """Shin-Kobe to Minato-Motomachi: the Seishin-Yamate line to Sannomiya, a walk to Sannomiya-Hanadokeimae, the
    Kaigan line from there: the stations of both lines along the way are read, and nothing else."""
    first = clock(10)
    site = Site().add(
        *(ride("S", "1", ("新神戸", "三宮"), first + 20 * n, "西神中央") for n in range(4)),
        *(
            ride("K", "1", ("三宮・花時計前", "旧居留地・大丸前", "みなと元町"), first + 12 + 20 * n, "新長田")
            for n in range(4)
        ),
    )
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    found = await plan(hass, [provider], at_station("新神戸"), at_station("みなと元町"))
    assert [(leg.kind, leg.origin, leg.destination) for leg in found[0].legs] == [
        ("train", BY_NAME["新神戸"].en, "Sannomiya"),
        ("walk", "Sannomiya", "Sannomiya-Hanadokeimae"),
        ("train", "Sannomiya-Hanadokeimae", "Minatomotomachi"),
    ]
    assert pages_requested(aioclient_mock) == slugs(
        "新神戸", "三宮", "三宮・花時計前", "旧居留地・大丸前", "みなと元町"
    )


def test_the_pages_of_a_way_come_from_the_map() -> None:
    where = reader().line_map
    assert {p.code for p in where.pages_between({"S02"}, {"K03"})} == slugs(
        "新神戸", "三宮", "三宮・花時計前", "旧居留地・大丸前", "みなと元町"
    )
    # The two Shin-Nagata (the same place): a change at the one station.
    assert {p.code for p in where.pages_between({"S08"}, {"K09"})} >= {
        "s-shinnagata",
        "k-shinnagata",
        "nagata",
        "komagabayashi",
    }
    # The pages of a station: its own (one page, both ways).
    assert {(p.code, p.direction) for p in where.pages_of({"S09"})} == {("s-shinnagata", "1")}


# ── Reading politely, and the rest of the provider ──────────────────────────────────────────────────────────────────
async def test_the_search_needs_no_page(hass, aioclient_mock, tmp_path) -> None:
    provider = provider_for(hass, tmp_path)
    await provider.prepare()
    for query in ("sannomiya", "三宮", "さんのみや"):
        found = [s for s in await provider.search_stops(query) if s.id in ("S03", "K01")]
        assert {s.id for s in found} == {"S03", "K01"}, query
    [stop] = [s for s in await provider.search_stops(BY_NAME["新神戸"].en) if s.id == "S02"]
    assert (stop.id, stop.mode, stop.latitude is not None) == ("S02", "metro", True)
    assert [line.short_name for line in await provider.lines_at_stop(stop)] == ["Seishin-Yamate Line / Hokushin Line"]
    assert aioclient_mock.call_count == 0


async def test_the_departures_of_a_followed_station(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Sannomiya") if s.id == "S03"]
    provider.follow([stop])
    result = (await provider.departures([stop]))[stop.key]
    assert result[0].destination in ("Myodani", "Seishin-chuo") and 9 <= minutes_from_now(result[0].departure) <= 10.1
    # One page (both directions), and nothing else.
    assert pages_requested(aioclient_mock) == {"sannomiya"}
    assert all(call[3]["User-Agent"].startswith("ha-public-transport") for call in aioclient_mock.mock_calls)


async def test_a_refusal_stops_the_reading_for_a_day(hass, aioclient_mock, tmp_path, monkeypatch, caplog) -> None:
    monkeypatch.setattr(station_pages, "_wall", lambda: datetime(2026, 12, 23, 9, 0).timestamp())
    mock_site(aioclient_mock, Site().add(*trains(10, 2)), {page_of("三宮"): {"status": 403}})
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Sannomiya") if s.id == "S03"]
    provider.follow([stop])
    with caplog.at_level(logging.ERROR):
        await provider.departures([stop])
    assert "HTTP 403" in caplog.text and "Nothing works around the refusal" in caplog.text
    with pytest.raises(ProviderRateLimitError, match="refused the requests"):
        await provider.read_pages()


async def test_no_key_is_ever_sent_to_the_site(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 2)))
    provider = provider_for(hass, tmp_path, key=KEY)
    [stop] = [s for s in await provider.search_stops("Sannomiya") if s.id == "S03"]
    provider.follow([stop])
    await provider.departures([stop])
    assert aioclient_mock.call_count == 1
    for call in aioclient_mock.mock_calls:
        assert KEY not in str(call[1]) and set(call[3]) == {"User-Agent", "Accept"}


async def test_a_page_that_changed_keeps_the_last_one(hass, aioclient_mock, tmp_path, monkeypatch, caplog) -> None:
    wall = [datetime(2026, 12, 23, 9, 0).timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    site = Site().add(*trains(10, 3))
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Sannomiya") if s.id == "S03"]
    provider.follow([stop])
    before = [d.departure for d in (await provider.departures([stop]))[stop.key]]
    aioclient_mock.clear_requests()
    mock_site(aioclient_mock, site, {page_of("三宮"): {"text": "<html><body>new design</body></html>"}})
    wall[0] += 60
    monkeypatch.setattr(station_pages, "PAGE_TTL", timedelta(seconds=30))
    monkeypatch.setattr(station_pages, "RENEW_PER_SYNC", 100)
    with caplog.at_level(logging.WARNING):
        await provider.timetable(refresh=True)
    assert "cannot be read" in caplog.text
    assert [d.departure for d in (await provider.departures([stop]))[stop.key]] == before


async def test_the_year_end_is_the_holiday_timetable(hass, aioclient_mock, tmp_path, monkeypatch) -> None:
    """From December 30 to January 3, as the Transportation Bureau announces it (28th, 29th, January 4: weekdays)."""
    monkeypatch.setattr(station_pages, "_wall", lambda: datetime(2026, 12, 23, 12, 0).timestamp())
    mock_site(aioclient_mock, Site().add(*trains(10, 3)))
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Sannomiya") if s.id == "S03"]
    provider.follow([stop])
    static = await provider.timetable()
    for day in (date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3)):
        assert static.runs("HOLIDAY", day) and not static.runs("WEEKDAY", day)
    for day in (date(2026, 12, 28), date(2026, 12, 29), date(2027, 1, 4)):
        assert static.runs("WEEKDAY", day) and not static.runs("HOLIDAY", day)


# ── The flow and the entry ──────────────────────────────────────────────────────────────────────────────────────────
async def test_the_departures_flow(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    options = result["data_schema"].schema["provider"].config["options"]
    assert [o["label"] for o in options if o["value"] == "kobe-subway"] == ["Kobe Municipal Subway — Japan"]
    result = await _step(hass, result, {"provider": "kobe-subway"})
    result = await _step(hass, result, {"next_step_id": "station"})
    result = await _step(hass, result, {"network": "kobe-subway"})
    result = await _step(hass, result, {"query": "Sannomiya"})
    options = result["data_schema"].schema["stop"].config["options"]
    stop = next(o["value"] for o in options if o["label"].startswith("Sannomiya · Metro"))
    result = await _step(hass, result, {"stop": stop})
    assert result["step_id"] == "lines" and aioclient_mock.call_count == 0
    result = await _step(hass, result, {"lines": ["S"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["result"].state is ConfigEntryState.LOADED
    state = hass.states.get("sensor.kobe_municipal_subway_sannomiya_next_departure")
    assert state.attributes["departures"] and "kotsu.city.kobe.lg.jp" in state.attributes["attribution"]


async def _journey_flow(hass, origin: str, destination: str):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": "kobe-subway"})
    result = await _step(hass, result, {"next_step_id": "journey"})
    assert {"value": KEY_OF, "label": "Kobe Municipal Subway — Kobe, Hyogo"} in (
        result["data_schema"].schema["companies"].config["options"]
    )
    result = await _step(hass, result, {"companies": [KEY_OF]})
    for query in (origin, destination):
        result = await _step(hass, result, {"query": query})
        options = result["data_schema"].schema["station"].config["options"]
        station = next(o["value"] for o in options if o["label"].startswith(f"{query} · Kobe Municipal Subway"))
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"station": station})
    return result


async def test_a_journey_flow_shows_the_reading_of_the_pages(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    result = await _journey_flow(hass, "Sannomiya", "Shin-Nagata")
    assert (result["type"], result["step_id"]) == (FlowResultType.SHOW_PROGRESS, "pages")
    assert result["description_placeholders"] == {"network": "Kobe Municipal Subway"}
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY, (result.get("errors"), result.get("step_id"))
    assert pages_requested(aioclient_mock) == slugs(*WEST)
    await hass.async_block_till_done(wait_background_tasks=True)
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert state.attributes["journeys"][0]["legs"][0]["line"] == "Seishin-Yamate Line / Hokushin Line"
    assert "kotsu.city.kobe.lg.jp" in state.attributes["attribution"]


async def test_a_journey_flow_whose_pages_cannot_be_read(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)), {page_of("三宮"): {"status": 429}})
    result = await _journey_flow(hass, "Sannomiya", "Shin-Nagata")
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert (result["type"], result["step_id"], result["errors"]) == (
        FlowResultType.FORM,
        "destination",
        {"base": "cannot_connect"},
    )


async def test_a_journey_entry_reads_its_pages_in_the_background(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Sannomiya → Shin-Nagata",
        unique_id="journey_kobe",
        data={
            "kind": "journey",
            "companies": [{"provider": "kobe-subway", "network": NETWORK.as_dict()}],
            "origin": {"name": "Sannomiya", "stops": [[KEY_OF, "S03"]]},
            "destination": {"name": "Shin-Nagata", "stops": [[KEY_OF, "S09"]]},
            "api_key": KEY,
        },
    )
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert 9 <= minutes_from_now(datetime.fromisoformat(state.state)) <= 10.1
    assert len(pages_requested(aioclient_mock)) == 7
    assert all(KEY not in str(call[1]) for call in aioclient_mock.mock_calls)


async def test_a_journey_with_another_network_of_japan(hass, aioclient_mock, tmp_path) -> None:
    """The Kobe subway, then a walk and a change to an ODPT company (which has a key) that has a stop of the same
    name: only the pages toward the station where the change can be made are read, and the key goes to the ODPT
    server alone."""
    sannomiya = BY_NAME["三宮"]
    stops = {"X": ("三宮", sannomiya.latitude, sannomiya.longitude), "Y": ("Delta", 35.0, 139.0)}
    train = ("Ginza", "DAILY", "Delta", [("X", gtfs_time(40, "Asia/Tokyo")), ("Y", gtfs_time(60, "Asia/Tokyo"))])
    aioclient_mock.get(METRO.gtfs_url, content=zip_bytes(stops, {"k1": train}))
    first = clock(10)
    mock_site(
        aioclient_mock, Site().add(*(ride("S", "2", ("県庁前", "三宮"), first + 12 * n, "谷上") for n in range(4)))
    )
    kobe = provider_for(hass, tmp_path, key=KEY)
    metro = create_provider(
        "odpt",
        async_get_clientsession(hass),
        KEY,
        network=METRO.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="en",
    )
    found = await plan(hass, [kobe, metro], at_station("県庁前"), place("Delta", ("odpt:tokyo-metro", "Y")))
    assert [(leg.kind, leg.origin, leg.destination) for leg in found[0].legs] == [
        ("train", "Kenchōmae", "Sannomiya"),
        ("walk", "Sannomiya", "三宮"),
        ("train", "三宮", "Delta"),
    ]
    assert pages_requested(aioclient_mock) == slugs("県庁前", "三宮")
    # The key is in the ODPT address, and nowhere else.
    odpt = [call for call in aioclient_mock.mock_calls if call[1].host == "api.odpt.org"]
    assert [call[1].query[KEY_PARAM] for call in odpt] == [KEY]
    for call in aioclient_mock.mock_calls:
        if call not in odpt:
            assert KEY not in str(call[1]) and set(call[3]) <= {"User-Agent", "Accept"}


async def test_two_entries_share_the_pages_and_the_requests_are_two_seconds_apart(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    now = [100.0]
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(station_pages, "_clock", lambda: now[0])
    monkeypatch.setattr(station_pages, "_sleep", sleep)
    monkeypatch.setattr(StationPagesProvider, "request_interval", 2.0)
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    first, second = provider_for(hass, tmp_path), provider_for(hass, tmp_path)
    [sannomiya] = [s for s in await first.search_stops("Sannomiya") if s.id == "S03"]
    [kenchomae] = [s for s in await second.search_stops("Kenchomae") if s.id == "S04"]
    first.follow([sannomiya])
    second.follow([kenchomae])
    await asyncio.gather(first.departures([sannomiya]), second.departures([kenchomae]))
    # Two requests in all, one wait of two seconds: the second entry went on from the first one's request.
    assert aioclient_mock.call_count == 2 and sleeps == [2.0]
    kept = list((tmp_path / "kobe-subway.pages").glob("*_*.json"))
    assert len(kept) == 2
    # Each still has its trains (the zip holds both), and nothing is read again.
    assert (await first.departures([sannomiya]))[sannomiya.key] and (await second.departures([kenchomae]))[
        kenchomae.key
    ]
    assert aioclient_mock.call_count == 2


def test_the_url_of_each_page_is_the_sites() -> None:
    assert url_of(page_of("新長田")).endswith("/subway/timetable1/s-shinnagata/")
