"""JR East: the timetable pages of the official website, read page by page and turned into a GTFS timetable.

The pages are invented (`tests/jreast_pages.py`): the structure of the website's, with trains and times made up."""

from __future__ import annotations

import logging
import re
from dataclasses import replace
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
    jreast,
    station_pages,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.jreast import NETWORK, STATIONS, JrEastProvider
from custom_components.public_transport.providers.station_pages import Page, PageData, StationPagesProvider

from . import gtfs_data as data
from .jreast_pages import (
    BY_NAME,
    Site,
    Train,
    Way,
    index_html,
    minute,
    timetable_html,
    train_html,
    url_of,
)
from .test_journey_entry import _step, entity_id, setup

KEY = "test-key"
KEY_OF = "jreast:jreast"
ZONE = "Asia/Tokyo"

# The ways used by the trains below: Ikebukuro, Shinjuku and Ochanomizu.
SAIKYO_UP_I = Way("02", "埼京線・川越線", "新宿・大崎方面 (上り)")
SAIKYO_DOWN_I = Way("01", "埼京線・川越線", "大宮・川越方面 (下り)")
SAIKYO_UP = Way("02", "埼京線・川越線", "大崎方面 (上り)")
SAIKYO_DOWN = Way("01", "埼京線・川越線", "大宮・川越方面 (下り)")
YAMANOTE_I = Way("06", "山手線", "新宿・渋谷方面 (内回り)")
YAMANOTE = Way("11", "山手線", "渋谷・品川方面 (内回り)")
YAMANOTE_BACK = Way("10", "山手線", "池袋・上野方面 (外回り)")
SOBU = Way("03", "中央・総武線各駅停車", "御茶ノ水・千葉方面 (東行)")
CHUO = Way("07", "中央線快速", "東京方面 (上り)")
CHUO_O = Way("02", "中央線快速", "東京方面 (上り)")
IKEBUKURO, SHINJUKU, OCHANOMIZU = "0108", "0866", "0384"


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
        jreast._CHOICES,
        jreast._UNSAVED,
    )
    for cache in caches:
        cache.clear()
    yield
    for cache in caches:
        cache.clear()


def provider_for(hass, tmp_path, *, key: str | None = None) -> JrEastProvider:
    return create_provider(
        "jreast",
        async_get_clientsession(hass),
        key,
        network=NETWORK.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="en",
    )


def reader() -> JrEastProvider:
    """A provider with no session: for what reads and joins pages, with nothing on the network."""
    return JrEastProvider(None, network=NETWORK.as_dict())


def clock(minutes: float) -> str:
    """The time `minutes` from now in Tokyo, as the pages write it."""
    hms = data.gtfs_time(minutes, ZONE)
    return f"{int(hms[:2]) % 24}:{hms[3:5]}"


def mock_site(aioclient_mock, site: Site, overrides: dict[str, dict] | None = None) -> None:
    """The pages of the site answer; any other page of the website is a failure of the test (nothing is mocked)."""
    for url, answer in (overrides or {}).items():
        aioclient_mock.get(url, **answer)
    for page, text in site.pages().items():
        if url_of(page, site.month) not in (overrides or {}):
            aioclient_mock.get(url_of(page, site.month), text=text)


def requested(aioclient_mock) -> list[str]:
    return [str(call[1]) for call in aioclient_mock.mock_calls if call[1].host == jreast.HOST]


def pages_requested(aioclient_mock) -> set[str]:
    """The addresses asked for, without the website's name: `list0108`, `tt0108/010802` + the day, `train/150/9001`."""
    found = set()
    for url in requested(aioclient_mock):
        parts = url.removeprefix(jreast.ADDRESS).strip("/").removesuffix(".html").split("/")
        # `/timetable/list0108`, `/2701/timetable/tt0108/0108020`, `/2701/train/150/9001`: without the month.
        found.add(parts[1] if parts[0] == "timetable" else "/".join(parts[1:]).removeprefix("timetable/"))
    return found


def trip_calls(trip) -> list[tuple[str, int]]:
    return [(call.station, call.departure // 60) for call in trip.calls]


def assemble(site: Site, stations: tuple[str, ...] = (), **kwargs) -> dict[str, station_pages.PageTrip]:
    """The trains of the pages of a site (as stored: with their kind of day), by identifier."""
    pages = {page: _stored(page, text) for page, text in site.pages().items()}
    provider = reader()
    provider._journey_stations = frozenset(stations)
    provider._journey_segments = ()
    return {trip.id: trip for trip in provider.assemble(pages)} | kwargs


def _stored(page: Page, text: str) -> PageData:
    parsed = reader().parse_page(text)
    assert parsed is not None, page
    return PageData(0.0, parsed[0], parsed[1])


# ── The stations and the lines ──────────────────────────────────────────────────────────────────────────────────────
def test_the_stations_and_lines_are_consistent() -> None:
    assert len(STATIONS) == 1674
    ids = {s.id for s in STATIONS}
    assert len(ids) == 1674 and all(len(i) == 4 and i.isdigit() for i in ids)
    # Where the stations are (Wikidata): all but one, in Japan; the kana as the website writes them.
    assert [s.name for s in STATIONS if s.latitude is None] == ["文挾"]
    assert min(s.latitude for s in STATIONS if s.latitude) > 31 and max(s.latitude for s in STATIONS if s.latitude) < 42
    assert all(s.kana for s in STATIONS)
    assert BY_NAME["新宿"].en == "Shinjuku" and BY_NAME["池袋"].id == "0108"
    lines = jreast.LINES
    assert len(lines) == 81 and len({line.id for line in lines}) == 81
    assert {stop.station for line in lines for stop in line.stops} <= ids
    assert all(len(line.stops) >= 2 for line in lines)
    # The parts of the lines the list jumps over are lines of their own (the order of those is doubtful).
    assert sorted(jreast.jreast_data.SPLIT) == ["信越本線", "南武線", "水郡線"]
    assert len([line for line in lines if line.name == "信越本線"]) == 3
    # The three stations of the same name are three stations.
    assert len(jreast._BY_NAME["大久保"]) == 2


def test_jr_east_is_a_provider_of_journeys() -> None:
    assert issubclass(JrEastProvider, StationPagesProvider)
    assert PROVIDERS["jreast"] is JrEastProvider
    assert JrEastProvider.journeys and JrEastProvider.needs_network and JrEastProvider.api_key_mode == "optional"
    assert JrEastProvider.networks == (NETWORK,)
    assert not NETWORK.realtime_urls and not NETWORK.alerts_urls
    assert ("jreast", "jreast") in [(c.id, n.id) for c, n in journey_networks()]
    assert "timetables.jreast.co.jp" in reader().attribution and "private use" in reader().attribution


# ── Reading a page ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_an_index_is_read() -> None:
    ways = [SAIKYO_DOWN, Way("91", "相鉄線直通", "相鉄線方面 (下り)")]
    text = index_html(SHINJUKU, ways)
    assert reader().parse_page(text) == (
        "2027-01",
        [["01", "埼京線・川越線", "大宮・川越方面 (下り)", "01"], ["91", "相鉄線直通", "相鉄線方面 (下り)", "01"]],
    )
    # A line with a page for one kind of day only.
    assert reader().parse_page(index_html(SHINJUKU, ways[:1], days="1"))[1] == [
        ["01", "埼京線・川越線", "大宮・川越方面 (下り)", "1"]
    ]


def test_an_index_of_a_closed_line_is_read_with_no_page() -> None:
    # Minami-Shinjo on 2026-12-25: the Rikuu East Line is closed, every day of both directions is greyed out.
    closed = '<td class="inactive">平日</td>\n<td class="inactive">土曜・休日</td>'
    row = "<tr>\n<th>陸羽東線</th>\n<td>{}</td>\n" + closed + "\n</tr>"
    text = index_html("1486", []).replace(
        "<tbody>", "<tbody>" + row.format("新庄方面 (下り)") + row.format("鳴子温泉・古川方面 (上り)")
    )
    assert reader().parse_page(text) == (
        "",
        [["", "陸羽東線", "新庄方面 (下り)", ""], ["", "陸羽東線", "鳴子温泉・古川方面 (上り)", ""]],
    )
    # One open line next to it: the closed one is left out, as before.
    text = index_html(SHINJUKU, [SAIKYO_DOWN]).replace("<tbody>", "<tbody>" + row.format("新庄方面 (下り)"))
    assert reader().parse_page(text) == ("2027-01", [["01", "埼京線・川越線", "大宮・川越方面 (下り)", "01"]])


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<html><body>Service unavailable</body></html>",
        index_html(SHINJUKU, []),
        # Two months in one index: nothing says which timetable it is.
        index_html(SHINJUKU, [SAIKYO_DOWN])
        .replace("2701/timetable/tt0866/086601", "2703/timetable/tt0866/086601", 1)
        .replace("</tbody>", index_html(SHINJUKU, [Way("02", "x", "y")]) + "</tbody>"),
    ],
)
def test_an_index_that_cannot_be_read(text: str) -> None:
    assert reader().parse_page(text) is None


def timetable(rows, meanings=None, extra="") -> str:
    return timetable_html("新宿", SAIKYO_UP, rows, meanings, extra)


def test_a_timetable_page_is_read_with_its_own_legend() -> None:
    rows = [
        ("9001", minute("6:43"), "快速", "新木場", (), "150"),
        ("9002", minute("6:55"), "普通", "大崎", ("●",), "150"),
        ("9003", minute("0:05"), "普通", "新木場", ("◆", "■"), "060"),
        ("", minute("7:10"), "普通", "新木場", (), "150"),
    ]
    revision, found = reader().parse_page(timetable(rows, extra=' data-ext="F"'))
    assert revision == ""
    meta = found[0]
    assert meta[:3] == ["tt", "埼京線・川越線", "大崎方面 (上り)"]
    # What the abbreviations mean is the page's own, and the marks too.
    assert meta[3]["types"] == {"快": "快速", "無印": "普通"}
    assert meta[3]["dests"] == {"無印": "新木場", "大": "大崎"}
    assert meta[3]["marks"] == {"●": "当駅始発", "◆": "運転日注意", "■": "時刻変更"}
    # Each departure: the number of the train's page, the minute of the service day (0:05 is 24:05), the folder.
    assert found[1:] == [
        ["9001", 6 * 60 + 43, "快", "無印", [], "150"],
        ["9002", 6 * 60 + 55, "無印", "大", ["●"], "150"],
        ["", 7 * 60 + 10, "無印", "無印", [], ""],
        ["9003", 24 * 60 + 5, "無印", "無印", ["◆", "■"], "060"],
    ]


def test_an_hour_with_no_departure_is_no_departure() -> None:
    # The site writes an empty cell for an hour no train leaves in (a rapid that does not stop at midday).
    empty = (
        '<tr id="time_11">\n<td>11時</td>\n<td>\n'
        '<div class="timetable_time"><br /><span class="minute"><br /></span></div>\n</td>\n</tr>'
    )
    page = timetable([("9001", minute("6:43"), "普通", "新木場", (), "150")])
    page = page.replace('<tr id="time_6">', empty + '\n<tr id="time_6">')
    assert 'id="time_11"' in page
    assert reader().parse_page(page)[1][1:] == [["9001", 6 * 60 + 43, "無印", "無印", [], "150"]]


def test_abbreviations_that_share_a_meaning_are_each_read() -> None:
    page = timetable([("9001", minute("6:43"), "普通", "新木場", (), "150")]).replace(
        "<span>無印=普通</span>", "<span>無印・普=普通</span>"
    )
    assert reader().parse_page(page)[1][0][3]["types"] == {"無印": "普通", "普": "普通"}
    marked = timetable([("9001", 400, "普通", "大崎", ("◆",), "150")], {"◆": "運転日注意"}).replace(
        "◆=運転日注意", "(斜体)◆=運転日注意"
    )
    assert reader().parse_page(marked)[1][0][3]["marks"] == {"◆": "運転日注意"}


@pytest.mark.parametrize(
    "text",
    [
        "",
        timetable([]),
        timetable([("9001", 400, "普通", "大崎", (), "150")]).replace('class="minute"', 'class="mn"'),
        timetable([("9001", 400, "普通", "大崎", (), "150")]).replace("<h2>", "<h3>").replace("</h2>", "</h3>"),
        timetable([("9001", 400, "普通", "大崎", (), "150")]).replace(
            '<span class="minute">40', '<span class="minute">75'
        ),
    ],
)
def test_a_timetable_page_that_cannot_be_read(text: str) -> None:
    assert reader().parse_page(text) is None


def test_a_page_of_a_train_is_read() -> None:
    days = (date(2026, 12, 28), date(2026, 12, 29), date(2027, 1, 4))
    text = train_html(
        "2260K",
        "普通",
        "平日運転",
        ((IKEBUKURO, None, "22:22"), (SHINJUKU, "22:31", "22:32"), (OCHANOMIZU, "0:05", None)),
        days,
    )
    revision, rows = reader().parse_page(text)
    assert revision == ""
    assert rows[0] == ["train", "2260K", "普通", ["平日運転"], ["2026-12-28", "2026-12-29", "2027-01-04"]]
    # Arrival and departure; the hours after midnight go on (0:05 is 24:05).
    assert rows[1:] == [["0108", None, 22 * 60 + 22], ["0866", 22 * 60 + 31, 22 * 60 + 32], ["0384", 24 * 60 + 5, None]]
    assert reader().parse_page(train_html("1", "普通", "x", (), days)) is None


# ── Joining the trains ──────────────────────────────────────────────────────────────────────────────────────────────
def saikyo(number: str, at: str, then: str, **kwargs) -> Train:
    """A train from Ikebukuro to Shinjuku on the Saikyo line (it goes on beyond: it is seen at both)."""
    return Train(
        number, ((IKEBUKURO, at, SAIKYO_UP_I), (SHINJUKU, then, SAIKYO_UP)), kwargs.pop("destination", "大崎"), **kwargs
    )


def test_the_departures_are_joined_by_the_number_of_the_train() -> None:
    site = Site().add(saikyo("9001", "8:00", "8:05"), saikyo("9002", "8:10", "8:16", kind="快速"))
    trips = assemble(site)
    assert trip_calls(trips["0-9001"]) == [(IKEBUKURO, 8 * 60), (SHINJUKU, 8 * 60 + 5)]
    assert trip_calls(trips["1-9002"]) == [(IKEBUKURO, 8 * 60 + 10), (SHINJUKU, 8 * 60 + 16)]
    first = trips["0-9001"]
    # A plain train shows its destination only; the line is the list's (埼京線), the kind of day the page's.
    assert (first.headsign, first.headsign_en, first.line, first.service) == ("大崎", "Ōsaki", "29", "weekday")
    assert (trips["1-9002"].headsign, trips["1-9002"].headsign_en) == ("快速 大崎", "Rapid Ōsaki")
    assert trips["1-9002"].service == "holiday"
    # Every train of both kinds of day is there once.
    assert len(trips) == 4


def test_the_same_number_another_day_is_another_train() -> None:
    site = Site().add(
        saikyo("9001", "8:00", "8:05", days=("0",)),
        # The number comes again on the holiday pages, at other times: not joined to the weekday train.
        saikyo("9001", "9:30", "9:36", days=("1",)),
    )
    trips = assemble(site)
    assert trip_calls(trips["0-9001"]) == [(IKEBUKURO, 480), (SHINJUKU, 485)]
    assert trip_calls(trips["1-9001"]) == [(IKEBUKURO, 570), (SHINJUKU, 576)]


def test_a_departure_with_no_number_is_a_train_of_its_own() -> None:
    site = Site().add(saikyo("", "8:00", "8:05", days=("0",)), saikyo("", "8:10", "8:15", days=("0",)))
    trips = [trip for trip in assemble(site).values() if trip.service == "weekday"]
    assert sorted(trip_calls(trip) for trip in trips) == [
        [(IKEBUKURO, 480)],
        [(IKEBUKURO, 490)],
        [(SHINJUKU, 485)],
        [(SHINJUKU, 495)],
    ]


def test_a_train_that_goes_round_a_loop_is_two_trains_until_its_page_is_read() -> None:
    loop = (
        (IKEBUKURO, "18:13", YAMANOTE_I),
        (SHINJUKU, "18:22", YAMANOTE),
        (IKEBUKURO, "19:20", YAMANOTE_I),
        (SHINJUKU, "19:29", YAMANOTE),
    )
    site = Site().add(Train("1762", loop, "環状運転", days=("0",)))
    trips = assemble(site)
    assert trip_calls(trips["0-1762"]) == [(IKEBUKURO, 18 * 60 + 13), (SHINJUKU, 18 * 60 + 22)]
    assert trip_calls(trips["0-1762-1"]) == [(IKEBUKURO, 19 * 60 + 20), (SHINJUKU, 19 * 60 + 29)]
    # With the page of the train, which says it all: one trip.
    stops = (
        (IKEBUKURO, None, "18:13"),
        (SHINJUKU, "18:21", "18:22"),
        (IKEBUKURO, "19:19", "19:20"),
        (SHINJUKU, "19:29", None),
    )
    full = assemble(Site().add(Train("1762", loop, "環状運転", days=("0",), stops=stops)))
    assert len(full) == 1 and len(full["0-1762"].calls) == 4


def test_the_legend_of_each_page_is_its_own() -> None:
    """The same abbreviation, another meaning on another page: nothing is carried from a page to another."""
    one = Train("9001", ((IKEBUKURO, "8:00", SAIKYO_UP_I),), "新宿", "快速", days=("0",))
    two = Train("9002", ((SHINJUKU, "8:10", SAIKYO_UP),), "大崎", "特急", days=("0",))
    site = Site().add(one, two)
    pages = site.pages()
    # On the first page 快 is the Rapid; on the second page 特 is a Limited express: change the first's 快 to 特.
    other = pages[Page(IKEBUKURO + "02", "0")].replace("快=快速", "快=特別快速")
    stored = {page: _stored(page, text) for page, text in pages.items() if page.direction == "0"}
    stored[Page(IKEBUKURO + "02", "0")] = _stored(Page("x", "0"), other)
    provider = reader()
    provider._journey_stations = frozenset()
    trips = {trip.id: trip for trip in provider.assemble(stored)}
    assert trips["0-9001"].headsign == "特別快速 新宿" and trips["0-9002"].headsign == "特急 大崎"


def test_the_line_of_a_trip_is_the_list_s_or_its_own() -> None:
    provider = reader()
    assert provider._route("埼京線・川越線", SHINJUKU) == "29"
    assert provider._route("中央・総武線各駅停車", OCHANOMIZU) == "39"
    assert provider._route("中央線快速", SHINJUKU) == provider._route("中央本線", SHINJUKU)
    assert provider._route("成田エクスプレス", SHINJUKU) == "page:成田エクスプレス"
    lines = {line.id: line for line in provider.lines_for([])}
    assert "page:成田エクスプレス" not in lines
    trip = station_pages.PageTrip("x", "page:成田エクスプレス", "weekday", "h", "h", "", 0, [])
    extra = {line.id: line for line in provider.lines_for([trip])}["page:成田エクスプレス"]
    assert (extra.name, extra.en, extra.stops) == ("成田エクスプレス", None, ())


# ── Trains that do not run every day, arrivals ──────────────────────────────────────────────────────────────────────
def test_a_train_that_does_not_run_every_day_is_left_out_or_has_its_days() -> None:
    marked = saikyo("9001", "8:00", "8:05", marks=("◆",), days=("0",))
    plain = saikyo("9002", "8:10", "8:15", days=("0",))
    provider = reader()
    provider._journey_stations = frozenset()
    pages = {page: _stored(page, text) for page, text in Site().add(marked, plain).pages().items()}
    # No page of the train: it is not shown as a daily train.
    assert [trip.id for trip in provider.assemble(pages)] == ["0-9002"]
    assert provider.left_out == 1
    # The page of the train says on which days: those, and only those.
    days = (date(2027, 1, 12), date(2027, 1, 13))
    stops = ((IKEBUKURO, None, "8:00"), (SHINJUKU, "8:05", "8:06"))
    both = Site().add(
        Train("9001", marked.calls, "大崎", marks=("◆",), days=("0", "1"), stops=stops, runs_on=days), plain
    )
    pages = {page: _stored(page, text) for page, text in both.pages().items()}
    trips = {trip.id: trip for trip in provider.assemble(pages)}
    # The same train on the two kinds of day: one trip, with its dates, and the number its page gives.
    assert sorted(trips) == ["0-9001", "0-9002"] and trips["0-9001"].dates == days
    assert trips["0-9002"].dates == () and provider.left_out == 0


def test_the_arrival_at_the_end_of_a_run() -> None:
    """A train that ends at Shinjuku shows no departure there: its page says when it arrives, else the shortest run of
    a train of the same type is used, else nothing is guessed."""
    ends = [
        Train(f"900{n}", ((IKEBUKURO, f"8:{n * 10:02d}", SAIKYO_UP_I),), "新宿", days=("0",), kind=kind)
        for n, kind in ((0, "普通"), (1, "普通"), (2, "快速"), (3, "特急"))
    ]
    # Trains that go on show both: the runs of a plain and of a rapid train are learned from them.
    through = [
        saikyo("9100", "7:00", "7:05", days=("0",)),
        saikyo("9101", "7:10", "7:17", days=("0",)),
        saikyo("9102", "7:20", "7:24", days=("0",), kind="快速"),
    ]
    site = Site().add(*ends, *through)
    trips = assemble(site, (IKEBUKURO, SHINJUKU))
    assert trip_calls(trips["0-9000"]) == [(IKEBUKURO, 480), (SHINJUKU, 485)]  # the shortest of the plain trains
    assert [c.board for c in trips["0-9000"].calls] == [True, False]
    assert trip_calls(trips["0-9001"]) == [(IKEBUKURO, 490), (SHINJUKU, 495)]
    assert trip_calls(trips["0-9002"]) == [(IKEBUKURO, 500), (SHINJUKU, 504)]  # a rapid one: the rapid trains' run
    # A type no train of which went there: the shortest of any type.
    assert trip_calls(trips["0-9003"]) == [(IKEBUKURO, 510), (SHINJUKU, 514)]
    # With its page: what it says (6 minutes), and the stops it shows.
    exact = Train(
        "9000",
        ends[0].calls,
        "新宿",
        days=("0",),
        stops=((IKEBUKURO, None, "8:00"), (SHINJUKU, "8:06", None)),
    )
    trips = assemble(Site().add(exact, *through), (IKEBUKURO, SHINJUKU))
    assert trip_calls(trips["0-9000"]) == [(IKEBUKURO, 480), (SHINJUKU, 486)]
    # No train seen at both stations: nothing is guessed.
    assert len(assemble(Site().add(*ends), (IKEBUKURO, SHINJUKU))["0-9000"].calls) == 1


def test_the_trains_do_not_depend_on_the_journey_that_asks() -> None:
    """The timetable is shared by every entry: whichever builds it, it holds the same trains and the same arrivals."""
    site = Site().add(
        Train("9000", ((IKEBUKURO, "8:00", SAIKYO_UP_I),), "新宿", days=("0",)),
        saikyo("9100", "7:00", "7:05", days=("0",)),
    )
    of_the_journey = assemble(site, (IKEBUKURO, SHINJUKU))
    assert trip_calls(of_the_journey["0-9000"]) == [(IKEBUKURO, 480), (SHINJUKU, 485)]
    assert assemble(site, (OCHANOMIZU,)) == assemble(site) == of_the_journey


def test_a_train_marked_at_one_station_only_is_not_daily() -> None:
    """The mark may be on one page and not on the others: the train is left out whichever page is read first."""
    for marked in (SAIKYO_UP_I, SAIKYO_UP):
        site = Site().add(saikyo("9001", "8:00", "8:05", days=("0",)))
        pages = {}
        for page, plain in site.pages().items():
            text = plain
            way = SAIKYO_UP_I if page.code[:4] == IKEBUKURO else SAIKYO_UP
            if page.direction == "0" and way is marked:
                rows = [(*row[:4], ("◆",), row[5]) for row in site.rows(page.code[:4], way, "0")]
                text = timetable_html("駅", way, rows)
            pages[page] = _stored(page, text)
        provider = reader()
        assert provider.assemble(pages) == []
        assert provider.left_out == 1


# ── Which pages ─────────────────────────────────────────────────────────────────────────────────────────────────────
def world(*, yamanote: bool = True) -> Site:
    """Ikebukuro, Shinjuku, Ochanomizu, each with ways that go along and ways that do not (invented trains)."""
    first = clock(10)
    return Site().add(
        Train("9001", ((IKEBUKURO, first, SAIKYO_UP_I), (SHINJUKU, clock(15), SAIKYO_UP)), "大崎"),
        *(
            [Train("9002", ((IKEBUKURO, clock(12), YAMANOTE_I), (SHINJUKU, clock(21), YAMANOTE)), "環状運転")]
            if yamanote
            else []
        ),
        Train("9003", ((IKEBUKURO, clock(14), SAIKYO_DOWN_I), (SHINJUKU, clock(8), SAIKYO_DOWN)), "大宮"),
        Train("9004", ((SHINJUKU, clock(9), YAMANOTE_BACK),), "池袋"),
        Train(
            "9005",
            ((SHINJUKU, clock(11), SOBU), (OCHANOMIZU, clock(20), Way("03", "中央・総武線各駅停車", "千葉方面"))),
            "千葉",
        ),
        Train("9006", ((SHINJUKU, clock(30), CHUO), (OCHANOMIZU, clock(38), CHUO_O)), "東京"),
    )


def place(name: str, *stops: tuple[str, str]) -> journeys.Place:
    return journeys.Place(name, stops)


def at_station(name: str) -> journeys.Place:
    return place(name, (KEY_OF, BY_NAME[name].id))


async def plan(hass, providers, origin: journeys.Place, destination: journeys.Place) -> list[journeys.Journey]:
    networks, _ = await load_networks(hass, providers, scope=(origin, destination))
    return await hass.async_add_executor_job(
        partial(journeys.plan, networks, {}, origin.stops, destination.stops, dt_util.now(), count=3)
    )


async def test_a_direct_journey_reads_the_stations_and_the_ways_along_it_only(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world())
    provider = provider_for(hass, tmp_path)
    found = await plan(hass, [provider], at_station("池袋"), at_station("新宿"))
    [train] = found[0].trains
    assert (train.network, train.line.short_name, train.origin, train.destination) == (
        KEY_OF,
        "Saikyō Line",
        "Ikebukuro",
        "Shinjuku",
    )
    assert 9 <= minutes_from_now(train.departure) <= 10.1 and 14 <= minutes_from_now(train.arrival) <= 15.1
    # The two indexes; at Ikebukuro the ways toward Shinjuku, at Shinjuku the ways that go on: both kinds of day.
    # Not the ways that go the other way (the Saikyo toward Omiya, the Yamanote the other way round, the Sobu line).
    assert pages_requested(aioclient_mock) == {
        "list0108",
        "list0866",
        *(f"tt0108/0108{dd}{day}" for dd in ("02", "06") for day in "01"),
        *(f"tt0866/0866{dd}{day}" for dd in ("02", "11") for day in "01"),
    }


def minutes_from_now(moment: datetime) -> float:
    return (moment - dt_util.now()).total_seconds() / 60


async def test_a_journey_with_a_change_reads_the_stations_of_the_change(hass, aioclient_mock, tmp_path) -> None:
    """Ikebukuro to Ochanomizu: the Saikyo line to Shinjuku, the Chuo line from there. Nothing between."""
    mock_site(aioclient_mock, world(yamanote=False))
    provider = provider_for(hass, tmp_path)
    found = await plan(hass, [provider], at_station("池袋"), at_station("御茶ノ水"))
    assert [(t.line.short_name, t.origin, t.destination) for t in found[0].trains] == [
        ("Saikyō Line", "Ikebukuro", "Shinjuku"),
        ("Chūō Main Line", "Shinjuku", "Ochanomizu"),
    ]
    assert found[0].changes == 1
    pages = pages_requested(aioclient_mock)
    # The stations of the way are these three: no other station's index or timetable, and the ways that go along.
    assert {page[2:6] for page in pages if page.startswith("tt")} == {IKEBUKURO, SHINJUKU, OCHANOMIZU}
    assert {page[4:] for page in pages if page.startswith("list")} == {IKEBUKURO, SHINJUKU, OCHANOMIZU}
    assert {page[7:] for page in pages if page.startswith("tt")} >= {"0108020", "0866070", "0384020", "0866021"}
    # The Sobu line's way (it serves both stations) is read as well; the Saikyo line toward Omiya is not.
    assert "tt0866/0866030" in pages and not any(page.startswith("tt0866/086601") for page in pages)


def test_the_stations_of_a_way_come_from_the_map() -> None:
    where = reader().line_map
    assert where.waypoints({IKEBUKURO}, {SHINJUKU}) == [IKEBUKURO, SHINJUKU]
    assert where.waypoints({IKEBUKURO}, {OCHANOMIZU}) == [IKEBUKURO, SHINJUKU, OCHANOMIZU]
    # A station that is not on any line of the lists.
    assert where.waypoints({"nowhere"}, {SHINJUKU}) == []
    assert where.waypoints({IKEBUKURO}, {"nowhere"}) == []
    assert where.reach({IKEBUKURO})[SHINJUKU] == 1


async def test_the_pages_of_a_followed_station_are_all_its_pages(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world())
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Shinjuku") if s.id == SHINJUKU]
    provider.follow([stop])
    result = (await provider.departures([stop]))[stop.key]
    # Every way of the station (the six of the invented trains), both kinds of day, and its index: nothing else.
    assert pages_requested(aioclient_mock) == {"list0866"} | {
        f"tt0866/0866{dd}{day}" for dd in ("01", "02", "03", "07", "10", "11") for day in "01"
    }
    assert result and all(d.line for d in result)
    assert all(call[3]["User-Agent"].startswith("ha-public-transport") for call in aioclient_mock.mock_calls)


async def test_the_search_needs_no_page(hass, aioclient_mock, tmp_path) -> None:
    provider = provider_for(hass, tmp_path)
    await provider.prepare()
    for query in ("shinjuku", "新宿", "しんじゅく"):
        assert [s.id for s in await provider.search_stops(query) if s.name in ("Shinjuku", "新宿")] == [SHINJUKU]
    [stop] = [s for s in await provider.search_stops("Shinjuku") if s.id == SHINJUKU]
    assert "Saikyō Line" in [line.short_name for line in await provider.lines_at_stop(stop)]
    assert aioclient_mock.call_count == 0


async def test_a_mixed_journey_reads_toward_the_nearest_gateways_only(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world())
    provider = provider_for(hass, tmp_path)
    near = {SHINJUKU, OCHANOMIZU, "0288", "0290", "0319"}
    provider.journey_scope({IKEBUKURO}, set(), near)
    # Ikebukuro to the three gateways nearest to it (by the lines of the lists), not to the others.
    assert len(provider._journey_segments) >= 1
    assert SHINJUKU in provider._journey_stations
    assert len({g for g in near if g in provider._journey_stations}) <= jreast.MAX_GATEWAYS
    provider.journey_scope(set(), {OCHANOMIZU}, {SHINJUKU})
    assert provider._journey_segments == ((SHINJUKU, OCHANOMIZU),)


# ── Trains whose page is read ───────────────────────────────────────────────────────────────────────────────────────
def ending(number: int, minutes: float, **kwargs) -> Train:
    """A train that ends at Shinjuku, with the stops of its page."""
    start = clock(minutes)
    end = clock(minutes + 6)
    return Train(
        f"92{number:02d}",
        ((IKEBUKURO, start, SAIKYO_UP_I),),
        "新宿",
        days=("0", "1"),
        stops=((IKEBUKURO, None, start), (SHINJUKU, end, None)),
        **kwargs,
    )


async def test_the_pages_of_the_trains_that_end_at_the_journey_are_read_up_to_a_limit(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(jreast, "TRAIN_PAGES", 3)
    site = world().add(*(ending(n, 20 + 10 * n) for n in range(6)))
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    found = await plan(hass, [provider], at_station("池袋"), at_station("新宿"))
    trains = {page for page in pages_requested(aioclient_mock) if page.startswith("train/")}
    # The soonest three, and no more; they say when they arrive, the others are estimated.
    assert trains == {"train/150/9200", "train/150/9201", "train/150/9202"}
    assert found
    static = await provider.timetable()
    numbers = {static.trips[t][4] for t in static.trips if static.trips[t][4]}
    assert numbers == {"9200", "9201", "9202"}


async def test_a_page_of_a_train_that_cannot_be_read_leaves_the_estimate(hass, aioclient_mock, tmp_path) -> None:
    site = world().add(ending(0, 20))
    overrides = {url_of(Page("150-9200", jreast.TRAIN)): {"status": 500}}
    mock_site(aioclient_mock, site, overrides)
    provider = provider_for(hass, tmp_path)
    await plan(hass, [provider], at_station("池袋"), at_station("新宿"))
    static = await provider.timetable()
    assert {t for t in static.trips if t.endswith("9200")}  # the train is there, from the timetable pages


NEEDED = (("0108", "02"), ("0108", "06"), ("0866", "02"), ("0866", "11"))


# ── The month of the timetable ──────────────────────────────────────────────────────────────────────────────────────
async def test_a_new_month_is_found_in_the_index(hass, aioclient_mock, tmp_path, monkeypatch) -> None:
    """The address of the pages holds the month: when a page is gone, the index says the new one."""
    wall = [datetime(2026, 12, 23, 9, 0).timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    site = world()
    mock_site(aioclient_mock, site)
    provider = provider_for(hass, tmp_path)
    await plan(hass, [provider], at_station("池袋"), at_station("新宿"))
    assert all("/2701/" in url or "/timetable/list" in url for url in requested(aioclient_mock))
    # The website moves on to another month: the old addresses are gone.
    aioclient_mock.clear_requests()
    aioclient_mock.mock_calls.clear()
    new = world()
    new.month = "2703"
    for page, text in new.pages().items():
        aioclient_mock.get(url_of(page, "2703"), text=text)
    for page in site.pages():
        if page.direction != jreast.LIST:
            aioclient_mock.get(url_of(page, "2701"), status=404)
    wall[0] += 8 * 86400
    networks, _ = await load_networks(hass, [provider], refresh=True, scope=(at_station("池袋"), at_station("新宿")))
    assert networks
    asked = requested(aioclient_mock)
    # The index first (a page of the old month answers 404), then the pages of the new month, none from the old again.
    assert any("/timetable/list0" in url for url in asked) and any("/2703/timetable/tt0108/" in url for url in asked)
    store = provider._store()
    assert {d.revision for d in store.usable(wall[0]).values()} == {"2027-03"}
    assert {p for p in store.usable(wall[0]) if p.direction in ("0", "1")} == {
        Page(f"{station}{dd}", day) for station, dd in NEEDED for day in "01"
    }


# ── Polite reading ──────────────────────────────────────────────────────────────────────────────────────────────────
async def test_a_refusal_stops_the_reading_for_a_day(hass, aioclient_mock, tmp_path, monkeypatch, caplog) -> None:
    monkeypatch.setattr(station_pages, "_wall", lambda: datetime(2026, 12, 23, 9, 0).timestamp())
    mock_site(aioclient_mock, world(), {url_of(Page(SHINJUKU + "02", "0")): {"status": 403}})
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Shinjuku") if s.id == SHINJUKU]
    provider.follow([stop])
    with caplog.at_level(logging.ERROR):
        await provider.departures([stop])
    assert "HTTP 403" in caplog.text and "Nothing works around the refusal" in caplog.text
    count = aioclient_mock.call_count
    with pytest.raises(ProviderRateLimitError, match="refused the requests"):
        await provider.read_pages()
    assert aioclient_mock.call_count == count


async def test_no_key_is_ever_sent_to_the_site(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world())
    provider = provider_for(hass, tmp_path, key=KEY)
    await plan(hass, [provider], at_station("池袋"), at_station("新宿"))
    assert aioclient_mock.call_count > 0
    for call in aioclient_mock.mock_calls:
        assert KEY not in str(call[1]) and "consumerKey" not in str(call[1])
        assert set(call[3]) == {"User-Agent", "Accept"}


async def test_the_year_end_is_the_holiday_timetable(hass, aioclient_mock, tmp_path, monkeypatch) -> None:
    """From December 30 to January 3, as the calendars of the pages of two trains say (see `EXTRA_HOLIDAYS`)."""
    monkeypatch.setattr(station_pages, "_wall", lambda: datetime(2026, 12, 23, 12, 0).timestamp())
    mock_site(aioclient_mock, world())
    provider = provider_for(hass, tmp_path)
    await plan(hass, [provider], at_station("池袋"), at_station("新宿"))
    static = await provider.timetable()
    for day in (date(2026, 12, 30), date(2026, 12, 31), date(2027, 1, 1), date(2027, 1, 2), date(2027, 1, 3)):
        assert static.runs("HOLIDAY", day) and not static.runs("WEEKDAY", day)
    assert static.runs("WEEKDAY", date(2026, 12, 29)) and static.runs("WEEKDAY", date(2027, 1, 4))
    # Coming-of-Age Day, a Monday, and an ordinary Saturday.
    assert static.runs("HOLIDAY", date(2027, 1, 11)) and static.runs("HOLIDAY", date(2027, 1, 16))


async def test_the_days_of_a_train_are_a_service_of_their_own(hass, aioclient_mock, tmp_path) -> None:
    """A train whose page says the days it runs: those days, whatever the kind of day of the page it was seen in."""
    day = dt_util.now().date() + timedelta(days=2)
    start = clock(20)
    marked = Train(
        "9300",
        ((IKEBUKURO, start, SAIKYO_UP_I), (SHINJUKU, clock(25), SAIKYO_UP)),
        "大崎",
        marks=("◆",),
        stops=((IKEBUKURO, None, start), (SHINJUKU, clock(25), None)),
        runs_on=(day,),
        written="運転日注意",
    )
    mock_site(aioclient_mock, world().add(marked))
    provider = provider_for(hass, tmp_path)
    await plan(hass, [provider], at_station("池袋"), at_station("新宿"))
    static = await provider.timetable()
    [service] = {v[1] for t, v in static.trips.items() if t.endswith("9300")}
    assert static.runs(service, day) and not static.runs(service, day + timedelta(days=1))
    assert not static.runs(service, day - timedelta(days=1))
    assert "9300" in {v[4] for v in static.trips.values()}


# ── The flow and the entry ──────────────────────────────────────────────────────────────────────────────────────────
async def test_the_departures_flow(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world())
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    options = result["data_schema"].schema["provider"].config["options"]
    assert [o["label"] for o in options if o["value"] == "jreast"] == ["JR East — Japan"]
    result = await _step(hass, result, {"provider": "jreast"})
    assert (result["type"], result["step_id"]) == (FlowResultType.MENU, "scope")
    result = await _step(hass, result, {"next_step_id": "station"})
    result = await _step(hass, result, {"network": "jreast"})
    # The search and the lines of a station need no page.
    assert result["step_id"] == "search"
    result = await _step(hass, result, {"query": "Shinjuku"})
    options = result["data_schema"].schema["stop"].config["options"]
    stop = next(o["value"] for o in options if o["label"].startswith("Shinjuku · Train"))
    result = await _step(hass, result, {"stop": stop})
    assert result["step_id"] == "lines" and aioclient_mock.call_count == 0
    result = await _step(hass, result, {"lines": ["29"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == f"jreast:jreast_train:{SHINJUKU}"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["result"].state is ConfigEntryState.LOADED
    state = hass.states.get("sensor.jr_east_shinjuku_next_departure")
    assert state.attributes["departures"] and "timetables.jreast.co.jp" in state.attributes["attribution"]
    assert {p for p in pages_requested(aioclient_mock) if p.startswith("list")} == {"list0866"}


async def _journey_flow(hass, origin: str, destination: str):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": "jreast"})
    result = await _step(hass, result, {"next_step_id": "journey"})
    assert {"value": KEY_OF, "label": "JR East — Tokyo, Tohoku, Koshinetsu"} in (
        result["data_schema"].schema["companies"].config["options"]
    )
    result = await _step(hass, result, {"companies": [KEY_OF]})
    for query in (origin, destination):
        result = await _step(hass, result, {"query": query})
        options = result["data_schema"].schema["station"].config["options"]
        station = next(o["value"] for o in options if o["label"].startswith(f"{query} · JR East"))
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"station": station})
    return result


async def test_a_journey_flow_shows_the_reading_of_the_pages(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world())
    result = await _journey_flow(hass, "Ikebukuro", "Shinjuku")
    assert (result["type"], result["step_id"]) == (FlowResultType.SHOW_PROGRESS, "pages")
    assert result["description_placeholders"] == {"network": "JR East"}
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert result["type"] is FlowResultType.CREATE_ENTRY, (result.get("errors"), result.get("step_id"))
    assert result["title"] == "Ikebukuro → Shinjuku"
    assert result["data"]["origin"] == {"name": "Ikebukuro", "stops": [[KEY_OF, IKEBUKURO]]}
    assert "api_key" not in result["data"]
    await hass.async_block_till_done(wait_background_tasks=True)
    entry = result["result"]
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert state.attributes["journeys"][0]["legs"][0]["line"] == "Saikyō Line"
    assert state.attributes["attribution"].count("timetables.jreast.co.jp") == 1


async def test_a_journey_flow_whose_pages_cannot_be_read(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world(), {url_of(Page("010802", "0")): {"status": 429}})
    result = await _journey_flow(hass, "Ikebukuro", "Shinjuku")
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    assert (result["type"], result["step_id"], result["errors"]) == (
        FlowResultType.FORM,
        "destination",
        {"base": "cannot_connect"},
    )


async def test_a_journey_entry_reads_its_pages_in_the_background(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world())
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Ikebukuro → Shinjuku",
        unique_id="journey_jreast",
        data={
            "kind": "journey",
            "companies": [{"provider": "jreast", "network": NETWORK.as_dict()}],
            "origin": {"name": "Ikebukuro", "stops": [[KEY_OF, IKEBUKURO]]},
            "destination": {"name": "Shinjuku", "stops": [[KEY_OF, SHINJUKU]]},
            "api_key": KEY,
        },
    )
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert 9 <= minutes_from_now(datetime.fromisoformat(state.state)) <= 10.1
    assert len(requested(aioclient_mock)) == 10
    assert all(KEY not in str(call[1]) for call in aioclient_mock.mock_calls)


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
    mock_site(aioclient_mock, world())
    first, second = provider_for(hass, tmp_path), provider_for(hass, tmp_path)
    [ikebukuro] = [s for s in await first.search_stops("Ikebukuro") if s.id == IKEBUKURO]
    [shinjuku] = [s for s in await second.search_stops("Shinjuku") if s.id == SHINJUKU]
    first.follow([ikebukuro])
    await first.departures([ikebukuro])
    done = aioclient_mock.call_count
    aioclient_mock.mock_calls.clear()
    second.follow([shinjuku])
    await second.departures([shinjuku])
    # The second entry reads its own station's pages only; the first one's are still in the timetable.
    assert {p[:4] for p in pages_requested(aioclient_mock)} == {"list", "tt08"}
    assert len(list((tmp_path / "jreast.pages").glob("*_*.json"))) == done + aioclient_mock.call_count
    assert {d.line for d in (await first.departures([ikebukuro]))[ikebukuro.key]}
    assert sleeps and set(sleeps) == {2.0}


async def test_a_page_that_changed_keeps_the_last_one(hass, aioclient_mock, tmp_path, monkeypatch, caplog) -> None:
    wall = [datetime(2026, 12, 23, 9, 0).timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    mock_site(aioclient_mock, world())
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Shinjuku") if s.id == SHINJUKU]
    provider.follow([stop])
    before = {d.train_number for d in (await provider.departures([stop]))[stop.key]}
    # Later (the pages are old enough to be read again) a page answers something else (a layout that changed): the last
    # version stays, and a warning tells.
    aioclient_mock.clear_requests()
    mock_site(aioclient_mock, world(), {url_of(Page("086602", "0")): {"text": "<html><body>new design</body></html>"}})
    wall[0] += 60
    monkeypatch.setattr(station_pages, "PAGE_TTL", timedelta(seconds=30))
    monkeypatch.setattr(station_pages, "RENEW_PER_SYNC", 100)
    with caplog.at_level(logging.WARNING):
        await provider.timetable(refresh=True)
    assert "cannot be read" in caplog.text
    after = (await provider.departures([stop]))[stop.key]
    assert {d.train_number for d in after} == before


def test_the_yamanote_loop_is_closed_in_the_map_and_not_in_the_list() -> None:
    """The list of the line has its ends (大崎 and 品川) apart; the map has them next to each other (Wikidata)."""
    where = reader().line_map
    assert jreast.jreast_data.LOOPS == ("66",)
    assert where.waypoints({"0695"}, {"0788"}) == ["0695", "0788"]  # Gotanda to Shinagawa, by the Yamanote line
    assert where.waypoints({"0319"}, {"0788"}) == ["0319", "0788"]
    # The list of the line (the zip's map trips and their headsigns) is the website's, not closed.
    yamanote = next(line for line in jreast.LINES if line.id == "66")
    assert len(yamanote.stops) == 30 and yamanote.stops[0].station != yamanote.stops[-1].station
    # A direction that goes on from Shinjuku past Osaki (the Shonan-Shinjuku line toward Yokohama) is taken to go along
    # the way from Ikebukuro to Shinjuku: the shortest way south from Shinjuku is not back through Ikebukuro.
    row = ["09", "湘南新宿ライン", "横浜・大船方面 (南行)", "01"]
    assert reader()._goes_along(row, SHINJUKU, IKEBUKURO, SHINJUKU)
    assert not reader()._goes_along(
        ["08", "湘南新宿ライン", "高崎・宇都宮・東武日光方面 (北行)", "01"], SHINJUKU, IKEBUKURO, SHINJUKU
    )


async def test_the_trains_of_a_journey_are_the_same_whenever_it_is_planned(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    """At most `TRAIN_PAGES` for a journey and a renewal: planned again later (or after a restart), the same trains."""
    monkeypatch.setattr(jreast, "TRAIN_PAGES", 3)
    wall = [datetime.now().timestamp()]
    monkeypatch.setattr(station_pages, "_wall", lambda: wall[0])
    mock_site(aioclient_mock, world().add(*(ending(n, 20 + 10 * n) for n in range(6))))
    first = provider_for(hass, tmp_path)
    await plan(hass, [first], at_station("池袋"), at_station("新宿"))
    chosen = {page for page in pages_requested(aioclient_mock) if page.startswith("train/")}
    assert chosen == {"train/150/9200", "train/150/9201", "train/150/9202"}
    assert (tmp_path / "jreast.pages" / "trains.json").is_file()
    # Hours later, after a restart: the pages are on disk, the choice too; no train page is asked for again or added.
    wall[0] += 3 * 3600
    for cache in (
        gtfs_module._STATIC,
        journeys._NETWORKS,
        station_pages._STORES,
        station_pages._SITES,
        jreast._CHOICES,
    ):
        cache.clear()
    aioclient_mock.mock_calls.clear()
    second = provider_for(hass, tmp_path)
    await plan(hass, [second], at_station("池袋"), at_station("新宿"))
    assert aioclient_mock.call_count == 0
    assert {page.code for page in second._train_choice} == {"150-9200", "150-9201", "150-9202"}
    # And planned again in the same session, at another hour: the same.
    wall[0] += 3 * 3600
    second.journey_scope({IKEBUKURO}, {SHINJUKU}, set())
    await second.timetable()
    assert {page.code for page in second._train_choice} == {"150-9200", "150-9201", "150-9202"}
    assert aioclient_mock.call_count == 0
    # The timetable of another month: its trains are not those of the last one, the choice is made again.
    usable = second._store().usable(wall[0])
    timetables = {page for page in usable if page.direction != jreast.TRAIN}
    assert {page.code for page in second._trains(usable, timetables)} == {"150-9200", "150-9201", "150-9202"}
    later = {p: replace(d, revision="2027-03") if p.direction == jreast.LIST else d for p, d in usable.items()}
    monkeypatch.setattr(jreast, "TRAIN_PAGES", 2)
    assert len(second._trains(usable, timetables)) == 3
    assert len(second._trains(later, timetables)) == 2
    # A renewal (a week later): the choice is made again.
    wall[0] += 8 * 86400
    second.journey_scope({IKEBUKURO}, {SHINJUKU}, set())
    assert second._train_choice is None


# ── The whole network ───────────────────────────────────────────────────────────────────────────────────────────────
GENERIC_WAY = Way("01", "山手線", "東京方面 (内回り)")


def mock_whole_network(aioclient_mock) -> None:
    """The pages of `world()` answer first; every other station answers with an index of one line and direction, and
    the timetable page of it (invented)."""
    mock_site(aioclient_mock, world())
    index = index_html("0108", [GENERIC_WAY])
    page = timetable_html("池袋", GENERIC_WAY, [("", minute("10:00"), "普通", "東京", (), "")])
    aioclient_mock.get(re.compile(rf"{re.escape(jreast.ADDRESS)}/timetable/list\d{{4}}\.html"), text=index)
    aioclient_mock.get(
        re.compile(rf"{re.escape(jreast.ADDRESS)}/\d{{4}}/timetable/tt\d{{4}}/\d{{6}}[01]\.html"), text=page
    )


def shinjuku_pages() -> set[str]:
    return {"list0866"} | {f"tt0866/0866{dd}{day}" for dd in ("01", "02", "03", "07", "10", "11") for day in "01"}


def short(url: str) -> str:
    """An address as `pages_requested` writes it: `list0108`, `tt0108/0108010`, `train/150/9001`."""
    parts = url.removeprefix(jreast.ADDRESS).strip("/").removesuffix(".html").split("/")
    return parts[1] if parts[0] == "timetable" else "/".join(parts[1:]).removeprefix("timetable/")


def kind_of(url: str) -> str:
    return "train" if "/train/" in url else "list" if "/list" in url else "tt"


async def followed_shinjuku(hass, tmp_path, *, whole: bool = True):
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Shinjuku") if s.id == SHINJUKU]
    provider.follow([stop])
    provider.whole_network = whole
    return provider, stop


async def test_without_the_option_the_network_is_not_read(hass, aioclient_mock, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 50)
    mock_whole_network(aioclient_mock)
    provider, stop = await followed_shinjuku(hass, tmp_path, whole=False)
    await provider.departures([stop])
    await provider.departures([stop])
    assert pages_requested(aioclient_mock) == shinjuku_pages()


async def test_the_indexes_of_every_station_then_their_pages_and_no_train(
    hass, aioclient_mock, tmp_path, monkeypatch, caplog
) -> None:
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 600)
    mock_whole_network(aioclient_mock)
    provider, stop = await followed_shinjuku(hass, tmp_path)
    with caplog.at_level(logging.DEBUG):
        await provider.departures([stop])
    seen = requested(aioclient_mock)
    # The followed station's pages first, all of them; then six hundred indexes, the nearest stations first.
    assert {short(u) for u in seen[:13]} == shinjuku_pages()
    assert len(seen) == 13 + 600 and {kind_of(u) for u in seen[13:]} == {"list"}
    near = provider.line_map.reach({SHINJUKU})
    read = {short(u).removeprefix("list") for u in seen[13:]}
    far = 1 << 20
    left = {s.id for s in STATIONS} - read - {SHINJUKU}
    assert max(near.get(s, far) for s in read) <= min(near.get(s, far) for s in left)
    # What is not read yet is no error, and says nothing.
    assert [r for r in caplog.records if r.levelno >= logging.WARNING] == []
    for _ in range(12):
        await provider.departures([stop])
    seen = requested(aioclient_mock)
    assert len(seen) == len(set(seen))
    lists = [i for i, u in enumerate(seen) if kind_of(u) == "list"]
    assert len(lists) == len(STATIONS)
    # Every index before the other timetable pages of the network, and no page of a train.
    network_pages = [i for i, u in enumerate(seen[13:], 13) if kind_of(u) == "tt"]
    assert network_pages and max(lists) < min(network_pages)
    assert not [u for u in seen if kind_of(u) == "train"]
    # A station of the network that is no part of the invented site: its direction, both kinds of day.
    other = next(s.id for s in STATIONS if s.id not in {SHINJUKU, IKEBUKURO, OCHANOMIZU})
    assert {f"tt{other}/{other}010", f"tt{other}/{other}011"} <= pages_requested(aioclient_mock)
    assert not provider._network_todo(provider._store(), station_pages._wall())


async def test_the_pages_of_the_network_read_at_once_are_at_most_the_budget(
    hass, aioclient_mock, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 7)
    mock_whole_network(aioclient_mock)
    provider, stop = await followed_shinjuku(hass, tmp_path)
    await provider.departures([stop])
    assert aioclient_mock.call_count == 13 + 7
    await provider.departures([stop])
    assert aioclient_mock.call_count == 13 + 14


def test_the_loop_of_the_yamanote_line_has_an_english_destination() -> None:
    """The pages write the loop as a destination of its own (環状運転): it is not a station, and gets an English name
    like the others have."""
    loop = ((IKEBUKURO, "18:13", YAMANOTE_I), (SHINJUKU, "18:22", YAMANOTE))
    trips = assemble(Site().add(Train("1762", loop, "環状運転", days=("0",)), Train("1763", loop, "新宿", days=("0",))))
    assert (trips["0-1762"].headsign, trips["0-1762"].headsign_en) == ("環状運転", "Loop")
    assert (trips["0-1763"].headsign, trips["0-1763"].headsign_en) == ("新宿", "Shinjuku")
    rapid = assemble(Site().add(Train("1764", loop, "環状運転", "快速", days=("0",))))["0-1764"]
    assert rapid.headsign_en == "Rapid Loop"


async def test_the_departures_of_the_yamanote_line_say_loop(hass, aioclient_mock, tmp_path) -> None:
    mock_site(aioclient_mock, world())
    provider = provider_for(hass, tmp_path)
    [stop] = [s for s in await provider.search_stops("Ikebukuro") if s.id == IKEBUKURO]
    provider.follow([stop])
    departures = (await provider.departures([stop]))[stop.key]
    loop = [d for d in departures if d.line == "Yamanote Line"]
    assert loop and {d.destination for d in loop} == {"Loop"}
