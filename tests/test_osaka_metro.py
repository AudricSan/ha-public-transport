"""Osaka Metro: the timetable pages of the official website, read page by page and turned into a GTFS timetable.

The pages are invented (`tests/osaka_metro_pages.py`): the structure of the website's, with trains and times made up."""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime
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
    osaka_metro,
    station_pages,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.odpt import KEY_PARAM
from custom_components.public_transport.providers.odpt import NETWORKS as ODPT_NETWORKS
from custom_components.public_transport.providers.osaka_metro import LINES, NETWORK, STATIONS, OsakaMetroProvider
from custom_components.public_transport.providers.station_pages import Page, PageData, StationPagesProvider

from .gtfs_data import gtfs_time
from .journey_data import zip_bytes
from .osaka_metro_pages import BY_NAME, Run, Site, clock, html, mock_site, page_of, url_of
from .test_journey_entry import _step, entity_id, setup

KEY = "test-key"
KEY_OF = "osaka-metro:osaka-metro"
METRO = ODPT_NETWORKS[1]
MIDOSUJI = ("梅田", "淀屋橋", "本町", "心斎橋", "なんば", "大国町", "動物園前", "天王寺")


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


def provider_for(hass, tmp_path, *, key: str | None = None) -> OsakaMetroProvider:
    return create_provider(
        "osaka-metro",
        async_get_clientsession(hass),
        key,
        network=NETWORK.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="en",
    )


def reader() -> OsakaMetroProvider:
    return OsakaMetroProvider.__new__(OsakaMetroProvider)


def pages_requested(aioclient_mock) -> set[tuple[str, str]]:
    """The (code, direction) of the pages asked for."""
    found = set()
    for call in aioclient_mock.mock_calls:
        if call[1].host == osaka_metro.HOST:
            station, line, way = call[1].path.rstrip("/").split("/")[-3:]
            found.add((f"{station}-{line}", way))
    return found


def minutes_from_now(moment: datetime) -> float:
    return (moment - dt_util.now()).total_seconds() / 60


def at(hours: int, minutes: int) -> int:
    return hours * 60 + minutes


def trains_of(site: Site, unread: tuple[Page, ...] = ()) -> list[station_pages.PageTrip]:
    pages = {page: PageData(0.0, "2025-10-14", reader().parse_page(site.html(page))[1]) for page in site.rows}
    for page in unread:
        pages.pop(page, None)
    return reader().assemble(pages)


def calls(trip: station_pages.PageTrip) -> list[tuple[str, int, bool]]:
    names = {s.id: s.name for s in STATIONS}
    return [(names[call.station], call.departure // 60, call.board) for call in trip.calls]


def ride(line: str, way: str, names: tuple[str, ...], start: int, destination: str, gap: int = 2, **kw) -> Run:
    return Run(line, way, tuple((name, start + i * gap) for i, name in enumerate(names)), destination, **kw)


# ── The stations and the lines ──────────────────────────────────────────────────────────────────────────────────────
def test_the_stations_and_lines_are_consistent() -> None:
    assert len(STATIONS) == 114
    assert len({s.id for s in STATIONS}) == len({(s.name, s.id) for s in STATIONS}) == 114
    assert [line.id for line in LINES] == ["10", "20", "30", "40", "50", "60", "70", "75", "80"]
    assert sum(len(line.stops) for line in LINES) == 139
    ids = {s.id for s in STATIONS}
    assert {stop.station for line in LINES for stop in line.stops} == ids
    # A station on several lines is one station of the site, with a page of each line.
    assert {BY_NAME["本町"].id} == {stop.station for line in LINES for stop in line.stops if stop.station == "26182"}
    assert len([line for line in LINES if any(stop.station == "26182" for stop in line.stops)]) == 3
    midosuji = LINES[0]
    assert (len(midosuji.stops), midosuji.stops[0].station, midosuji.stops[5].station) == (25, "29810", "25850")
    assert midosuji.stops[0].code == "29810-1019" and "Kita-Osaka Kyuko" in midosuji.en
    # The ends of a line have a page one way only, but two where the trains go on (to the Hankyu and Kintetsu lines).
    ends = {
        (line.id, "up" if end is line.stops[0] else "down") for line in LINES for end in (line.stops[0], line.stops[-1])
    }
    assert len(ends) == 18
    for line in LINES:
        assert all(s.up == "2" and s.down == "1" for s in line.stops[1:-1])
        first, last = line.stops[0], line.stops[-1]
        assert first.down == "1" and last.up == "2"
        assert first.up == ("2" if line.id == "60" else "") and last.down == ("1" if line.id == "40" else "")
    # Where the places are: all but one, in the region of Osaka; the English names too.
    assert [s.name for s in STATIONS if s.latitude is None] == ["鴫野"]
    latitudes = [s.latitude for s in STATIONS if s.latitude]
    assert min(latitudes) > 34.5 and max(latitudes) < 34.9
    assert [s.name for s in STATIONS if not s.en] == ["鴫野"]


def test_osaka_metro_is_a_provider_of_journeys() -> None:
    assert issubclass(OsakaMetroProvider, StationPagesProvider)
    assert PROVIDERS["osaka-metro"] is OsakaMetroProvider
    assert (
        OsakaMetroProvider.journeys
        and OsakaMetroProvider.needs_network
        and OsakaMetroProvider.api_key_mode == "optional"
    )
    assert OsakaMetroProvider.networks == (NETWORK,)
    assert not NETWORK.realtime_urls and not NETWORK.alerts_urls
    assert ("osaka-metro", "osaka-metro") in [(c.id, n.id) for c, n in journey_networks()]
    assert "kensaku.osakametro.co.jp" in reader().attribution
    assert reader().page_url(Page("29089-1019", "2")) == (
        "https://kensaku.osakametro.co.jp/timetable/ja/sp/subway/dia/station/29089/1019/2"
    )


# ── Reading a page ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_page_is_read() -> None:
    rows = {
        "weekday": [(at(5, 18), "箕面萱野"), (at(5, 27), "江坂"), (at(6, 7), "箕面萱野"), (at(6, 30), "新大阪")],
        "holiday": [(at(24, 7), "中津"), (at(23, 50), "箕面萱野")],
    }
    revision, found = reader().parse_page(html(rows, "箕面萱野"))
    assert revision == "2025-10-14"
    # Each departure: the kind of day, the minute of the service day (0:07 is 24:07), and the destination: an unmarked
    # one is what the legend says of no mark.
    assert found == [
        ["0", at(5, 18), "箕面萱野"],
        ["0", at(5, 27), "江坂"],
        ["0", at(6, 7), "箕面萱野"],
        ["0", at(6, 30), "新大阪"],
        ["1", at(23, 50), "箕面萱野"],
        ["1", at(24, 7), "中津"],
    ]


def test_an_hour_that_goes_on_in_the_next_rows_is_one_hour() -> None:
    minutes = [at(7, m) for m in range(0, 60, 3)]  # twenty departures: three rows of seven
    found = reader().parse_page(html({"weekday": [(m, "なかもず") for m in minutes], "holiday": []}, "なかもず"))[1]
    assert [row[1] for row in found] == minutes
    assert html({"weekday": [(m, "なかもず") for m in minutes], "holiday": []}, "なかもず").count('class="time"') == 1


@pytest.mark.parametrize(
    "mutate",
    [
        lambda text: "",
        lambda text: "<html><body>Service unavailable</body></html>",
        # No legend, a mark the legend does not explain, a cell that cannot be read, a section missing.
        lambda text: text.replace('class="hanrei"', 'class="other"'),
        lambda text: text.replace("<br>\n10\n", "<br>\n75\n"),
        lambda text: text.replace("<br>\n10\n", "<br>\nxx\n"),
        lambda text: text.replace('id="holiday"', 'id="elsewhere"'),
        lambda text: text.replace("\n10\n</td>", "\n10\n", 1).replace("<br>\n10\n", "10"),
    ],
)
def test_a_page_that_cannot_be_read(mutate) -> None:
    text = html(
        {"weekday": [(at(8, 10), "なかもず"), (at(8, 20), "江坂")], "holiday": [(at(9, 10), "なかもず")]}, "なかもず"
    )
    assert reader().parse_page(text) is not None
    assert reader().parse_page(mutate(text)) is None
    unknown = text.replace(">江…", ">▲…")
    assert reader().parse_page(unknown) is None


# ── Joining the trains ──────────────────────────────────────────────────────────────────────────────────────────────
def trains(minutes: float = 0, count: int = 3) -> tuple[Run, ...]:
    """Trains on the Midosuji line toward the end, from Umeda to Tennoji, every six minutes, to Nakamozu (some turn back
    at Tennoji)."""
    start = clock(minutes)
    return tuple(
        # The trains that turn back at Tennoji have no departure there.
        ride(
            "10",
            "1",
            MIDOSUJI[:-1] if shift % 2 else MIDOSUJI,
            start + shift * 6,
            "天王寺" if shift % 2 else "なかもず",
        )
        for shift in range(count)
    )


def test_the_departures_are_joined_into_trains() -> None:
    site = Site().add(*trains(0, 6))
    found = [t for t in trains_of(site) if t.service == "weekday"]
    # Six trains on all of the eight stations, with the arrival at Tennoji that the turned-back trains show.
    assert len(found) == 6
    # The ones to Nakamozu on the eight stations, those that turn back at Tennoji on seven and the arrival there.
    assert sorted(len(t.calls) for t in found) == [8, 8, 8, 8, 8, 8]
    for trip in found:
        stations = [name for name, _, _ in calls(trip)]
        assert stations == list(MIDOSUJI)
        assert [board for _, _, board in calls(trip)] == [True] * (7 if trip.headsign == "天王寺" else 8) + (
            [False] if trip.headsign == "天王寺" else []
        )
        times = [minute for _, minute, _ in calls(trip)]
        assert times == sorted(times)
    assert {t.headsign for t in found} == {"天王寺", "なかもず"}
    assert {t.headsign_en for t in found} == {"Tennōji", "Nakamozu"}
    assert {(t.line, t.direction, t.service) for t in found} == {("10", 0, "weekday")}


def test_a_train_that_turns_back_is_not_joined_beyond_its_destination() -> None:
    site = Site().add(
        ride("10", "1", MIDOSUJI[:3], 600, "心斎橋"),
        ride("10", "1", MIDOSUJI[:4], 610, "なかもず"),
        ride("10", "1", MIDOSUJI[:4], 620, "なかもず"),
        ride("10", "1", MIDOSUJI[:4], 630, "なかもず"),
    )
    by_start = {calls(t)[0][1]: calls(t) for t in trains_of(site) if t.service == "weekday"}
    # The train to Shinsaibashi shows no departure there: it ends there, at the time the trains that go on take (2
    # minutes from Hommachi), and nobody boards it; the others go on to the last station read.
    assert by_start[600] == [("梅田", 600, True), ("淀屋橋", 602, True), ("本町", 604, True), ("心斎橋", 606, False)]
    assert all(len(by_start[start]) == 4 and all(board for _, _, board in by_start[start]) for start in (610, 620, 630))


def test_a_station_whose_page_was_not_read_is_not_the_end_of_the_line() -> None:
    """Only some pages: the trains are joined between the stations read, and nothing is added after the last one."""
    site = Site().add(*trains(0, 4))
    unread = tuple(page_of("10", name, "1") for name in MIDOSUJI[2:])
    found = [t for t in trains_of(site, unread) if t.service == "weekday"]
    assert len(found) == 4
    for trip in found:
        assert [name for name, _, _ in calls(trip)] == ["梅田", "淀屋橋"]
        assert all(board for _, _, board in calls(trip))


def test_the_arrival_at_the_end_of_the_line_is_estimated_from_the_other_way() -> None:
    names = ("北花田", "新金岡", "なかもず")
    site = Site().add(
        *(ride("10", "1", names[:2], 600 + 8 * n, "なかもず", gap=3) for n in range(4)),
        # The other way: Nakamozu to Shinkanaoka takes 3 minutes, then Kitahanada 3 more.
        *(ride("10", "2", names[::-1], 604 + 8 * n, "江坂", gap=3) for n in range(4)),
    )
    trip = next(t for t in trains_of(site) if t.service == "weekday" and calls(t)[0][1] == 600)
    # The way back takes 3 minutes from the end to the station before it; the train takes one more (the stop).
    assert calls(trip) == [("北花田", 600, True), ("新金岡", 603, True), ("なかもず", 607, False)]


def test_a_line_that_is_joined_badly_is_left_as_departures() -> None:
    """Departures that do not follow each other from a station to the next (here: another order at each station)."""
    first = [(at(8, 0) + 10 * n, "なかもず") for n in range(20)]
    second = [(at(8, 3) + 10 * n, "天王寺") for n in range(20)]
    site = Site()
    site.rows[page_of("10", "梅田", "1")] = {"weekday": first, "holiday": []}
    site.rows[page_of("10", "淀屋橋", "1")] = {"weekday": second, "holiday": []}
    site.plain[page_of("10", "梅田", "1")] = "なかもず"
    site.plain[page_of("10", "淀屋橋", "1")] = "天王寺"
    found = [t for t in trains_of(site) if t.service == "weekday"]
    # None is joined (the destinations differ): the line is left as it is, 40 departures, 40 trains of one call.
    assert len(found) == 40 and all(len(t.calls) == 1 for t in found)
    # The same times with the same destination are joined.
    site.rows[page_of("10", "淀屋橋", "1")] = {"weekday": [(m, "なかもず") for m, _ in second], "holiday": []}
    site.plain[page_of("10", "淀屋橋", "1")] = "なかもず"
    assert len([t for t in trains_of(site) if t.service == "weekday"]) == 20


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


def pages(line: str, way: str, *names: str) -> set[tuple[str, str]]:
    return {(page_of(line, name, way).code, page_of(line, name, way).direction) for name in names}


async def test_a_direct_journey_reads_the_pages_of_the_stations_along_it(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    provider = provider_for(hass, tmp_path)
    found = await plan(hass, [provider], at_station("梅田"), at_station("なんば"))
    [train] = found[0].trains
    assert (train.network, train.origin, train.destination) == (KEY_OF, "Umeda", "Namba")
    assert train.line.short_name.startswith("Midōsuji Line")
    assert 9 <= minutes_from_now(train.departure) <= 10.1 and 17 <= minutes_from_now(train.arrival) <= 18.1
    # The five stations from Umeda to Namba, toward the end of the line, and no other page.
    assert pages_requested(aioclient_mock) == pages("10", "1", "梅田", "淀屋橋", "本町", "心斎橋", "なんば")


async def test_a_journey_with_a_change_at_a_station_of_two_lines(hass, aioclient_mock, tmp_path) -> None:
    """Yodoyabashi to Yotsubashi: the Midosuji line to Hommachi, the Yotsubashi line from there."""
    first = clock(10)
    site = Site().add(
        *(ride("10", "1", ("淀屋橋", "本町"), first + 12 * n, "なかもず") for n in range(4)),
        *(ride("30", "1", ("本町", "四ツ橋"), first + 12 + 12 * n, "住之江公園") for n in range(4)),
    )
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    found = await plan(hass, [provider], at_station("淀屋橋"), at_station("四ツ橋"))
    assert [(t.origin, t.destination) for t in found[0].trains] == [
        ("Yodoyabashi", "Hommachi"),
        ("Hommachi", "Yotsubashi"),
    ]
    assert found[0].changes == 1
    assert pages_requested(aioclient_mock) == pages("10", "1", "淀屋橋", "本町") | pages("30", "1", "本町", "四ツ橋")


async def test_the_end_of_a_line_reads_the_other_way_for_the_arrival(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(ride("10", "1", ("北花田", "新金岡"), clock(10), "なかもず")))
    provider = provider_for(hass, tmp_path)
    await plan(hass, [provider], at_station("北花田"), at_station("なかもず"))
    asked = pages_requested(aioclient_mock)
    # Toward the end: the stations to Nakamozu (which has no page that way); the other way: those before the end.
    assert pages("10", "1", "北花田", "新金岡") <= asked
    assert pages("10", "2", "なかもず", "新金岡", "北花田") <= asked
    assert not any(code.startswith("26088") and way == "1" for code, way in asked)


def test_the_pages_of_a_station_are_both_ways_of_every_line() -> None:
    where = reader().line_map
    assert {(p.code, p.direction) for p in where.pages_of({BY_NAME["本町"].id})} == {
        ("26182-1019", "1"),
        ("26182-1019", "2"),
        ("26182-1021", "1"),
        ("26182-1021", "2"),
        ("26182-1022", "1"),
        ("26182-1022", "2"),
    }


# ── Reading politely, and the rest of the provider ──────────────────────────────────────────────────────────────────
async def test_the_search_needs_no_page(hass, aioclient_mock, tmp_path) -> None:
    provider = provider_for(hass, tmp_path)
    await provider.prepare()
    for query in ("umeda", "梅田", "うめだ"):
        found = [s for s in await provider.search_stops(query) if s.name in ("Umeda", "梅田")]
        assert [s.id for s in found] == [BY_NAME["梅田"].id], query
    [stop] = [s for s in await provider.search_stops("Hommachi") if s.name == "Hommachi"]
    assert (stop.mode, stop.latitude is not None) == ("metro", True)
    assert sorted(line.short_name for line in await provider.lines_at_stop(stop)) == [
        "Chūō Line",
        "Midōsuji Line / Kita-Osaka Kyuko railway Namboku Line",
        "Yotsubashi Line",
    ]
    assert aioclient_mock.call_count == 0


async def test_the_departures_of_a_followed_station(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Umeda") if s.name == "Umeda"]
    provider.follow([stop])
    result = (await provider.departures([stop]))[stop.key]
    assert result[0].destination in ("Nakamozu", "Tennōji") and 9 <= minutes_from_now(result[0].departure) <= 10.1
    # Both ways of the station, the one line it is on.
    assert pages_requested(aioclient_mock) == {("29089-1019", "1"), ("29089-1019", "2")}
    assert all(call[3]["User-Agent"].startswith("ha-public-transport") for call in aioclient_mock.mock_calls)


async def test_a_refusal_stops_the_reading_for_a_day(hass, aioclient_mock, tmp_path, monkeypatch, caplog) -> None:
    monkeypatch.setattr(station_pages, "_wall", lambda: datetime(2026, 12, 23, 9, 0).timestamp())
    mock_site(aioclient_mock, Site().add(*trains(10, 2)), {page_of("10", "梅田", "2"): {"status": 403}})
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Umeda") if s.name == "Umeda"]
    provider.follow([stop])
    with caplog.at_level(logging.ERROR):
        await provider.departures([stop])
    assert "HTTP 403" in caplog.text and "Nothing works around the refusal" in caplog.text
    with pytest.raises(ProviderRateLimitError, match="refused the requests"):
        await provider.read_pages()


async def test_no_key_is_ever_sent_to_the_site(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 2)))
    provider = provider_for(hass, tmp_path, key=KEY)
    [stop] = [s for s in await provider.search_stops("Umeda") if s.name == "Umeda"]
    provider.follow([stop])
    await provider.departures([stop])
    assert aioclient_mock.call_count == 2
    for call in aioclient_mock.mock_calls:
        assert KEY not in str(call[1]) and set(call[3]) == {"User-Agent", "Accept"}


async def test_a_page_that_changed_keeps_the_last_one(hass, aioclient_mock, tmp_path, monkeypatch, caplog) -> None:
    wall = [datetime(2026, 12, 23, 9, 0).timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    site = Site().add(*trains(10, 3))
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Umeda") if s.name == "Umeda"]
    provider.follow([stop])
    before = [d.departure for d in (await provider.departures([stop]))[stop.key]]
    aioclient_mock.clear_requests()
    page = page_of("10", "梅田", "1")
    mock_site(aioclient_mock, site, {page: {"text": "<html><body>new design</body></html>"}})
    wall[0] += 60
    monkeypatch.setattr(station_pages, "PAGE_TTL", __import__("datetime").timedelta(seconds=30))
    monkeypatch.setattr(station_pages, "RENEW_PER_SYNC", 100)
    with caplog.at_level(logging.WARNING):
        await provider.timetable(refresh=True)
    assert "cannot be read" in caplog.text
    assert [d.departure for d in (await provider.departures([stop]))[stop.key]] == before


# ── The flow and the entry ──────────────────────────────────────────────────────────────────────────────────────────
async def test_the_departures_flow(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    options = result["data_schema"].schema["provider"].config["options"]
    assert [o["label"] for o in options if o["value"] == "osaka-metro"] == ["Osaka Metro — Japan"]
    result = await _step(hass, result, {"provider": "osaka-metro"})
    result = await _step(hass, result, {"next_step_id": "station"})
    result = await _step(hass, result, {"network": "osaka-metro"})
    result = await _step(hass, result, {"query": "Umeda"})
    options = result["data_schema"].schema["stop"].config["options"]
    stop = next(o["value"] for o in options if o["label"].startswith("Umeda · Metro"))
    result = await _step(hass, result, {"stop": stop})
    assert result["step_id"] == "lines" and aioclient_mock.call_count == 0
    result = await _step(hass, result, {"lines": ["10"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["result"].state is ConfigEntryState.LOADED
    state = hass.states.get("sensor.osaka_metro_umeda_next_departure")
    assert state.attributes["departures"] and "kensaku.osakametro.co.jp" in state.attributes["attribution"]


async def _journey_flow(hass, origin: str, destination: str):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": "osaka-metro"})
    result = await _step(hass, result, {"next_step_id": "journey"})
    assert {"value": KEY_OF, "label": "Osaka Metro — Osaka"} in result["data_schema"].schema["companies"].config[
        "options"
    ]
    result = await _step(hass, result, {"companies": [KEY_OF]})
    for query in (origin, destination):
        result = await _step(hass, result, {"query": query})
        options = result["data_schema"].schema["station"].config["options"]
        station = next(o["value"] for o in options if o["label"].startswith(f"{query} · Osaka Metro"))
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"station": station})
    return result


async def test_a_journey_flow_shows_the_reading_of_the_pages(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)))
    result = await _journey_flow(hass, "Umeda", "Namba")
    assert (result["type"], result["step_id"]) == (FlowResultType.SHOW_PROGRESS, "pages")
    assert result["description_placeholders"] == {"network": "Osaka Metro"}
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY, (result.get("errors"), result.get("step_id"))
    assert result["title"] == "Umeda → Namba"
    assert pages_requested(aioclient_mock) == pages("10", "1", "梅田", "淀屋橋", "本町", "心斎橋", "なんば")
    await hass.async_block_till_done(wait_background_tasks=True)
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert state.attributes["journeys"][0]["legs"][0]["line"].startswith("Midōsuji Line")
    assert "kensaku.osakametro.co.jp" in state.attributes["attribution"]


async def test_a_journey_flow_whose_pages_cannot_be_read(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, Site().add(*trains(10, 4)), {page_of("10", "梅田", "1"): {"status": 429}})
    result = await _journey_flow(hass, "Umeda", "Namba")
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
        title="Umeda → Namba",
        unique_id="journey_osaka",
        data={
            "kind": "journey",
            "companies": [{"provider": "osaka-metro", "network": NETWORK.as_dict()}],
            "origin": {"name": "Umeda", "stops": [[KEY_OF, BY_NAME["梅田"].id]]},
            "destination": {"name": "Namba", "stops": [[KEY_OF, BY_NAME["なんば"].id]]},
            "api_key": KEY,
        },
    )
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert 9 <= minutes_from_now(datetime.fromisoformat(state.state)) <= 10.1
    assert len(pages_requested(aioclient_mock)) == 5
    assert all(KEY not in str(call[1]) for call in aioclient_mock.mock_calls)


async def test_a_journey_with_another_network_of_japan(hass, aioclient_mock, tmp_path) -> None:
    """Osaka Metro, then a walk and a change to an ODPT company (which has a key) that has a stop of the same name: only
    the pages toward the station where the change can be made are read, and the key goes to the ODPT server alone."""
    umeda = BY_NAME["梅田"]
    stops = {"X": ("梅田", umeda.latitude, umeda.longitude), "Y": ("Delta", 35.0, 139.0)}
    aioclient_mock.get(
        METRO.gtfs_url,
        content=zip_bytes(
            stops,
            {
                "k1": (
                    "Ginza",
                    "DAILY",
                    "Delta",
                    [("X", gtfs_time(40, "Asia/Tokyo")), ("Y", gtfs_time(60, "Asia/Tokyo"))],
                )
            },
        ),
    )
    first = clock(10)
    site = Site().add(*(ride("10", "2", ("淀屋橋", "梅田"), first + 12 * n, "箕面萱野") for n in range(4)))
    mock_site(aioclient_mock, site)
    osaka = provider_for(hass, tmp_path, key=KEY)
    metro = create_provider(
        "odpt",
        async_get_clientsession(hass),
        KEY,
        network=METRO.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="en",
    )
    found = await plan(hass, [osaka, metro], at_station("淀屋橋"), place("Delta", ("odpt:tokyo-metro", "Y")))
    assert [(leg.kind, leg.origin, leg.destination) for leg in found[0].legs] == [
        ("train", "Yodoyabashi", "Umeda"),
        ("walk", "Umeda", "梅田"),
        ("train", "梅田", "Delta"),
    ]
    assert pages_requested(aioclient_mock) == pages("10", "2", "淀屋橋", "梅田")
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
    [umeda] = [s for s in await first.search_stops("Umeda") if s.name == "Umeda"]
    [yodoyabashi] = [s for s in await second.search_stops("Yodoyabashi") if s.name == "Yodoyabashi"]
    first.follow([umeda])
    second.follow([yodoyabashi])
    await asyncio.gather(first.departures([umeda]), second.departures([yodoyabashi]))
    # Four requests in all, three waits of two seconds: the second entry went on from the first one's last request.
    assert aioclient_mock.call_count == 4 and sleeps == [2.0] * 3
    assert len(list((tmp_path / "osaka-metro.pages").glob("*_*.json"))) == 4
    # Each still has its trains (the zip holds both), and nothing is read again.
    assert (await first.departures([umeda]))[umeda.key] and (await second.departures([yodoyabashi]))[yodoyabashi.key]
    assert aioclient_mock.call_count == 4


def test_the_url_of_each_page_is_the_sites() -> None:
    assert url_of(Page("26182-1021", "1")).endswith("/station/26182/1021/1")


async def test_the_year_end_is_the_holiday_timetable(hass, aioclient_mock, tmp_path, monkeypatch) -> None:
    """From December 30 to January 3, as Osaka Metro announces it (the 28th, the 29th and January 4 are weekdays)."""
    monkeypatch.setattr(station_pages, "_wall", lambda: datetime(2026, 12, 23, 12, 0).timestamp())
    mock_site(aioclient_mock, Site().add(*trains(10, 3)))
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Umeda") if s.name == "Umeda"]
    provider.follow([stop])
    static = await provider.timetable()
    for day in (date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3)):
        assert static.runs("HOLIDAY", day) and not static.runs("WEEKDAY", day)
    for day in (date(2026, 12, 28), date(2026, 12, 29), date(2027, 1, 4)):
        assert static.runs("WEEKDAY", day) and not static.runs("HOLIDAY", day)
