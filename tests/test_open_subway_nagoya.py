"""The Nagoya Municipal Subway: the files of the city (a ZIP of spreadsheets for each line), the departures read and
joined into trains, the loop, the download. The files are written by the tests, with invented lines and trains."""

from __future__ import annotations

import csv
import io
import json
import logging
import zipfile
from collections import Counter
from datetime import date

import pytest
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.public_transport import journeys
from custom_components.public_transport.providers import ProviderError, create_provider, nagoya, train_join
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.japan import USER_AGENT
from custom_components.public_transport.providers.open_data import Built, Source
from custom_components.public_transport.providers.spreadsheet import open_workbook

from .open_subway_files import line_zip, nagoya_sheet, package
from .spreadsheets import write_xlsx

TODAY = date(2026, 12, 23)
HIGASHIYAMA = Source("https://x/20250329_higashiyamaline.zip", "higashiyama", "2025-03-29 2025-03-16")
MEIJO = Source("https://x/20250929_meijoline.zip", "meijo", "2025-09-29 2025-09-16")
TSURUMAI = Source("https://x/20240316_tsurumailine.zip", "tsurumai", "2024-03-16 2024-11-11")


@pytest.fixture(autouse=True)
def fresh(hass, tmp_path):
    hass.config.config_dir = str(tmp_path)
    for cache in (gtfs_module._STATIC, gtfs_module._LOCKS, journeys._NETWORKS, journeys._WALKS):
        cache.clear()
    yield
    for cache in (gtfs_module._STATIC, gtfs_module._LOCKS, journeys._NETWORKS, journeys._WALKS):
        cache.clear()


def hhmm(minutes: int) -> str:
    """A minute of the service day as the zip writes the time of a call."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def clock(minutes: int) -> str:
    """A minute of the service day as "H:MM", as the sheets write it."""
    return f"{minutes // 60}:{minutes % 60:02d}"


def read(data: bytes, name: str) -> list[dict[str, str]]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return list(csv.DictReader(io.StringIO(archive.read(name).decode("utf-8"))))


def trips_of(data: bytes) -> list[dict]:
    """The trips of a zip with their calls: (stop, departure "HH:MM", pickup type)."""
    calls: dict[str, list[tuple[str, str, str]]] = {}
    for row in read(data, "stop_times.txt"):
        calls.setdefault(row["trip_id"], []).append((row["stop_id"], row["departure_time"][:5], row["pickup_type"]))
    return [{**trip, "calls": calls.get(trip["trip_id"], [])} for trip in read(data, "trips.txt")]


def run(sources: list[Source], zips: dict[str, bytes]) -> tuple[list[dict], dict, Built]:
    built = nagoya.build(zips, sources, TODAY)
    return trips_of(built.data), built.info, built


def weekday_trips(trips: list[dict], first: str) -> list[dict]:
    """The weekday trips whose first call is at this time ("HH:MM")."""
    return [t for t in trips if t["service_id"] == "WEEKDAY" and t["calls"][0][1] == first]


# ── Choosing the files ────────────────────────────────────────────────────────────────────────────────────────────────
def resource(date_text: str, slug: str, *, extension: str = "zip", modified: str = "2025-01-01T00:00:00") -> tuple:
    url = f"https://data.bodik.jp/ja/dataset/x/resource/y/download/{date_text}_subway-timetable-{slug}.{extension}"
    return (f"地下鉄駅別ポケット時刻表（{slug}）", url, modified)


ALL = [
    resource("20230104", "higashiyamaline"),
    resource("20250329", "higashiyamaline_", modified="2025-03-16T23:38:42"),
    resource("20230104", "meijoline"),
    resource("20250929", "meijoline"),
    resource("20230104", "meikoline"),
    resource("20250929", "meikoline"),
    resource("20240316", "tsurumailine"),
    resource("20230916", "sakuradoriline"),
    resource("20240316", "kamiidaline"),
    resource("20250929", "meijoline", extension="xlsx"),
]


def test_the_newest_zip_of_each_line_is_chosen() -> None:
    sources = nagoya.choose(json.loads(package(ALL))["result"])
    assert [(s.name, s.url.rsplit("/", 1)[1][:8], s.version.split(" ")[0]) for s in sources] == [
        ("higashiyama", "20250329", "2025-03-29"),
        ("meijo", "20250929", "2025-09-29"),
        ("meiko", "20250929", "2025-09-29"),
        ("tsurumai", "20240316", "2024-03-16"),
        ("sakuradori", "20230916", "2023-09-16"),
        ("kamiida", "20240316", "2024-03-16"),
    ]
    # What the publisher says of the file is part of its version, so that a file put back is seen.
    assert sources[0].version == "2025-03-29 2025-03-16T23:38:42"


def test_a_line_with_no_timetable_is_an_error() -> None:
    without_kamiida = [r for r in ALL if "kamiida" not in r[1]]
    with pytest.raises(ProviderError, match="no timetable found for 上飯田線"):
        nagoya.choose(json.loads(package(without_kamiida))["result"])
    with pytest.raises(ProviderError, match="no timetable found"):
        nagoya.choose({})


# ── A sheet ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_sheet_the_hours_the_hour_that_goes_on_the_marks_and_the_remarks() -> None:
    weekday = [("5:55", ""), ("6:00", ""), ("6:06", ""), ("6:18", "犬"), ("6:28", "＊岩"), ("6:38", ""), ("25:10", "")]
    legend = "犬…犬山行  岩…岩倉行  無印…上小田井行"
    rows = nagoya_sheet("鶴舞線", "庄内通", "上小田井・犬山方面", weekday, [("7:01", "犬")], legend, per_row=3)
    # The hour of 6 o'clock goes on in a second row that has no hour (more than three pairs).
    assert sum(1 for row in rows if row[1:2] == [6.0]) == 1 and len(rows) > 28
    [sheet] = open_workbook(write_xlsx({"上り": rows}))
    data = nagoya._read_sheet(sheet, 3)
    assert data.station == "庄内通" and data.toward == ["上小田井", "犬山"] and data.loop == 0
    assert data.days["weekday"] == [
        (5 * 60 + 55, ""),
        (6 * 60, ""),
        (6 * 60 + 6, ""),
        (6 * 60 + 18, "犬"),
        (6 * 60 + 28, "岩"),
        (6 * 60 + 38, ""),
        (25 * 60 + 10, ""),
    ]
    assert data.days["holiday"] == [(7 * 60 + 1, "犬")]
    # The ellipsis is read as it is (it is three dots once the text is normalised), the destination without its 行.
    assert data.legend == {"犬": "犬山", "岩": "岩倉", "無印": "上小田井"}
    assert data.dest("犬", "x") == "犬山" and data.dest("", "x") == "上小田井"
    with pytest.raises(ProviderError, match="no destination in its legend"):
        data.dest("扶", "x")


def test_a_sheet_that_is_not_one() -> None:
    [sheet] = open_workbook(write_xlsx({"上り": [["何か"]]}))
    with pytest.raises(ProviderError, match="no station title"):
        nagoya._read_sheet(sheet, 1)
    rows = nagoya_sheet("東山線", "八田", "高畑方面", [("5:00", "")])
    [sheet] = open_workbook(write_xlsx({"上り": [rows[0], [], [None, "平日"]]}))
    with pytest.raises(ProviderError, match="no day columns"):
        nagoya._read_sheet(sheet, 2)
    # The columns are looked for: the same sheet with everything one column to the right reads the same.
    shifted = [[None, *row] for row in rows]
    [sheet] = open_workbook(write_xlsx({"上り": shifted}))
    assert nagoya._read_sheet(sheet, 2).days["weekday"] == [(300, "")]


def test_the_names_of_the_files_in_the_zip() -> None:
    sheets = {"下り": nagoya_sheet("東山線", "中村公園", "藤が丘方面", [("5:00", "")])}
    for utf8 in (False, True):
        data = line_zip("H", [(4, "中村公園", sheets)], utf8=utf8)
        [(base, _)] = nagoya._members(data, "higashiyama")
        # Shift-JIS read as Shift-JIS (the trailing byte of 表 is a backslash, which a platform may turn into a
        # slash in the name), or UTF-8 when the archive says so.
        assert base == "ポケット時刻表_平日・土休日Ｈ０４中村公.xlsx"
    with zipfile.ZipFile(io.BytesIO(line_zip("H", [(4, "中村公園", sheets)]))) as archive:
        [info] = archive.infolist()
        assert not info.flag_bits & 0x800 and b"\x95\\" in info.orig_filename.encode("cp437")


# ── A line, joined ────────────────────────────────────────────────────────────────────────────────────────────────────
STATIONS = [(1, "高畑"), (2, "八田"), (3, "岩塚"), (4, "中村公園")]
HOP = 2  # minutes between two stations
UP = [(305 + 10 * i, "") for i in range(30)]


def timetable_h(
    down: list[tuple[int, str, int]], up: list[tuple[int, str]] = UP, *, extra: dict[int, list[int]] | None = None
) -> bytes:
    """A line of four stations, H01 to H04. `down` are trains toward H04 as (minute at H01, mark, station they
    start at: 0 to 2); a train marked 岩 ends at H03. `up` are trains toward H01 as (minute at H04, mark); H01 has no
    sheet that way, H04 none the other. `extra` adds departures at a station that no train comes from."""
    # Each departure is a (time, mark, train number); the Saturdays, Sundays and holidays have every other train.
    way_down: dict[int, list[tuple[str, str, int]]] = {i: [] for i in range(3)}
    for number, (start, mark, origin) in enumerate(down):
        for index in range(origin, 2 if mark == "岩" else 3):
            way_down[index].append((clock(start + HOP * index), mark, number))
    for index, minutes in (extra or {}).items():
        way_down[index] += [(clock(m), "", 2 * n) for n, m in enumerate(minutes)]
    way_up: dict[int, list[tuple[str, str, int]]] = {i: [] for i in (1, 2, 3)}
    for number, (start, mark) in enumerate(up):
        for index in (3, 2, 1):
            way_up[index].append((clock(start + HOP * (3 - index)), mark, number))
    towards_down = {0: "八田・岩塚・中村公園方面", 1: "岩塚・中村公園方面", 2: "中村公園方面"}
    towards_up = {1: "高畑方面", 2: "八田・高畑方面", 3: "岩塚・八田・高畑方面"}
    stations = []
    for code, name in STATIONS:
        sheets = {}
        for way, table, towards, legend in (
            ("下り", way_down, towards_down, "岩…岩塚行"),
            ("上り", way_up, towards_up, ""),
        ):
            if code - 1 in table:
                items = table[code - 1]
                weekday = sorted((t, m) for t, m, _ in items)
                holiday = sorted((t, m) for t, m, n in items if n % 2 == 0)
                sheets[way] = nagoya_sheet("東山線", name, towards[code - 1], weekday, holiday, legend)
        stations.append((code, name, sheets))
    return line_zip("H", stations)


def regular(count: int = 30) -> list[tuple[int, str, int]]:
    """Trains toward H04 every ten minutes from 5:00, one in five of those that end at H03; and, every seventh time,
    one that starts at H02 (at 5:05 and so on)."""
    trains = [(300 + 10 * i, "岩" if i % 5 == 1 else "", 0) for i in range(count)]
    return trains + [(300 + 10 * i + 5 - HOP, "", 1) for i in range(0, count, 7)]


def build_h(zip_data: bytes) -> tuple[list[dict], dict, Built]:
    return run([HIGASHIYAMA], {HIGASHIYAMA.url: zip_data})


def test_departures_are_joined_into_trains() -> None:
    trips, info, _ = build_h(timetable_h(regular()))
    # The 5:00 train: the four stations (the last one is the estimated arrival), the first three boarded.
    [train] = weekday_trips(trips, "05:00")
    assert train["trip_headsign"] == "中村公園" and train["route_id"] == "higashiyama"
    assert train["calls"] == [
        ("高畑", "05:00", "0"),
        ("八田", "05:02", "0"),
        ("岩塚", "05:04", "0"),
        # H04 has no sheet toward it: what the other way takes from H04 to H03 (2 minutes), and one more.
        ("中村公園", "05:07", "1"),
    ]
    line = info["lines"]["higashiyama"]
    assert line["chained"] is True and line["share"] == 100.0 and line["date"] == "2025-03-29"
    assert line["stations"] == 4 and line["joined"] == line["expected"]
    # The stations the table has no place for are told (these are real ones, with theirs).
    assert info["stations"] == 4 and info["without_place"] == []


def test_a_train_that_ends_at_a_station_of_the_line_has_its_arrival_estimated() -> None:
    trips, _, _ = build_h(timetable_h(regular()))
    # Marked 岩 (to Iwatsuka): H01 and H02, then the arrival at H03 after the time the others take from H02 to H03.
    [train] = weekday_trips(trips, "05:10")
    assert train["trip_headsign"] == "岩塚"
    assert train["calls"] == [("高畑", "05:10", "0"), ("八田", "05:12", "0"), ("岩塚", "05:14", "1")]


def test_a_train_that_starts_in_the_middle_starts_there() -> None:
    trips, _, _ = build_h(timetable_h(regular()))
    [train] = [t for t in weekday_trips(trips, "05:05") if t["direction_id"] == "0"]
    assert [c[0] for c in train["calls"]][:2] == ["八田", "岩塚"]


def test_the_way_up_ends_with_an_estimate_from_the_way_down() -> None:
    trips, _, _ = build_h(timetable_h(regular()))
    [train] = [t for t in weekday_trips(trips, "05:05") if t["direction_id"] == "1"]
    # H04 to H02, then H01 (no sheet that way): one minute more than the way down takes from H01 to H02.
    assert train["calls"] == [
        ("中村公園", "05:05", "0"),
        ("岩塚", "05:07", "0"),
        ("八田", "05:09", "0"),
        ("高畑", "05:12", "1"),
    ]
    assert train["trip_headsign"] == "高畑"


def test_a_departure_that_two_could_follow_is_not_joined() -> None:
    """A train that starts at H03 one minute after one that goes there: the files do not tell which is which."""
    first = 300 + 12 * 10  # the train that leaves H01 at 7:00 is at H02 at 7:02 and at H03 at 7:04
    trips, info, _ = build_h(timetable_h(regular(), extra={2: [first + 2 * HOP + 1]}))
    [before] = weekday_trips(trips, hhmm(first))
    # It ends at H02: nothing was made up after its last departure.
    assert before["calls"] == [("高畑", "07:00", "0"), ("八田", "07:02", "0")]
    # Both the one that was at H02 and the one that starts at H03 are left to the station they are seen at.
    for minute in (first + 2 * HOP, first + 2 * HOP + 1):
        [lone] = [t for t in weekday_trips(trips, hhmm(minute)) if t["calls"][0][0] == "岩塚"]
        assert [c[0] for c in lone["calls"]] == ["岩塚", "中村公園"]
    line = info["lines"]["higashiyama"]
    assert line["chained"] is True and line["joined"] == line["expected"] - 2 and 95 <= line["share"] < 100


def test_a_line_that_is_joined_too_little_is_left_as_departures() -> None:
    # Every train of the way has a twin that starts at H03 one minute later: no link to H03 is sure.
    twins = {2: [300 + 10 * i + 2 * HOP + 1 for i in range(30)]}
    trips, info, _ = build_h(timetable_h([(300 + 10 * i, "", 0) for i in range(30)], extra=twins))
    line = info["lines"]["higashiyama"]
    assert line["chained"] is False and line["share"] < 95
    # Every departure alone: one call, nothing estimated, nothing joined.
    assert {len(t["calls"]) for t in trips} == {1}
    assert all(t["calls"][0][2] == "0" for t in trips)
    assert line["trips"] == line["departures"]


def test_the_kinds_of_day_are_the_weekdays_and_the_rest() -> None:
    trips, info, _ = build_h(timetable_h(regular()))
    assert {t["service_id"] for t in trips} == {"WEEKDAY", "HOLIDAY"}
    line = info["lines"]["higashiyama"]
    assert line["departures"]["holiday"] < line["departures"]["weekday"]


def test_the_new_year_runs_the_timetable_of_holidays() -> None:
    _, _, built = build_h(timetable_h(regular()))
    dates = {(r["service_id"], r["date"]): r["exception_type"] for r in read(built.data, "calendar_dates.txt")}
    for day in ("20261229", "20261230", "20261231", "20270101"):
        assert dates["WEEKDAY", day] == "2" and dates["HOLIDAY", day] == "1"
    assert ("WEEKDAY", "20261228") not in dates and ("WEEKDAY", "20270104") not in dates


def loop_zip(rows) -> bytes:
    names = ["一", "二", "三", "四"]
    stations = []
    for index, name in enumerate(names):
        way = f"{names[(index + 1) % 4]}・{names[(index + 2) % 4]}方面[右回り]"
        items, legend = rows(index)
        stations.append((index + 1, name, {"上り": nagoya_sheet("名城線", name, way, sorted(items), None, legend)}))
    return line_zip("M", stations)


def test_loop_a_train_that_comes_back_to_a_station_is_cut_there(monkeypatch) -> None:
    monkeypatch.setattr(nagoya, "MIN_SHARE", 0.5)
    starts = [300 + 30 * k for k in range(8)]
    # Two laps of eight minutes, from each start.
    zip_data = loop_zip(
        lambda index: ([(clock(s + HOP * index + 8 * lap), "") for s in starts for lap in (0, 1)], "無印…名城線右回り")
    )
    trips, info, built = run([MEIJO], {MEIJO.url: zip_data})
    [first] = weekday_trips(trips, "05:00")
    # Four stations, then the station it started at again: the train goes on as another trip, which ends where it ends.
    assert first["calls"] == [
        ("一", "05:00", "0"),
        ("二", "05:02", "0"),
        ("三", "05:04", "0"),
        ("四", "05:06", "0"),
        ("一", "05:08", "1"),
    ]
    assert first["trip_headsign"] == "名城線右回り"
    [second] = weekday_trips(trips, "05:08")
    assert [c[0] for c in second["calls"]] == ["一", "二", "三", "四"]
    english = {
        r["field_value"]: r["translation"] for r in read(built.data, "translations.txt") if r["table_name"] == "trips"
    }
    assert english["名城線右回り"] == "Meijō Line clockwise"
    assert info["lines"]["meijo"]["stations"] == 4


def test_loop_a_train_that_leaves_the_loop_ends_there(monkeypatch) -> None:
    monkeypatch.setattr(nagoya, "MIN_SHARE", 0.5)

    def rows(index: int):
        items = [(clock(300 + 30 * k + HOP * index), "") for k in range(6)]
        if index < 2:
            items.append((clock(320 + HOP * index), "港"))  # to the Meiko line: seen at the first two stations only
        if index == 1:
            items.append((clock(340), "港"))
        return items, "港…名古屋港行  無印…名城線右回り"

    trips, _, _ = run([MEIJO], {MEIJO.url: loop_zip(rows)})
    [leaving] = weekday_trips(trips, "05:20")
    # At the second station the train is only seen leaving: nobody boards it there (the other line has it).
    assert leaving["calls"] == [("一", "05:20", "0"), ("二", "05:22", "1")]
    assert leaving["trip_headsign"] == "名古屋港"
    # The one that is seen there only, with no train before it, is left out.
    assert not [t for t in trips if t["service_id"] == "WEEKDAY" and t["calls"][0][:2] == ("二", "05:40")]


def test_the_end_of_a_line_that_goes_on_to_another_company_is_a_departure() -> None:
    """Tsurumai-like: the last station has departures with no mark (toward Meitetsu) and the trains before it, marked
    with the city they go to, are joined to them: the headsign is that city, the last call is boarded."""
    names = ["上小田井", "庄内緑地公園", "庄内通"]
    stations = []
    for index, name in enumerate(names):
        items = [(clock(300 + 10 * k + HOP * index), "豊" if k % 2 and index < 2 else "") for k in range(20)]
        toward = ("庄内緑地公園・庄内通方面", "庄内通方面", "豊田市方面")[index]
        stations.append((index + 1, name, {"下り": nagoya_sheet("鶴舞線", name, toward, items, None, "豊…豊田市行")}))
    trips, info, _ = run([TSURUMAI], {TSURUMAI.url: line_zip("T", stations)})
    [marked] = weekday_trips(trips, "05:10")
    assert marked["trip_headsign"] == "豊田市"
    assert marked["calls"] == [("上小田井", "05:10", "0"), ("庄内緑地公園", "05:12", "0"), ("庄内通", "05:14", "0")]
    # The unmarked ones end at the last station of the line: that arrival is only estimated (nothing is known there).
    [plain] = weekday_trips(trips, "05:00")
    assert plain["trip_headsign"] == "庄内通" and plain["calls"][-1] == ("庄内通", "05:04", "1")
    assert info["lines"]["tsurumai"]["chained"] is True


def test_the_pairing_of_departures() -> None:
    assert train_join.pair([(0, "x"), (10, "x"), (20, "x")], [(2, "x"), (12, "x"), (22, "x")], (2, 2)) == [0, 1, 2]
    # One train starts at the next station, one minute after the one that comes: two ways to pair them.
    assert train_join.pair([(0, "x")], [(2, "x"), (3, "x")], (2, 2)) == [None]
    # The destination must be the same, and a departure with nothing at the right time has no successor.
    assert train_join.pair([(0, "x"), (10, "y")], [(2, "x"), (12, "x")], (2, 2)) == [0, None]
    assert train_join.pair([(0, "x"), (30, "x")], [(2, "x")], (2, 2)) == [0, None]
    # The order is kept: the second cannot take the first one's partner.
    assert train_join.pair([(0, "x"), (1, "x")], [(2, "x"), (3, "x")], (2, 2)) == [0, 1]
    # The gaps that are rare are not kept; too few gaps tell nothing.
    assert train_join.window(Counter({2: 60, 3: 38, 9: 1, 1: 1})) == (2, 3)
    assert train_join.window(Counter({2: 1})) is None


# ── The download ──────────────────────────────────────────────────────────────────────────────────────────────────────
def tiny_line(line: nagoya.LINES, letter: str) -> bytes:
    """A line of two stations whose trains do not go from one to the other (a sheet each, the one way each)."""
    loop = letter == "M"
    first, second = f"{line}一", f"{line}二"
    legend = "無印…名城線右回り" if loop else ""
    down = nagoya_sheet(
        line, first, f"{second}方面" + ("[左回り]" if loop else ""), [("5:00", ""), ("5:10", "")], None, legend
    )
    up = nagoya_sheet(
        line, second, f"{first}方面" + ("[右回り]" if loop else ""), [("5:05", ""), ("5:15", "")], None, legend
    )
    return line_zip(letter, [(1, first, {"下り": down}), (2, second, {"上り": up})])


def mock_nagoya(aioclient_mock, resources: list[tuple] | None = None, *, broken: str = "", newer=None) -> list[tuple]:
    resources = resources or [
        resource((newer or {}).get(line[0], "20240101"), line[4], modified="2025-01-01T00:00:00")
        for line in nagoya.LINES
    ]
    aioclient_mock.get(nagoya.PACKAGE, content=package(resources))
    for line, row in zip(nagoya.LINES, resources, strict=True):
        body = b"PK\x03\x04 broken" if line[0] == broken else tiny_line(line[1], line[3])
        aioclient_mock.get(row[1], content=body, headers={"ETag": f'"{line[0]}"'})
    return resources


def provider_for(hass, tmp_path, *, key: str | None = None):
    return create_provider(
        "open-subway",
        async_get_clientsession(hass),
        key,
        network=nagoya.NETWORK.as_dict(),
        cache_dir=tmp_path,
        executor=hass.async_add_executor_job,
        language="ja",
    )


def requested(aioclient_mock, text: str) -> list:
    return [c for c in aioclient_mock.mock_calls if text in str(c[1])]


async def test_the_six_zips_are_downloaded_and_their_dates_shown(hass, aioclient_mock, tmp_path) -> None:
    mock_nagoya(aioclient_mock)
    provider = provider_for(hass, tmp_path, key="secret-key")
    static = await provider.timetable()
    assert len(requested(aioclient_mock, "data.bodik.jp")) == 7
    assert {r.short_name for r in static.lines.values()} == {
        "東山線",
        "名城線",
        "名港線",
        "鶴舞線",
        "桜通線",
        "上飯田線",
    }
    dates = {line: info["date"] for line, info in provider.sources()["lines"].items()}
    assert dates == dict.fromkeys(("higashiyama", "meijo", "meiko", "tsurumai", "sakuradori", "kamiida"), "2024-01-01")
    for call in aioclient_mock.mock_calls:
        assert call[3]["User-Agent"] == USER_AGENT and "secret-key" not in str(call)
    assert provider.attribution.startswith("Data: 名古屋市 (CC BY 4.0)")
    # The invented stations of these files have no place in the table: told, not made up.
    assert len(provider.sources()["without_place"]) == 12


async def test_nothing_is_downloaded_again_while_the_catalogue_says_the_files_are_the_same(
    hass, aioclient_mock, tmp_path, freezer
) -> None:
    mock_nagoya(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    await provider.timetable()
    aioclient_mock.clear_requests()
    mock_nagoya(aioclient_mock)
    freezer.tick(25 * 3600)
    await provider.timetable(refresh=True)
    # The catalogue was asked, the files were not: the same addresses with the same dates.
    assert len(requested(aioclient_mock, "package_show")) == 1 and len(requested(aioclient_mock, "/download/")) == 0


async def test_a_newer_file_is_read_with_the_others(hass, aioclient_mock, tmp_path, freezer) -> None:
    mock_nagoya(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    await provider.timetable()
    aioclient_mock.clear_requests()
    mock_nagoya(aioclient_mock, newer={"tsurumai": "20261201"})
    freezer.tick(25 * 3600)
    await provider.timetable(refresh=True)
    dates = {line: info["date"] for line, info in provider.sources()["lines"].items()}
    assert dates["tsurumai"] == "2026-12-01" and dates["meijo"] == "2024-01-01"
    # The zip is made of the six: the five that did not change are asked for again, with no condition.
    assert len(requested(aioclient_mock, "/download/")) == 6


async def test_the_catalogue_that_fails_or_misses_a_line_keeps_the_timetable(
    hass, aioclient_mock, tmp_path, freezer, caplog
) -> None:
    resources = mock_nagoya(aioclient_mock)
    provider = provider_for(hass, tmp_path)
    await provider.timetable()
    made = (tmp_path / "open-subway-nagoya.zip").read_bytes()
    freezer.tick(25 * 3600)
    for answer in ({"status": 500}, {"content": package(resources[:5])}, {"content": b"<html>"}):
        aioclient_mock.clear_requests()
        aioclient_mock.get(nagoya.PACKAGE, **answer)
        with caplog.at_level(logging.WARNING):
            await provider.timetable(refresh=True)
        assert (tmp_path / "open-subway-nagoya.zip").read_bytes() == made
        assert "keeping the one on disk" in caplog.text
        caplog.clear()


async def test_a_zip_that_cannot_be_read_is_an_error(hass, aioclient_mock, tmp_path) -> None:
    mock_nagoya(aioclient_mock, broken="meiko")
    with pytest.raises(ProviderError, match="cannot be read"):
        await provider_for(hass, tmp_path).prepare()
    assert not (tmp_path / "open-subway-nagoya.zip").exists()
