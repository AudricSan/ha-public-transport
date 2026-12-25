"""The subways of Fukuoka and Nagoya from the open timetables of their cities: the files read, the zip made, the
days, the download, and the provider. The files are written by the tests (`tests/open_subway_files.py`), with
invented trains."""

from __future__ import annotations

import csv
import io
import logging
import zipfile
from datetime import date, datetime
from functools import partial
from zoneinfo import ZoneInfo

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.public_transport import journeys
from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.coordinator import load_networks
from custom_components.public_transport.diagnostics import async_get_config_entry_diagnostics
from custom_components.public_transport.providers import (
    PROVIDERS,
    GtfsProvider,
    ProviderError,
    create_provider,
    fukuoka,
    journey_networks,
    open_subway_data,
)
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.japan import USER_AGENT, japan_holidays
from custom_components.public_transport.providers.odpt import NETWORKS as ODPT_NETWORKS
from custom_components.public_transport.providers.open_subway import OpenSubwayProvider

from .journey_data import zip_bytes
from .open_subway_files import WEST, Train, kuko_file, ladder, nanakuma_file
from .spreadsheets import write_xls

TOKYO = ZoneInfo("Asia/Tokyo")
TODAY = date(2027, 12, 20)
# The Kuko and Hakozaki lines' file, and the Nanakuma line's.
KUKO, NANAKUMA = fukuoka.SOURCES
METRO = ODPT_NETWORKS[1]


@pytest.fixture(autouse=True)
def fresh(hass, tmp_path):
    """Each test reads into its own folder, with nothing kept in memory."""
    hass.config.config_dir = str(tmp_path)
    for cache in (gtfs_module._STATIC, gtfs_module._LOCKS, journeys._NETWORKS, journeys._WALKS):
        cache.clear()
    yield
    for cache in (gtfs_module._STATIC, gtfs_module._LOCKS, journeys._NETWORKS, journeys._WALKS):
        cache.clear()


def read(data: bytes, name: str) -> list[dict[str, str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return list(csv.DictReader(io.StringIO(archive.read(name).decode("utf-8"))))


def trips_of(data: bytes) -> list[dict]:
    """The trips of a zip with their calls: (stop, arrival, departure, pickup, drop-off)."""
    calls: dict[str, list[tuple[str, str, str, str, str]]] = {}
    for row in read(data, "stop_times.txt"):
        calls.setdefault(row["trip_id"], []).append(
            (row["stop_id"], row["arrival_time"], row["departure_time"], row["pickup_type"], row["drop_off_type"])
        )
    return [{**trip, "calls": calls.get(trip["trip_id"], [])} for trip in read(data, "trips.txt")]


def stops_of(trip: dict) -> list[str]:
    return [call[0] for call in trip["calls"]]


# ── The stations ──────────────────────────────────────────────────────────────────────────────────────────────────────
def test_the_stations_are_known_with_their_places() -> None:
    fukuoka_stations, nagoya_stations = open_subway_data.FUKUOKA, open_subway_data.NAGOYA
    assert (len(fukuoka_stations), len(nagoya_stations)) == (36, 87)
    for stations in (fukuoka_stations, nagoya_stations):
        assert len({s[0] for s in stations}) == len(stations)
        assert all(s[1] and s[3] and s[4] for s in stations)
        assert all(not s[0].endswith("駅") and "Station" not in s[1] for s in stations)
    assert all(130 < s[4] < 131 and 33 < s[3] < 34 for s in fukuoka_stations)
    assert all(136 < s[4] < 138 and 34.9 < s[3] < 35.4 for s in nagoya_stations)
    # Stops that the three Fukuoka lines share are one station each.
    assert {s[0] for s in fukuoka_stations} >= {"博多", "中洲川端", "天神", "天神南"}
    # Where the files name a station that the table does not know, no coordinates are made up (none for these).
    assert all(s[2] is None or s[2].isascii() is False for s in fukuoka_stations + nagoya_stations)


# ── Fukuoka: the files ────────────────────────────────────────────────────────────────────────────────────────────────
# A train of the Kuko and Hakozaki lines: from Kaizuka to Meinohama, over both branches' stations.
KAIZUKA_MEINOHAMA: Train = (
    "貝塚",
    "姪浜",
    None,
    {
        "貝塚": "5:30",
        "箱崎九大前": "5:32",
        "箱崎宮前": "5:34",
        "馬出九大病院前": "5:35",
        "千代県庁口": "5:37",
        "呉服町": "5:39",
        "中洲川端": "5:40",
        "天神": "5:42",
        "赤坂": "5:44",
        "大濠公園": "5:46",
        "唐人町": "5:48",
        "西新": "5:50",
        "藤崎": "5:52",
        "室見": "5:54",
        "姪浜": "5:56",
    },
)
# From the airport on to JR Kyushu (through service 2): it ends at Meinohama in the data.
AIRPORT_CHIKUZEN: Train = (
    "福岡空港",
    "筑前前原",
    2,
    {
        "福岡空港": "5:43",
        "東比恵": "5:46",
        "博多": "5:48",
        "祇園": "5:50",
        "中洲川端": "5:52",
        "天神": "5:54",
        "赤坂": "5:56",
        "大濠公園": "5:58",
        "唐人町": "5:59",
        "西新": "6:01",
        "藤崎": "6:03",
        "室見": "6:05",
        "姪浜": "6:07",
    },
)
# Ends at Nakasu-Kawabata on the Hakozaki branch's row.
KAIZUKA_NAKASU: Train = (
    "貝塚",
    "中洲川端",
    None,
    {"貝塚": "6:15", "箱崎九大前": "6:17", "箱崎宮前": "6:18", "呉服町": "6:24", "中洲川端:h": "6:25"},
)
# A time on both Nakasu-Kawabata rows (the arrival, then the departure).
KAIZUKA_NISHIJIN: Train = (
    "貝塚",
    "西新",
    None,
    {"貝塚": "6:30", "中洲川端:h": "6:40", "中洲川端": "6:41", "天神": "6:43", "西新": "6:50"},
)
# Past midnight: back to 0 in the file (the first train starts there too).
MIDNIGHT: Train = ("福岡空港", "姪浜", None, {"福岡空港": "23:50", "博多": "23:56", "中洲川端": "0:03", "姪浜": "0:15"})
AFTER_MIDNIGHT: Train = ("貝塚", "姪浜", None, {"貝塚": "0:20", "中洲川端": "0:30", "姪浜": "0:46"})
NIGHT_STARTS_AT_ONE: Train = ("天神", "姪浜", None, {"中洲川端": "1:00", "天神": "1:02", "姪浜": "1:10"})
TO_THE_AIRPORT: Train = (
    "姪浜",
    "福岡空港",
    None,
    {
        "姪浜": "6:00",
        "天神": "6:12",
        "中洲川端": "6:14",
        "祇園": "6:16",
        "博多": "6:18",
        "東比恵": "6:20",
        "福岡空港": "6:23",
    },
)
TO_KAIZUKA: Train = ("姪浜", "貝塚", None, {"姪浜": "6:30", "天神": "6:42", "中洲川端:h": "6:44", "貝塚": "6:55"})


def kuko() -> bytes:
    """Weekdays: both blocks; Saturdays: one train; Sundays and holidays: one; the way east on weekdays."""
    return kuko_file(
        {
            "weekday": [
                [KAIZUKA_MEINOHAMA, AIRPORT_CHIKUZEN, KAIZUKA_NAKASU, KAIZUKA_NISHIJIN],
                [MIDNIGHT, AFTER_MIDNIGHT, NIGHT_STARTS_AT_ONE],
            ],
            "saturday": [[KAIZUKA_MEINOHAMA]],
            "sunday": [[AIRPORT_CHIKUZEN]],
        },
        {"weekday": [[TO_THE_AIRPORT, TO_KAIZUKA]]},
    )


def nanakuma_train() -> Train:
    return (
        "博多",
        "橋本",
        None,
        {"博多": "5:30:30", "天神南": "5:34:26", "六本松": "5:43:23", "梅林": "5:53:10", "橋本": "6:00:00"},
    )


def nanakuma() -> bytes:
    """Hashimoto to Hakata with the names as the file writes them, to the second, and a train past midnight (24:xx)."""
    to_hakata: Train = (
        "橋本",
        "博多",
        None,
        {
            "橋本": "5:15:10",
            "梅林": "5:21:35",
            "金山": "5:26:22",
            "六本松": "5:33:00",
            "天神南": "5:39:50",
            "博多": "5:43:05",
        },
    )
    late: Train = (
        "橋本",
        "博多",
        None,
        {
            "橋本": "23:57:10",
            "梅林": "24:03:35",
            "金山": "24:08:22",
            "六本松": "24:15:00",
            "天神南": "24:21:50",
            "博多": "24:25:05",
        },
    )
    to_hashimoto = nanakuma_train()
    return nanakuma_file({"weekday": [[to_hashimoto]], "sunday": [[to_hashimoto]]}, {"weekday": [[to_hakata], [late]]})


def build_fukuoka(kuko_data: bytes | None = None, nanakuma_data: bytes | None = None) -> bytes:
    files = {KUKO.url: kuko_data if kuko_data is not None else kuko(), NANAKUMA.url: nanakuma_data or nanakuma()}
    return fukuoka.build(files, list(fukuoka.SOURCES), TODAY).data


def test_fukuoka_trains_per_kind_of_day_and_line() -> None:
    trips = trips_of(build_fukuoka())
    by: dict[tuple[str, str], int] = {}
    for trip in trips:
        by[trip["route_id"], trip["service_id"]] = by.get((trip["route_id"], trip["service_id"]), 0) + 1
    assert by == {
        ("kuko", "WEEKDAY"): 7,
        ("hakozaki", "WEEKDAY"): 2,
        ("kuko", "SATURDAY"): 1,
        ("kuko", "SUNDAY"): 1,
        ("nanakuma", "WEEKDAY"): 3,
        ("nanakuma", "SUNDAY"): 1,
    }
    # The way a train goes: west (toward Meinohama and Hashimoto) is 0.
    assert {t["direction_id"] for t in trips if t["trip_headsign"] in ("姪浜", "筑前前原", "橋本")} == {"0"}
    assert {t["direction_id"] for t in trips if t["trip_headsign"] in ("福岡空港", "貝塚", "博多")} == {"1"}


def weekday(data: bytes, headsign: str, leaves: str) -> dict:
    """The weekday trip that goes to a place and leaves its first station at this time."""
    return next(
        t
        for t in trips_of(data)
        if t["service_id"] == "WEEKDAY" and t["trip_headsign"] == headsign and t["calls"][0][2] == leaves
    )


def test_fukuoka_the_line_of_a_train_that_runs_on_two_is_one() -> None:
    data = build_fukuoka()
    # Kaizuka to Meinohama: one trip, whose line is the Kuko line, where it runs the most (8 stations to 6).
    through = weekday(data, "姪浜", "05:30:00")
    assert through["route_id"] == "kuko" and len(through["calls"]) == 15
    assert weekday(data, "中洲川端", "06:15:00")["route_id"] == "hakozaki"
    # Three stations of the Kuko line, one of the Hakozaki line.
    assert weekday(data, "西新", "06:30:00")["route_id"] == "kuko"


def test_fukuoka_nakasu_kawabata_once_in_a_trip() -> None:
    trips = trips_of(build_fukuoka())
    assert all(stops_of(trip).count("中洲川端") <= 1 for trip in trips)
    both = next(t for t in trips if t["service_id"] == "WEEKDAY" and t["trip_headsign"] == "西新")
    nakasu = next(call for call in both["calls"] if call[0] == "中洲川端")
    # A time on both rows: the arrival, then the departure, in one call.
    assert nakasu[1:3] == ("06:40:00", "06:41:00")
    assert both["calls"][-1][0] == "西新"


def test_fukuoka_the_end_of_a_run_is_an_arrival() -> None:
    data = build_fukuoka()
    chikuzen = weekday(data, "筑前前原", "05:43:00")
    # The first calls are boarded; the last one only lets passengers off (it is the arrival, the "着" row).
    for trip in (chikuzen, weekday(data, "中洲川端", "06:15:00"), weekday(data, "姪浜", "23:50:00")):
        assert [c[3] for c in trip["calls"][:-1]] == ["0"] * (len(trip["calls"]) - 1)
        assert trip["calls"][-1][3:] == ("1", "0")
    # A train for JR Kyushu ends at Meinohama in the data, the destination shown is still the JR station.
    assert chikuzen["calls"][-1][0] == "姪浜"


def test_fukuoka_after_midnight_belongs_to_the_day_before() -> None:
    trips = [t for t in trips_of(build_fukuoka()) if t["service_id"] == "WEEKDAY"]
    midnight = next(t for t in trips if t["calls"][0][2] == "23:50:00")
    assert [c[2] for c in midnight["calls"]] == ["23:50:00", "23:56:00", "24:03:00", "24:15:00"]
    # A train that starts after midnight (back to 0 in the file) starts at 24:20, and one at 1:00 at 25:00.
    assert {t["calls"][0][2] for t in trips} >= {"24:20:00", "25:00:00"}
    # The Nanakuma line writes them past 1 (24:03:35 is 1.0025).
    late = next(t for t in trips if t["route_id"] == "nanakuma" and t["calls"][0][2] == "23:57:10")
    assert [c[2] for c in late["calls"]][-1] == "24:25:05"


def test_fukuoka_names_as_the_files_write_them() -> None:
    data = build_fukuoka()
    names = {row["stop_name"] for row in read(data, "stops.txt")}
    assert {"橋本", "博多", "金山", "梅林"} <= names
    assert not any("(" in name or "ハカタ" in name for name in names)
    # Every station of the files has its place.
    assert all(row["stop_lat"] and row["stop_lon"] for row in read(data, "stops.txt"))
    english = {r["translation"] for r in read(data, "translations.txt") if r["language"] == "en"}
    assert {"Hakata", "Nakasu-Kawabata", "Chikuzen-Maebaru", "Kūkō Line", "Nanakuma Line"} <= english
    # Seconds are kept (the Nanakuma line's times have them).
    assert any(call[1] == "05:21:35" for t in trips_of(data) for call in t["calls"])


def test_fukuoka_kinds_of_day_in_the_calendar() -> None:
    data = build_fukuoka()
    calendar = {row["service_id"]: row for row in read(data, "calendar.txt")}
    assert calendar["SATURDAY"]["saturday"] == "1" and calendar["SATURDAY"]["sunday"] == "0"
    assert calendar["SUNDAY"]["sunday"] == "1" and calendar["SUNDAY"]["monday"] == "0"
    assert calendar["WEEKDAY"]["saturday"] == "0"
    dates = {(r["service_id"], r["date"]): r["exception_type"] for r in read(data, "calendar_dates.txt")}
    # A holiday on a Monday: no weekday service, the one of Sundays; one on a Saturday: no Saturday, the Sunday's.
    assert dates["WEEKDAY", "20280110"] == "2" and dates["SUNDAY", "20280110"] == "1"
    assert dates["SATURDAY", "20280101"] == "2" and dates["SUNDAY", "20280101"] == "1"
    assert ("SUNDAY", "20280102") not in dates


def test_fukuoka_the_new_year_runs_the_timetable_of_holidays() -> None:
    dates = {(r["service_id"], r["date"]): r["exception_type"] for r in read(build_fukuoka(), "calendar_dates.txt")}
    for day in ("20271230", "20271231", "20280103"):
        assert dates["WEEKDAY", day] == "2" and dates["SUNDAY", day] == "1"
    assert ("WEEKDAY", "20271229") not in dates and ("WEEKDAY", "20280104") not in dates


def test_a_company_with_no_saturday_or_sunday_trip_has_neither_service() -> None:
    data = build_fukuoka(
        kuko_file({"weekday": [[KAIZUKA_MEINOHAMA]]}), nanakuma_file({"weekday": [[nanakuma_train()]]})
    )
    assert {row["service_id"] for row in read(data, "calendar.txt")} == {"WEEKDAY", "HOLIDAY"}


def test_fukuoka_files_that_cannot_be_read() -> None:
    with pytest.raises(ProviderError, match="Kuko and Hakozaki lines cannot be read"):
        build_fukuoka(b"not a spreadsheet")
    # A station the table does not know, a text where a time is expected, a sheet that is no timetable.
    sheet = kuko_file({"weekday": [[KAIZUKA_MEINOHAMA]]})
    broken = sheet.replace("箱崎宮前".encode("utf-16-le"), "箱崎宮後".encode("utf-16-le"))
    assert broken != sheet
    with pytest.raises(ProviderError, match="not known"):
        build_fukuoka(broken)
    with pytest.raises(ProviderError, match="no train"):
        build_fukuoka(kuko_file({"weekday": [[]]}), nanakuma_file({"weekday": [[]]}))
    rows = ladder(WEST, [[KAIZUKA_MEINOHAMA]], "(平日　姪浜方面)")
    rows[5][2] = "欠"
    with pytest.raises(ProviderError, match="where a time is expected"):
        build_fukuoka(write_xls({"(平日　姪浜方面)": rows}))
    with pytest.raises(ProviderError, match="is not a timetable"):
        build_fukuoka(write_xls({"Sheet1": rows}))
    with pytest.raises(ProviderError, match="no train"):
        build_fukuoka(write_xls({"(平日　姪浜方面)": [["何もない"]]}))


def test_fukuoka_the_station_names_a_file_writes() -> None:
    assert fukuoka.station_name("橋本(福岡県)") == "橋本"
    assert fukuoka.station_name("博多ハカタ") == "博多"
    assert fukuoka.station_name("ＢＯＸ", known=False) == "BOX"
    assert fukuoka.station_name("筑前前原", known=False) == "筑前前原"
    with pytest.raises(ProviderError):
        fukuoka.station_name("どこか")


def test_the_holidays_the_tests_rely_on() -> None:
    holidays = japan_holidays(2028)
    assert date(2028, 1, 1) in holidays and date(2028, 1, 10) in holidays
    assert date(2028, 1, 1).weekday() == 5 and date(2028, 1, 10).weekday() == 0


# ── The provider ──────────────────────────────────────────────────────────────────────────────────────────────────────
def provider_for(hass, tmp_path, network, *, key: str | None = None, language: str = "en") -> OpenSubwayProvider:
    return create_provider(
        "open-subway",
        async_get_clientsession(hass),
        key,
        network=network.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language=language,
    )


def mock_fukuoka(aioclient_mock, *, kuko_data: bytes | None = None, nanakuma_data: bytes | None = None, **headers):
    aioclient_mock.get(
        KUKO.url, content=kuko_data if kuko_data is not None else kuko(), headers=headers or {"ETag": '"k1"'}
    )
    aioclient_mock.get(NANAKUMA.url, content=nanakuma_data or nanakuma(), headers=headers or {"ETag": '"n1"'})


def requests_to(aioclient_mock, url: str) -> list:
    return [call for call in aioclient_mock.mock_calls if str(call[1]) == url]


def in_turn(aioclient_mock, url: str, *answers: dict) -> None:
    """The address answers each time with the next of these (status, response, headers)."""
    queue = list(answers)

    async def answer(method, address, data):
        return AiohttpClientMockResponse(method, address, **queue.pop(0))

    aioclient_mock.get(url, side_effect=answer)


async def test_the_provider_is_one_of_journeys_with_no_key(hass) -> None:
    assert PROVIDERS["open-subway"] is OpenSubwayProvider and issubclass(OpenSubwayProvider, GtfsProvider)
    assert OpenSubwayProvider.journeys and OpenSubwayProvider.needs_network
    assert [(c.id, n.id) for c, n in journey_networks() if c.id == "open-subway"] == [
        ("open-subway", "fukuoka"),
        ("open-subway", "nagoya"),
    ]
    assert not any(OpenSubwayProvider.network_needs_key(n) for n in OpenSubwayProvider.networks)
    assert not any(n.realtime_urls or n.alerts_urls for n in OpenSubwayProvider.networks)
    # The credit of each city is with the data.
    credits = {n.id: provider_for(hass, None, n).attribution for n in OpenSubwayProvider.networks}
    assert credits["fukuoka"].startswith("Data: 福岡市交通局 (CC BY)") and fukuoka.PAGE in credits["fukuoka"]
    assert credits["nagoya"].startswith("Data: 名古屋市 (CC BY 4.0)")


async def test_the_provider_finds_the_stations_in_both_languages(hass, aioclient_mock, tmp_path) -> None:
    mock_fukuoka(aioclient_mock)
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK)
    await provider.prepare()
    assert [s.name for s in await provider.search_stops("Tenjin")] == ["Tenjin", "Tenjin-minami"]
    assert [s.id for s in await provider.search_stops("天神南")] == ["天神南"]
    # The kana of the table find a station too (Wikidata has them for some only).
    assert [s.id for s in await provider.search_stops("ふくおかくうこう")] == ["福岡空港"]
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK, language="ja")
    assert [s.name for s in await provider.search_stops("tenjin")] == ["天神", "天神南"]
    # A metro: lines are shown as such, with the names of the files.
    lines = await provider.lines()
    assert {line.short_name for line in lines.values()} == {"空港線", "箱崎線", "七隈線"}
    assert {line.mode for line in lines.values()} == {"metro"}


async def test_the_days_of_the_week_a_holiday_and_a_holiday_on_a_saturday(hass, aioclient_mock, tmp_path) -> None:
    mock_fukuoka(aioclient_mock)
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK)
    # Made at this date, the calendar runs a year and more after it.
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("custom_components.public_transport.providers.open_data.datetime", _Today)
        static = await provider.timetable()
    runs = {
        name: [s for s in ("WEEKDAY", "SATURDAY", "SUNDAY", "HOLIDAY") if static.runs(s, day)]
        for name, day in {
            "tuesday": date(2027, 12, 21),
            "saturday": date(2027, 12, 25),
            "sunday": date(2027, 12, 26),
            "monday holiday": date(2028, 1, 10),
            "saturday holiday": date(2028, 1, 1),
        }.items()
    }
    assert runs == {
        "tuesday": ["WEEKDAY"],
        "saturday": ["SATURDAY", "HOLIDAY"],
        "sunday": ["SUNDAY", "HOLIDAY"],
        "monday holiday": ["SUNDAY", "HOLIDAY"],
        "saturday holiday": ["SUNDAY", "HOLIDAY"],
    }


class _Today(datetime):
    @classmethod
    def now(cls, tz=None):
        return cls(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=tz)


async def test_the_departures_of_the_day(hass, aioclient_mock, tmp_path, freezer) -> None:
    mock_fukuoka(aioclient_mock)
    freezer.move_to(datetime(2027, 12, 21, 5, 35, tzinfo=TOKYO))
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK, language="ja")
    tenjin = next(s for s in await provider.search_stops("天神") if s.id == "天神")
    found = (await provider.departures([tenjin]))[tenjin.key]
    # Tuesday at 5:35: the trains of weekdays, headed as the files say, the Saturday and Sunday ones left out.
    assert [(d.departure.astimezone(TOKYO).strftime("%H:%M"), d.destination) for d in found[:3]] == [
        ("05:42", "姪浜"),
        ("05:54", "筑前前原"),
        ("06:12", "福岡空港"),
    ]


# ── The download ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_the_files_are_asked_for_with_the_integrations_name_and_no_key(hass, aioclient_mock, tmp_path) -> None:
    mock_fukuoka(aioclient_mock)
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK, key="secret-key")
    await provider.prepare()
    for call in aioclient_mock.mock_calls:
        headers = call[3] or {}
        assert headers["User-Agent"] == USER_AGENT
        assert "secret-key" not in str(call) and "Authorization" not in headers and "acl:consumerKey" not in str(call)
    assert provider._auth("https://api.odpt.org/x", download=False) == ({}, {})
    assert (tmp_path / "open-subway-fukuoka.zip").exists()


async def test_an_unchanged_file_is_not_downloaded_again(hass, aioclient_mock, tmp_path, freezer) -> None:
    mock_fukuoka(aioclient_mock)
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK)
    await provider.prepare()
    zip_path = tmp_path / "open-subway-fukuoka.zip"
    made = zip_path.read_bytes()
    aioclient_mock.clear_requests()
    aioclient_mock.get(KUKO.url, status=304)
    aioclient_mock.get(NANAKUMA.url, status=304)
    freezer.tick(25 * 3600)
    await provider.timetable(refresh=True)
    # Both asked for with what they said of themselves, none read again.
    sent = {str(c[1]): c[3] for c in aioclient_mock.mock_calls}
    assert sent[KUKO.url]["If-None-Match"] == '"k1"' and sent[NANAKUMA.url]["If-None-Match"] == '"n1"'
    assert zip_path.read_bytes() == made


async def test_the_timetable_is_made_again_every_month_whether_the_files_changed_or_not(
    hass, aioclient_mock, tmp_path, freezer
) -> None:
    """The zip has a calendar of 13 months: a file that never changes (as some of Nagoya's) must not let it run out."""
    freezer.move_to(datetime(2027, 12, 20, 12, 0, tzinfo=TOKYO))
    mock_fukuoka(aioclient_mock)
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK)
    await provider.prepare()
    zip_path = tmp_path / "open-subway-fukuoka.zip"
    first = {r["service_id"]: r["end_date"] for r in read(zip_path.read_bytes(), "calendar.txt")}
    assert first["WEEKDAY"] == "20290123"
    aioclient_mock.clear_requests()
    mock_fukuoka(aioclient_mock)
    freezer.tick(31 * 24 * 3600)
    await provider.timetable(refresh=True)
    # Both files were asked for with no condition (not "unchanged"), and the calendar runs a month longer.
    assert [bool(c[3].get("If-None-Match")) for c in aioclient_mock.mock_calls] == [False, False]
    assert {r["end_date"] for r in read(zip_path.read_bytes(), "calendar.txt")} == {"20290223"}


async def test_a_file_that_changed_is_read_with_the_one_that_did_not(hass, aioclient_mock, tmp_path, freezer) -> None:
    mock_fukuoka(aioclient_mock)
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK)
    await provider.prepare()
    aioclient_mock.clear_requests()
    new = kuko_file({"weekday": [[KAIZUKA_MEINOHAMA]]})
    aioclient_mock.get(KUKO.url, content=new, headers={"ETag": '"k2"'})
    in_turn(aioclient_mock, NANAKUMA.url, {"status": 304}, {"response": nanakuma()})
    freezer.tick(25 * 3600)
    static = await provider.timetable(refresh=True)
    # The Nanakuma file said "not modified": it is asked for again, with no condition, since the zip is made of both.
    assert [bool(c[3].get("If-None-Match")) for c in aioclient_mock.mock_calls if str(c[1]) == NANAKUMA.url] == [
        True,
        False,
    ]
    assert {"kuko", "nanakuma"} <= set(static.lines)
    assert not any(
        static.runs("SATURDAY", date(2027, 12, 25)) and trip[1] == "SATURDAY" for trip in static.trips.values()
    )


async def test_a_failed_download_keeps_the_timetable_made_before(
    hass, aioclient_mock, tmp_path, freezer, caplog
) -> None:
    mock_fukuoka(aioclient_mock)
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK)
    await provider.prepare()
    zip_path = tmp_path / "open-subway-fukuoka.zip"
    made = zip_path.read_bytes()
    freezer.tick(25 * 3600)
    # The server fails, then answers with something that is no spreadsheet.
    for answer in ({"status": 500}, {"content": b"<html>Maintenance</html>", "headers": {"ETag": '"bad"'}}):
        aioclient_mock.clear_requests()
        aioclient_mock.get(KUKO.url, **answer)
        aioclient_mock.get(NANAKUMA.url, content=nanakuma(), headers={"ETag": '"n2"'})
        with caplog.at_level(logging.WARNING):
            static = await provider.timetable(refresh=True)
        assert zip_path.read_bytes() == made and static.stops
        assert "keeping the one on disk" in caplog.text
        caplog.clear()
    # Told as it is when nothing was made yet.
    other = provider_for(hass, tmp_path / "other", fukuoka.NETWORK)
    with pytest.raises(ProviderError, match="cannot be read"):
        await other.prepare()
    assert not (tmp_path / "other" / "open-subway-fukuoka.zip").exists()


# ── The journeys ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def plan(hass, providers, origin: journeys.Place, destination: journeys.Place) -> list[journeys.Journey]:
    networks, _ = await load_networks(hass, providers)
    return await hass.async_add_executor_job(
        partial(journeys.plan, networks, {}, origin.stops, destination.stops, dt_util.now(), count=3)
    )


EAST_TRAIN: Train = (
    "西新",
    "福岡空港",
    None,
    {
        "西新": "6:00",
        "天神": "6:08",
        "中洲川端": "6:11",
        "祇園": "6:13",
        "博多": "6:15",
        "東比恵": "6:17",
        "福岡空港": "6:20",
    },
)
HASHIMOTO_TRAIN: Train = (
    "博多",
    "橋本",
    None,
    {
        "博多": "6:25:00",
        "櫛田神社前": "6:27:00",
        "天神南": "6:30:00",
        "渡辺通": "6:33:00",
        "薬院": "6:35:00",
        "薬院大通": "6:36:00",
        "桜坂": "6:38:00",
        "六本松": "6:40:00",
        "別府": "6:42:00",
        "橋本": "6:57:00",
    },
)


def fukuoka_for_journeys() -> tuple[bytes, bytes]:
    return kuko_file({}, {"weekday": [[EAST_TRAIN]]}), nanakuma_file({"weekday": [[HASHIMOTO_TRAIN]]})


def station(name: str) -> journeys.Place:
    return journeys.Place(name, (("open-subway:fukuoka", name),))


async def test_a_journey_with_a_change_from_one_line_to_another(hass, aioclient_mock, tmp_path, freezer) -> None:
    """From Nishijin (Kuko line) to Ropponmatsu (Nanakuma line): the change is at Hakata, one station for both."""
    freezer.move_to(datetime(2027, 12, 21, 5, 30, tzinfo=TOKYO))
    kuko_data, nanakuma_data = fukuoka_for_journeys()
    mock_fukuoka(aioclient_mock, kuko_data=kuko_data, nanakuma_data=nanakuma_data)
    provider = provider_for(hass, tmp_path, fukuoka.NETWORK, language="ja")
    found = await plan(hass, [provider], station("西新"), station("六本松"))
    assert [(t.line.short_name, t.origin, t.destination) for t in found[0].trains] == [
        ("空港線", "西新", "博多"),
        ("七隈線", "博多", "六本松"),
    ]
    assert found[0].changes == 1
    assert found[0].arrival.astimezone(TOKYO).strftime("%H:%M") == "06:40"


async def test_a_journey_with_the_network_of_another_company(hass, aioclient_mock, tmp_path, freezer) -> None:
    """The subway to Tenjin, then a train of another company (ODPT, with a key) that has a stop of that name."""
    freezer.move_to(datetime(2027, 12, 21, 5, 30, tzinfo=TOKYO))
    kuko_data, nanakuma_data = fukuoka_for_journeys()
    mock_fukuoka(aioclient_mock, kuko_data=kuko_data, nanakuma_data=nanakuma_data)
    stops = {"X": ("天神", 33.59136, 130.39889), "Y": ("Delta", 33.7, 130.5)}
    aioclient_mock.get(
        METRO.gtfs_url,
        content=zip_bytes(stops, {"k1": ("Ginza", "DAILY", "Delta", [("X", "06:20"), ("Y", "06:40")])}),
    )
    subway = provider_for(hass, tmp_path, fukuoka.NETWORK, key="test-key", language="ja")
    metro = create_provider(
        "odpt",
        async_get_clientsession(hass),
        "test-key",
        network=METRO.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="ja",
    )
    destination = journeys.Place("Delta", (("odpt:tokyo-metro", "Y"),))
    found = await plan(hass, [subway, metro], station("西新"), destination)
    assert [(t.network, t.origin, t.destination) for t in found[0].trains] == [
        ("open-subway:fukuoka", "西新", "天神"),
        ("odpt:tokyo-metro", "天神", "Delta"),
    ]
    # The key goes to the ODPT server only, never to the cities'.
    for call in aioclient_mock.mock_calls:
        if call[1].host != "api.odpt.org":
            assert "test-key" not in str(call)


# ── The forms and the entries ─────────────────────────────────────────────────────────────────────────────────────────
async def _finish(hass, result):
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    return result


async def _step(hass, result, user_input=None):
    return await _finish(hass, await hass.config_entries.flow.async_configure(result["flow_id"], user_input))


async def test_the_departures_flow_of_a_city_subway(hass, aioclient_mock, freezer) -> None:
    freezer.move_to(datetime(2027, 12, 21, 5, 30, tzinfo=TOKYO))
    mock_fukuoka(aioclient_mock)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    options = result["data_schema"].schema["provider"].config["options"]
    assert {"value": "open-subway", "label": "Subway open data — Japan"} in options
    result = await _step(hass, result, {"provider": "open-subway"})
    assert (result["type"], result["step_id"], result["menu_options"]) == (
        FlowResultType.MENU,
        "scope",
        ["station", "journey", "network_entry"],
    )
    result = await _step(hass, result, {"next_step_id": "station"})
    assert result["step_id"] == "operator"
    # Both cities, no key for either, and nothing asked for yet.
    assert [(o["value"], o["label"]) for o in result["data_schema"].schema["network"].config["options"]] == [
        ("fukuoka", "Fukuoka City Subway — Fukuoka"),
        ("nagoya", "Nagoya Municipal Subway — Nagoya, Aichi"),
    ]
    assert aioclient_mock.call_count == 0
    result = await _step(hass, result, {"network": "fukuoka"})
    assert (result["step_id"], result["description_placeholders"]) == ("search", {"network": "Fukuoka City Subway"})
    result = await _step(hass, result, {"query": "tenjin"})
    options = {o["value"]: o["label"] for o in result["data_schema"].schema["stop"].config["options"]}
    assert set(options) == {"metro:天神", "metro:天神南"}
    result = await _step(hass, result, {"stop": "metro:天神"})
    result = await _step(hass, result, {"lines": ["kuko"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "open-subway:fukuoka_metro:天神"
    assert result["data"]["provider"] == "open-subway" and "api_key" not in result["data"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result["result"].state is ConfigEntryState.LOADED
    state = hass.states.get("sensor.fukuoka_city_subway_tenjin_next_departure")
    assert state.attributes["attribution"] == fukuoka.CREDIT
    assert [d["destination"] for d in state.attributes["departures"]][:2] == ["Meinohama", "Chikuzen-Maebaru"]
    # The timetable was downloaded once, for the flow and for the coordinator.
    assert len(requests_to(aioclient_mock, KUKO.url)) == len(requests_to(aioclient_mock, NANAKUMA.url)) == 1


async def test_the_journey_flow_and_the_diagnostics_of_a_city_subway(hass, aioclient_mock, freezer) -> None:
    freezer.move_to(datetime(2027, 12, 21, 5, 30, tzinfo=TOKYO))
    kuko_data, nanakuma_data = fukuoka_for_journeys()
    mock_fukuoka(aioclient_mock, kuko_data=kuko_data, nanakuma_data=nanakuma_data)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": "open-subway"})
    result = await _step(hass, result, {"next_step_id": "journey"})
    options = result["data_schema"].schema["companies"].config["options"]
    labels = [o["label"] for o in options]
    first = labels.index("Fukuoka City Subway — Fukuoka")
    assert labels[first : first + 2] == ["Fukuoka City Subway — Fukuoka", "Nagoya Municipal Subway — Nagoya, Aichi"]
    result = await _step(hass, result, {"companies": ["open-subway:fukuoka"]})
    assert result["step_id"] == "origin_search"
    for query in ("Nishijin", "Ropponmatsu"):
        result = await _step(hass, result, {"query": query})
        options = result["data_schema"].schema["station"].config["options"]
        result = await _step(hass, result, {"station": options[0]["value"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["companies"][0]["provider"] == "open-subway" and "api_key" not in entry.data
    # What the files said of themselves is in the diagnostics, with no key anywhere.
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    info = diagnostics["journey"]["sources"]["open-subway:fukuoka"]
    assert info["stations"] == 16 and info["trains"]["nanakuma"] == {"weekday": 1}
    assert set(info["files"]) == {"Kuko and Hakozaki lines", "Nanakuma Line"}
    stop = await async_get_config_entry_diagnostics(hass, await _station_entry(hass))
    assert stop["network"]["sources"]["trains"]["kuko"] == {"weekday": 1}


async def _station_entry(hass) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Fukuoka City Subway 天神",
        unique_id="open-subway:fukuoka_metro:天神",
        data={
            "provider": "open-subway",
            "network": fukuoka.NETWORK.as_dict(),
            "mode": "metro",
            "stop_id": "天神",
            "stop_name": "Tenjin",
            "line_ids": ["kuko"],
            "line_names": {"kuko": "空港線"},
        },
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    return entry
