"""Nagoya Municipal Subway (名古屋市営地下鉄) from the open timetables of the City of Nagoya.

The city publishes "地下鉄駅別ポケット時刻表" on data.bodik.jp (CC BY 4.0, the dataset
`231002_7107070000_subway-timetable`, read through its CKAN API): for each line a ZIP of one spreadsheet for each
station, whose sheets 上り and 下り list the departures at the station in one direction. The files give departures,
not trains: this reader joins the departures from station to station into trains where it is sure of it, and leaves
the others alone.

- **The files**: each line has several ZIPs (the timetable of each revision); the newest is used (the date is at the
  start of its file name), and its date is shown with the data: some lines were last revised in 2023 or 2024, and the
  operator may have changed the timetable since. Each ZIP holds a spreadsheet for each station (the file's name has the
  station's code, `Ｈ０２` for the second station of the Higashiyama line, and a name cut short: the full name is in
  the sheet's title `八田駅 （高畑方面）`). A terminus has the sheet of one direction only.
- **A sheet**: the weekdays (平日) on the left and the Saturdays, Sundays and holidays (土曜・日曜・休日) on the right;
  an hour, then pairs of a mark and a minute; a busy hour goes on in the next row, which has no hour; hours 0 to 3 are
  after midnight. 備考 (below) tells what the marks are: `犬…犬山行` (a train to Inuyama), `無印` the unmarked ones.
  The columns are looked for in the sheet, not fixed.
- **Joining the departures** (`train_join.Joiner`, shared with the subways of Osaka and Kobe): between two
  neighbouring stations, in one direction, a day: no train overtakes another, so the departures at the first station and
  those at the next go in the same order, the destination is the same, and the time between them stays in a narrow
  range, learned from the data. A departure is joined to its successor only when every complete way to pair the two
  lists agrees on it. A departure with no sure successor ends its piece: the next station's one starts another, and no
  time is made up. The arrival of a train at its last station, which shows no departure, is estimated from the running
  time of the other direction (as for Seibu) and told as such (the stop only lets passengers off).
- **The share joined** is measured for each line: below 95 % (`MIN_SHARE`) the line is left as departures alone, and the
  diagnostics say so.
- **The loop**: the Meijo line (名城線) runs in a circle, 右回り (clockwise) and 左回り (counter-clockwise); a train
  that comes back to a station it called at is cut there. Its trains to the Meiko line leave it at Kanayama.
"""

from __future__ import annotations

import io
import re
import unicodedata
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from . import open_subway_data
from .base import ProviderError
from .gtfs import GtfsNetwork
from .gtfs_build import ROUTE_METRO, PageLine, PageStation, PageTrip, build_zip
from .open_data import Built, Source
from .spreadsheet import MAX_FILE, Sheet, SpreadsheetError, open_workbook
from .train_join import MIN_SHARE, Joiner, Node, Place, Way

PACKAGE = "https://data.bodik.jp/api/3/action/package_show?id=231002_7107070000_subway-timetable"
PAGE = "https://data.bodik.jp/dataset/231002_7107070000_subway-timetable"
NETWORK = GtfsNetwork(
    id="nagoya", name="Nagoya Municipal Subway", area="Nagoya, Aichi", gtfs_url=PAGE, realtime_urls=()
)
CREDIT = f"Data: 名古屋市 (CC BY 4.0), processed by this integration, {PAGE}"

# From December 29 to January 3 the timetable of Saturdays, Sundays and holidays runs, as the city announces it for
# 2026-27 (https://www.city.nagoya.jp/houdou/3003942/3003951/3006258.html). The Higashiyama line has a timetable of its
# own from December 31 to January 3, which the open files do not hold: the one of holidays stands in for it.
EXTRA_HOLIDAYS = ((12, 29), (12, 30), (12, 31), (1, 1), (1, 2), (1, 3))

# The lines: id, name, English name, the letter of the stations' codes, the resource's file name, and whether it is a
# loop (the stations then follow each other in a circle).
LINES = (
    ("higashiyama", "東山線", "Higashiyama Line", "H", "higashiyamaline", False),
    ("meijo", "名城線", "Meijō Line", "M", "meijoline", True),
    ("meiko", "名港線", "Meikō Line", "E", "meikoline", False),
    ("tsurumai", "鶴舞線", "Tsurumai Line", "T", "tsurumailine", False),
    ("sakuradori", "桜通線", "Sakura-dōri Line", "S", "sakuradoriline", False),
    ("kamiida", "上飯田線", "Kamiiida Line", "K", "kamiidaline", False),
)
WAYS = {"上り": 1, "下り": 0}  # the direction id of the way the sheet is for
DAYS = {"平日": "weekday", "土曜・日曜・休日": "holiday"}
LOOPS = {"名城線右回り": "Meijō Line clockwise", "名城線左回り": "Meijō Line counter-clockwise"}
# The hours before this one are after midnight.
FIRST_HOUR = 4
MAX_MEMBERS = 500
MAX_UNPACKED = 256 << 20

_STATIONS = {row[0]: row for row in open_subway_data.NAGOYA}
_ENGLISH = {name: row[1] for name, row in _STATIONS.items()} | dict(open_subway_data.OUTSIDE) | LOOPS
_TITLE = re.compile(r"(.+?)駅 ?\((.+)\)")
_CODE = re.compile(r"([A-Z])(\d{2})")
_MINUTE = re.compile(r"\d{1,2}")
_DATE = re.compile(r"(\d{4})(\d{2})(\d{2})_")
# (The ellipsis is three dots once the text is normalised.)
_LEGEND = re.compile(r"(.+?)(?:…|\.{3})(.+)")


def _text(value: object) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split()) if isinstance(value, str) else ""


# ── Choosing the files ────────────────────────────────────────────────────────────────────────────────────────────────
def choose(package: dict[str, Any]) -> list[Source]:
    """The newest ZIP of each line among the resources of the dataset (the date is at the start of the file's name)."""
    best: dict[str, tuple[str, ...]] = {}
    for resource in package.get("resources") or []:
        url = str(resource.get("url") or "")
        found = _DATE.search(url.rsplit("/", 1)[-1])
        if not found or not url.lower().endswith(".zip"):
            continue
        slug = url.rsplit("/", 1)[-1].lower()
        for line, _, _, _, key, _ in LINES:
            if key in slug.replace("-", "").replace("_", ""):
                stamp = "-".join(found.groups())
                if line not in best or (stamp, str(resource.get("created"))) > best[line][:2]:
                    best[line] = (stamp, str(resource.get("created")), url, str(resource.get("last_modified") or ""))
    missing = [name for line, name, _, _, _, _ in LINES if line not in best]
    if missing:
        raise ProviderError(f"Nagoya Municipal Subway: no timetable found for {', '.join(missing)}")
    return [Source(best[line][2], line, f"{best[line][0]} {best[line][3]}".strip()) for line, _, _, _, _, _ in LINES]


# ── A sheet ───────────────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass(slots=True)
class Departures:
    """The departures at a station in one direction: (minute of the service day, mark) by kind of day."""

    station: str
    code: int
    way: str
    toward: list[str]
    loop: int  # +1 clockwise, -1 counter-clockwise, 0 where the sheet says neither
    legend: dict[str, str]
    days: dict[str, list[tuple[int, str]]] = field(default_factory=dict)

    def dest(self, mark: str, default: str) -> str:
        """Where a departure goes: what the legend says of its mark (`無印` for none), else the end of the line."""
        found = self.legend.get(mark) if mark else self.legend.get("無印") or default
        if not found:
            what = f"the mark {mark!r}" if mark else "the unmarked departures"
            raise ProviderError(f"Nagoya Municipal Subway: {what} at {self.station} have no destination in its legend")
        return found


def _decode(info: zipfile.ZipInfo) -> str:
    """The name of a file of the ZIP: UTF-8 when the archive says so, else Shift-JIS (the trailing byte of some
    characters, such as 表, is a backslash: the name is taken as it was stored, not as the platform made it)."""
    if info.flag_bits & 0x800:
        return info.orig_filename
    try:
        return info.orig_filename.encode("cp437").decode("cp932")
    except UnicodeError:
        return info.filename


def _members(data: bytes, line: str) -> list[tuple[str, bytes]]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as err:
        raise ProviderError(f"Nagoya Municipal Subway: the ZIP of {line} cannot be read: {err}") from err
    with archive:
        infos = [i for i in archive.infolist() if not i.is_dir()]
        if len(infos) > MAX_MEMBERS or sum(i.file_size for i in infos) > MAX_UNPACKED:
            raise ProviderError(f"Nagoya Municipal Subway: the ZIP of {line} is too big")
        found = []
        for info in infos:
            name = _decode(info)
            base = name.rsplit("/", 1)[-1]
            if name.lower().endswith(".xlsx") and not base.startswith(("~$", ".")) and "__MACOSX" not in name:
                with archive.open(info) as handle:
                    body = handle.read(MAX_FILE + 1)
                if len(body) > MAX_FILE:
                    raise ProviderError(f"Nagoya Municipal Subway: {base} is too big")
                found.append((base, body))
    return found


def _read_sheet(sheet: Sheet, code: int) -> Departures:
    rows = sheet.rows
    title = next(
        (found for row in rows[:4] for cell in row if (found := _TITLE.fullmatch(_text(cell)))),
        None,
    )
    if title is None:
        raise ProviderError(f"Nagoya Municipal Subway: no station title in the sheet {sheet.name!r}")
    way = title[2]
    loop = 1 if "[右回り]" in way else -1 if "[左回り]" in way else 0
    toward = [n for n in re.sub(r"\[.*?\]|方面", "", way).split("・") if n]
    # The columns of the kinds of day: where their names are written, which is also where the hours are.
    head = next(
        (
            {_text(cell): column for column, cell in enumerate(row) if _text(cell) in DAYS}
            for row in rows
            if {"平日", "土曜・日曜・休日"} <= {_text(cell) for cell in row}
        ),
        None,
    )
    if head is None:
        raise ProviderError(f"Nagoya Municipal Subway: no day columns in the sheet {sheet.name!r}")
    starts = sorted(head.values())
    limit = {column: (starts[i + 1] if i + 1 < len(starts) else 1 << 30) for i, column in enumerate(starts)}
    result = Departures(_text(title[1]), code, sheet.name, toward, loop, {})
    result.days = {DAYS[name]: [] for name in head}
    hours: dict[str, int | None] = {DAYS[name]: None for name in head}
    top = next(i for i, row in enumerate(rows) if {"平日", "土曜・日曜・休日"} <= {_text(cell) for cell in row})
    end = len(rows)
    for number in range(top + 1, len(rows)):
        if any(_text(cell) == "備考" for cell in rows[number][:2]):
            end = number
            break
        row = rows[number]
        for name, column in head.items():
            day = DAYS[name]
            hour = row[column] if column < len(row) else None
            if isinstance(hour, float):
                hours[day] = int(hour) + (24 if hour < FIRST_HOUR else 0)
            for place in range(column + 1, min(limit[column], len(row))):
                cell = row[place]
                minute = str(int(cell)) if isinstance(cell, float) else _text(cell)
                if not _MINUTE.fullmatch(minute):
                    continue
                if hours[day] is None:
                    raise ProviderError(f"Nagoya Municipal Subway: a minute before any hour in {sheet.name!r}")
                mark = _text(row[place - 1]).replace("*", "") if place - 1 > column else ""
                result.days[day].append((hours[day] * 60 + int(minute), mark))
    for departures in result.days.values():
        departures.sort()
    result.legend = _legend(rows[end:])
    return result


def _legend(rows: list[list[Any]]) -> dict[str, str]:
    """What the marks mean, from the remarks below the timetable: `大…大曽根行  ド…ナゴヤドーム前矢田行`; the mark
    `無印` is the unmarked ones. The destination is without its `行`."""
    legend: dict[str, str] = {}
    for row in rows:
        for cell in row:
            for part in (
                re.split(r"\s{2,}", unicodedata.normalize("NFKC", cell).strip()) if isinstance(cell, str) else ()
            ):
                found = _LEGEND.fullmatch(part.strip())
                if found:
                    legend[found[1].strip().replace("*", "")] = found[2].strip().removesuffix("行")
    return legend


# ── A line ────────────────────────────────────────────────────────────────────────────────────────────────────────────
class _Line:
    """The sheets of a line: its stations in order, and the departures at each in each direction."""

    def __init__(self, line: str, letter: str, loop: bool, files: list[tuple[str, bytes]]) -> None:
        self.id, self.loop = line, loop
        self.names: dict[int, str] = {}
        self.sheets: dict[tuple[int, str], Departures] = {}
        for base, body in files:
            found = _CODE.search(unicodedata.normalize("NFKC", base))
            if found is None or found[1] != letter:
                raise ProviderError(f"Nagoya Municipal Subway: the file {base!r} of {line} has no station code")
            code = int(found[2])
            try:
                sheets = open_workbook(body)
            except SpreadsheetError as err:
                raise ProviderError(f"Nagoya Municipal Subway: {base!r} cannot be read: {err}") from err
            for sheet in sheets:
                if sheet.name not in WAYS:
                    continue
                data = _read_sheet(sheet, code)
                if self.names.setdefault(code, data.station) != data.station:
                    raise ProviderError(f"Nagoya Municipal Subway: two names for the station {letter}{code:02d}")
                self.sheets[code, sheet.name] = data
        if not self.names:
            raise ProviderError(f"Nagoya Municipal Subway: no station in the timetable of {line}")
        self.codes = sorted(self.names)
        self.signs = self._signs()

    def _signs(self) -> dict[str, int]:
        """For each way (上り, 下り), whether it goes toward the higher codes (+1) or the lower ones (-1), from where
        its sheets say it goes (a loop's sheets say clockwise or not)."""
        by_name = {name: code for code, name in self.names.items()}
        votes: dict[str, Counter[int]] = {way: Counter() for way in WAYS}
        for (code, way), data in self.sheets.items():
            if self.loop:
                if data.loop:
                    votes[way][data.loop] += 1
                continue
            for name in data.toward:
                if name in by_name:
                    votes[way][1 if by_name[name] > code else -1] += 1
                    break
        signs: dict[str, int] = {}
        for way, counter in votes.items():
            if counter:
                if len(counter) > 1:
                    raise ProviderError(f"Nagoya Municipal Subway: the sheets of {self.id} disagree on the way {way}")
                signs[way] = next(iter(counter))
        if len(signs) == 1:
            way = next(iter(signs))
            signs[next(w for w in WAYS if w != way)] = -signs[way]
        if len(signs) != 2:
            raise ProviderError(f"Nagoya Municipal Subway: cannot tell the ways of {self.id}")
        return signs

    def path(self, way: str) -> list[int]:
        return self.codes if self.signs[way] > 0 else self.codes[::-1]


def _english(name: str) -> str:
    return _ENGLISH.get(name, "")


def _nodes(line: _Line) -> dict[tuple[str, str], list[list[Node] | None]]:
    """The departures at each station of each way of a line, on each kind of day, as the joiner reads them."""
    names = set(line.names.values())
    nodes: dict[tuple[str, str], list[list[Node] | None]] = {}
    for way in WAYS:
        path = line.path(way)
        end = "" if line.loop else line.names[path[-1]]
        for day in DAYS.values():
            lists: list[list[Node] | None] = []
            for place, code in enumerate(path):
                data = line.sheets.get((code, way))
                found = []
                for minute, mark in data.days.get(day, []) if data else []:
                    wild = not (line.loop or mark or data.legend.get("無印")) and place == len(path) - 1
                    found.append(Node(place, minute, data.dest(mark, end), wild))
                # A sheet that is the loop's (the Meiko line's Kanayama) shows trains of the loop too: those
                # that go to the line's own stations are the line's.
                if data and data.loop and not line.loop:
                    found = [node for node in found if node.dest in names]
                lists.append(found)
            nodes[way, day] = lists
    return nodes


def build(files: dict[str, bytes], sources: list[Source], today: date) -> Built:
    """The GTFS zip of the six lines' files, and what is told of them (their dates, the share joined of each line)."""
    trips: list[PageTrip] = []
    info: dict[str, Any] = {"lines": {}}
    names: set[str] = set()
    used = []
    for source in sources:
        row = next(line for line in LINES if line[0] == source.name)
        line = _Line(row[0], row[3], row[5], _members(files[source.url], row[1]))
        ways = [
            Way(name, direction, [Place(code, line.names[code], line.names[code]) for code in line.path(name)])
            for name, direction in WAYS.items()
        ]
        joiner = Joiner(row[0], ways, _nodes(line), _english, loop=row[5], drop_leaving=True)
        result = joiner.join()
        chained = result.share >= MIN_SHARE
        made = joiner.trips(chained=chained)
        trips.extend(made)
        names |= set(line.names.values())
        used.append(PageLine(row[0], row[1], row[2], ()))
        info["lines"][row[0]] = {
            "date": source.version.split(" ")[0],
            "stations": len(line.names),
            "departures": result.departures,
            "trips": dict(Counter(t.service for t in made)),
            "joined": result.joined,
            "expected": result.expected,
            "share": round(100 * result.share, 1),
            "chained": chained,
        }
    stations = [
        PageStation(
            name,
            name,
            *(_STATIONS[name][1:3] if name in _STATIONS else (None, None)),
            *(_STATIONS[name][3:5] if name in _STATIONS else (None, None)),
        )
        for name in sorted(names)
    ]
    info["stations"] = len(stations)
    info["without_place"] = [s.name for s in stations if s.latitude is None]
    data = build_zip(NETWORK, stations, used, trips, today, EXTRA_HOLIDAYS, ROUTE_METRO)
    return Built(data, info)
