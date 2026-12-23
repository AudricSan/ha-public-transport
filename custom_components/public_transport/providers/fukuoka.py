"""Fukuoka City Subway (福岡市営地下鉄) from the open timetables of the City of Fukuoka Transportation Bureau.

The bureau publishes the timetables of its three lines as two spreadsheets (CC BY, page
https://subway.city.fukuoka.lg.jp/subway/about/material.php): `kukohakozaki_timetable.xls` (Kuko and Hakozaki lines)
and `nanakuma_timetable.xlsx`. Each has a sheet for each kind of day (平日 weekdays, 土曜 Saturdays, 休日 Sundays and
national holidays: read from the sheet's name, not from its last cell, which says 土休) and each direction. A sheet
is two blocks one under the other (the day's first half, then its second), each with a column for each train:

- rows 始発 (where the train starts), 行先 (where it goes), 乗り入れ (through service with JR Kyushu: 1 for a train
  that comes from the JR line, 2 for one that goes on to it: the two rows above say as much, so this one is unused);
- then a row for each station, in the order the trains run (column A the station, B 発 or 着), with the time as a
  fraction of the day: to the second on the Nanakuma line, to the minute on the others. A time past midnight goes
  back to 0 (Kuko and Hakozaki) or past 1 (Nanakuma): it belongs to the service day before.

At 中洲川端 the Kuko and Hakozaki lines meet: the sheet has a row for each of the three ways in (the Hakozaki branch,
the airport branch, the trunk) and a train has a time on one of them only (the other two stay blank), so a train has the
station once. A train from Kaizuka to Meinohama runs over both lines and stays one trip (on the Kuko line, where it
runs the most). The last call of a train is its arrival: nobody boards there (a train to Chikuzen-Maebaru, on JR
Kyushu, ends at Meinohama in these data: the destination shown stays Chikuzen-Maebaru, but boarding at Meinohama is
only possible for the trains that start there).
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date
from typing import Any

from . import open_subway_data
from .base import ProviderError
from .gtfs import GtfsNetwork
from .gtfs_build import ROUTE_METRO, Call, PageLine, PageStation, PageTrip, build_zip
from .open_data import Built, Source
from .spreadsheet import Sheet, SpreadsheetError, open_workbook

PAGE = "https://subway.city.fukuoka.lg.jp/subway/about/material.php"
DATA = "https://subway.city.fukuoka.lg.jp/subway/about/data/"
NETWORK = GtfsNetwork(id="fukuoka", name="Fukuoka City Subway", area="Fukuoka", gtfs_url=PAGE, realtime_urls=())
CREDIT = f"Data: 福岡市交通局 (CC BY), {PAGE}"

# From December 30 to January 3 the timetable of holidays (休日ダイヤ) runs, as the bureau announces it for 2026-27
# (https://subway.city.fukuoka.lg.jp/topics/detail.php?id=2392).
EXTRA_HOLIDAYS = ((12, 30), (12, 31), (1, 1), (1, 2), (1, 3))

KUKO_HAKOZAKI = Source(f"{DATA}kukohakozaki_timetable.xls", "Kuko and Hakozaki lines")
NANAKUMA = Source(f"{DATA}nanakuma_timetable.xlsx", "Nanakuma Line")
SOURCES = (KUKO_HAKOZAKI, NANAKUMA)

# The lines, with their stations from one end to the other (a station is written as the files write it).
LINES = (
    (
        "kuko",
        "空港線",
        "Kūkō Line",
        (
            "姪浜",
            "室見",
            "藤崎",
            "西新",
            "唐人町",
            "大濠公園",
            "赤坂",
            "天神",
            "中洲川端",
            "祇園",
            "博多",
            "東比恵",
            "福岡空港",
        ),
    ),
    (
        "hakozaki",
        "箱崎線",
        "Hakozaki Line",
        ("中洲川端", "呉服町", "千代県庁口", "馬出九大病院前", "箱崎宮前", "箱崎九大前", "貝塚"),
    ),
    (
        "nanakuma",
        "七隈線",
        "Nanakuma Line",
        (
            "橋本",
            "次郎丸",
            "賀茂",
            "野芥",
            "梅林",
            "福大前",
            "七隈",
            "金山",
            "茶山",
            "別府",
            "六本松",
            "桜坂",
            "薬院大通",
            "薬院",
            "渡辺通",
            "天神南",
            "櫛田神社前",
            "博多",
        ),
    ),
)
DAYS = {"平日": "weekday", "土曜": "saturday", "休日": "sunday"}
# The first stations of a direction whose way goes toward the west end of the city: direction 0.
WEST = ("姪浜", "橋本")
# A time before this hour is after midnight (the first trains run at about 5 o'clock).
NIGHT_HOUR = 4
DAY = 86400

_SHEET = re.compile(r"\((平日|土曜|休日)\s+(.+?)\)")
_STATIONS = {row[0]: row for row in open_subway_data.FUKUOKA}
_ENGLISH = {name: row[1] for name, row in _STATIONS.items()} | dict(open_subway_data.OUTSIDE)
# The stations of each line that no other line has.
_ONLY = {
    line: {s for s in names if not any(s in other for o, _, _, other in LINES if o != line)}
    for line, _, _, names in LINES
}
_KANA = re.compile(r"[ぁ-ゟァ-ヿ]+")


def _label(value: object) -> str:
    """A cell's text with the full-width forms made plain and the spaces gone."""
    return "".join(unicodedata.normalize("NFKC", value).split()) if isinstance(value, str) else ""


def station_name(value: str, *, known: bool = True) -> str:
    """The name of a station as the table writes it: the files add `(福岡県)` to a few names, and a reading in kana to
    others (博多ハカタ). A station the table does not have is an error (the files changed), unless `known` is False
    (a destination: it may be a JR Kyushu station)."""
    name = re.sub(r"\(.*?\)", "", _label(value))
    if name in _STATIONS or not known:
        return name
    for candidate in sorted(_STATIONS, key=len, reverse=True):
        if name.startswith(candidate) and _KANA.fullmatch(name[len(candidate) :]):
            return candidate
    raise ProviderError(f"Fukuoka City Subway: the station {value!r} of the timetable is not known")


def _seconds(value: float) -> int:
    return round(value * DAY)


def _unwrap(times: list[tuple[str, int]]) -> list[tuple[str, int]]:
    """The times of a train, with those after midnight (back to 0, or past 24 h) put on the service day: a time before
    4 o'clock is after midnight, and a time that goes back is the next day's."""
    out, shift = [], DAY if times and times[0][1] < NIGHT_HOUR * 3600 else 0
    for station, seconds in times:
        if out and seconds + shift < out[-1][1]:
            shift += DAY
        out.append((station, seconds + shift))
    return out


def _line_of(stations: list[str]) -> str:
    """The line of a train: where most of the stations it calls at are (the stations two lines share count for none);
    the line of the station it starts at when it runs as much on both."""
    counts = {line: sum(1 for s in stations if s in only) for line, only in _ONLY.items()}
    leaders = [line for line, count in counts.items() if count == max(counts.values())]
    return leaders[0] if len(leaders) == 1 else next(line for line, _, _, names in LINES if stations[0] in names)


def _sheet_trips(sheet: Sheet, line_of_file: str | None) -> list[PageTrip]:
    named = _SHEET.fullmatch(_label_keep(sheet.name))
    if named is None:
        raise ProviderError(f"Fukuoka City Subway: the sheet {sheet.name!r} is not a timetable")
    service = DAYS[named[1]]
    rows = sheet.rows
    starts = [i for i, row in enumerate(rows) if row and _label(row[0]) == "始発"]
    if not starts:
        raise ProviderError(f"Fukuoka City Subway: the sheet {sheet.name!r} has no train")
    direction = 0 if any(w in named[2] for w in WEST) else 1
    trips: list[PageTrip] = []
    for block, start in enumerate(starts):
        end = starts[block + 1] if block + 1 < len(starts) else len(rows)
        destination_row = rows[start + 1] if start + 1 < len(rows) else []
        station_rows = [
            (i, station_name(rows[i][0]))
            for i in range(start + 2, end)
            if len(rows[i]) > 1 and _label(rows[i][1]) in ("発", "着") and _label(rows[i][0]) not in ("", "乗り入れ")
        ]
        width = max(len(rows[i]) for i in range(start, end))
        for column in range(2, width):
            times = []
            for i, name in station_rows:
                cell = rows[i][column] if column < len(rows[i]) else None
                if isinstance(cell, str):
                    raise ProviderError(f"Fukuoka City Subway: text {cell!r} where a time is expected")
                if cell is not None:
                    times.append((name, _seconds(cell)))
            if not times:
                continue
            headsign = station_name(destination_row[column], known=False) if column < len(destination_row) else ""
            if not headsign or not isinstance(destination_row[column], str):
                raise ProviderError(f"Fukuoka City Subway: a train of {sheet.name!r} has no destination")
            trips.append(_trip(times, service, direction, headsign, line_of_file))
    return [trip for trip in trips if len(trip.calls) > 1]


def _label_keep(value: str) -> str:
    """A sheet's name with the full-width forms made plain; the one space between the day and the direction stays."""
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _calls(times: list[tuple[str, int]]) -> list[Call]:
    """The calls of a train on the service day, one for each station: where a station is written twice in a row (an
    arrival row, then a departure row) the call has both times."""
    calls: list[Call] = []
    for station, seconds in _unwrap(times):
        if calls and calls[-1].station == station:
            calls[-1] = Call(station, calls[-1].arrival, seconds)
        else:
            calls.append(Call(station, seconds, seconds))
    # The last call is the arrival: nobody boards a train that ends its run there.
    calls[-1] = Call(calls[-1].station, calls[-1].arrival, calls[-1].departure, board=False)
    return calls


def _trip(
    times: list[tuple[str, int]], service: str, direction: int, headsign: str, line_of_file: str | None
) -> PageTrip:
    calls = _calls(times)
    stations = [call.station for call in calls]
    line = line_of_file or _line_of(stations)
    return PageTrip(
        id=f"{service}-{direction}-{stations[0]}-{calls[0].departure}",
        line=line,
        service=service,
        headsign=headsign,
        headsign_en=_ENGLISH.get(headsign, ""),
        number="",
        direction=direction,
        calls=calls,
    )


def build(files: dict[str, bytes], sources: list[Source], today: date) -> Built:
    """The GTFS zip of both files, and what is told of them."""
    trips: list[PageTrip] = []
    for source in sources:
        try:
            sheets = open_workbook(files[source.url])
        except SpreadsheetError as err:
            raise ProviderError(f"Fukuoka City Subway: {source.name} cannot be read: {err}") from err
        line_of_file = "nanakuma" if source.url == NANAKUMA.url else None
        for sheet in sheets:
            trips.extend(_sheet_trips(sheet, line_of_file))
    if not trips:
        raise ProviderError("Fukuoka City Subway: no train in the timetable")
    trips.sort(key=lambda t: (t.line, t.service, t.calls[0].departure, t.id))
    names = sorted({call.station for trip in trips for call in trip.calls})
    stations = [
        PageStation(name, name, *(_STATIONS[name][1:3] if name in _STATIONS else (None, None)), *_place(name))
        for name in names
    ]
    used = {trip.line for trip in trips}
    lines = [PageLine(line, name, en, ()) for line, name, en, _ in LINES if line in used]
    data = build_zip(NETWORK, stations, lines, trips, today, EXTRA_HOLIDAYS, ROUTE_METRO)
    counts: dict[str, dict[str, int]] = {}
    for trip in trips:
        by_day = counts.setdefault(trip.line, {})
        by_day[trip.service] = by_day.get(trip.service, 0) + 1
    info: dict[str, Any] = {
        "stations": len(names),
        "trains": counts,
        "without_place": [s.name for s in stations if s.latitude is None],
    }
    return Built(data, info)


def _place(name: str) -> tuple[float | None, float | None]:
    row = _STATIONS.get(name)
    return (row[3], row[4]) if row else (None, None)
