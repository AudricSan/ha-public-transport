"""JR East (JR東日本) from the timetable pages of its official website, timetables.jreast.co.jp.

JR East publishes no open data: each installation reads, for its own private use, the pages of the stations it
needs (`providers/station_pages.py` does the reading, politely). The company's pages:

- a station's **index** (`/timetable/list<station>.html`): its lines and directions, each with a page for the
  weekdays (平日) and one for the Saturdays, Sundays and national holidays (土曜・休日). The address of those pages
  holds the month of the timetable (`/<YYMM>/timetable/tt<station>/<station><NN><0|1>.html`, 0 for the weekdays):
  it changes with the timetable, so it is always taken from the index, never worked out. A page that is gone (404)
  makes the index be read again.
- a station's **timetable page**: the departures in one direction of one line, each with a link to the page of the
  train (`/<YYMM>/train/<NNN>/<NNNNNN>.html`), whose number is the same at every station the train calls at. The
  legend at the foot of the page says what the abbreviations of the type, the destination and the marks mean, and
  it differs from page to page: it is read on each one, and no symbol is worth anything before the legend says so.
- the **page of a train**: every stop with its time of arrival (着) and of departure (発), and the days it runs (a
  calendar of four months).

- **Joining the trains is exact**: a train is its link's number and the kind of day. The departures of the pages
  read are joined by that number, never by a guessed pairing; a departure with no number stays a train of its own.
- **Which pages**: a followed station, every page of it. A journey: the stations where it starts, where it changes
  line and where it ends (the cheapest way over the lines of `jreast_data.py`), and at each of them the directions
  that go along the way (the stations a direction's text names, against the map of the lines); a direction that
  cannot be told from the map is read all the same, and the stations between are not read.
- **A train that ends its run at a station of the journey** shows no departure there: its page is read (at most
  `TRAIN_PAGES` for a journey, the soonest first, chosen when the journey is planned), else its arrival is estimated
  from the shortest run of a train of the same type between the same two stations (said so in the README), else the
  train keeps its departures only.
- **Trains that do not run every day** (the legend's 運転日注意 and the like): their days are those of the calendar
  of the page of the train when it was read; a train whose days are not known is left out, never shown as daily.
  The marks that tell nothing of the days (● starts here, ■ a changed time) are only read.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from html import unescape
from itertools import pairwise
from pathlib import Path
from typing import Any, ClassVar

from . import jreast_data, station_pages
from .base import ProviderError
from .gtfs import GtfsNetwork, GtfsStatic, _read_json, _write_json
from .gtfs_build import Call, PageLine, PageStation, PageStop, PageTrip
from .japan import japan_holidays
from .station_pages import Page, PageData, PageGone, RunTimes, StationPagesProvider, _Store

HOST = "timetables.jreast.co.jp"
ADDRESS = f"https://{HOST}"
NETWORK = GtfsNetwork(
    id="jreast",
    name="JR East",
    area="Tokyo, Tohoku, Koshinetsu",
    gtfs_url=f"{ADDRESS}/timetable/",
    realtime_urls=(),
)
CREDIT = (
    f"Timetables of JR East read from {HOST} by this installation, for private use. Scheduled times only; "
    "not affiliated with JR East"
)

STATIONS = tuple(PageStation(*station) for station in jreast_data.STATIONS)
_BY_ID = {station.id: station for station in STATIONS}
_BY_NAME: dict[str, list[PageStation]] = defaultdict(list)
for _station in STATIONS:
    _BY_NAME[_station.name].append(_station)
LINES = tuple(
    PageLine(line, name, en, tuple(PageStop(station, station, "", "") for station in stops.split()))
    for line, name, en, stops in jreast_data.LINES
)
_LINES_AT: dict[str, list[PageLine]] = defaultdict(list)
for _line in LINES:
    for _stop in _line.stops:
        _LINES_AT[_stop.station].append(_line)

# The three kinds of page, told by the direction of a `Page`: a station's index, the weekdays', the Saturdays,
# Sundays and holidays', and the page of a train.
LIST, TRAIN = "list", "train"
DAYS = {"0": "weekday", "1": "holiday"}
# What is read for one journey: the pages of trains, the gateways to another company (nearest first), and the slack
# (in stations) with which a direction is still taken to go along the way.
TRAIN_PAGES = 12
MAX_GATEWAYS = 3
ROW_SLACK = 1
# Hours 0 to 3 are after midnight: they belong to the service day before.
FIRST_HOUR = 4
JAPAN = timezone(timedelta(hours=9))
# From December 30 to January 3 the timetable of the Saturdays, Sundays and holidays runs. Written in the calendars of
# the pages of two trains (a weekday one and a holiday one, 081821 and 061111, read on 2026-12-23): the weekday train
# does not run on those days and the holiday train does. It is not an announcement of the company.
EXTRA_HOLIDAYS = ((12, 30), (12, 31), (1, 1), (1, 2), (1, 3))

# The English names of the types of train as the pages write them (the other names stay Japanese).
TYPES_EN = {
    "普通": "Local",
    "快速": "Rapid",
    "通勤快速": "Commuter Rapid",
    "かがやき": "Kagayaki",
    "あさま": "Asama",
    "はくたか": "Hakutaka",
}
# The destinations that are no station (the pages' own words) with an English name: the loop of the Yamanote line.
DESTINATIONS_EN = {"環状運転": "Loop"}
# A line the pages call by another name than the list of lines does.
ALIASES = {"中央線": "中央本線"}
# The trains whose pages are asked for, by folder of pages and scope of a journey: when, and which (kept in
# `trains.json` next to the pages); the folders with a choice not written yet.
_CHOICES: dict[Path, dict[str, dict[str, Any]]] = {}
_UNSAVED: set[Path] = set()
# What a mark's meaning says of a train that runs on some days only.
_NOT_DAILY = re.compile("運転日|臨時|季節|運休|不定期|限定")

_ROW = re.compile(r"<tr>\s*<th>(.*?)</th>\s*<td>(.*?)</td>(.*?)</tr>", re.DOTALL)
_LINK = re.compile(r'href="\.\./(\d{2})(\d{2})/timetable/tt(\d{4})/\3(\d{2})([01])\.html"')
_HEADING = re.compile(r"<h2>([^<]*駅[^<]*)</h2>")
_HOUR = re.compile(r'<tr id="time_(\d+)">(.*?)</tr>', re.DOTALL)
_ITEM = re.compile(
    r'<div class="timetable_time" data-train="([^"]*)" data-dest="([^"]*)" data-misc="([^"]*)"[^>]*>(.*?)</div>',
    re.DOTALL,
)
_NUMBER = re.compile(r'href="[^"]*/train/(\d+)/(\d+)\.html"')
_MINUTE = re.compile(r'class="minute">(?:<span class="sp">)?\s*(\d{1,2})\s*<')
_LEGEND = re.compile(r"<dt>([^<]*)</dt>\s*<dd>(.*?)</dd>", re.DOTALL)
_ENTRY = re.compile(r"<span[^>]*>([^<]*)</span>")
_STOP = re.compile(r'<tr class="time">(.*?)</tr>', re.DOTALL)
_STOP_CODE = re.compile(r"list(\d{4})\.html")
_CLOCK = re.compile(r"(\d{1,2}):([0-5]\d)\s*(発|着)")
_MONTH = re.compile(r"<caption>(\d{4})年(\d{1,2})月</caption>(.*?)</table>", re.DOTALL)
_OK = re.compile(r'<td class="ok">\s*<span[^>]*>\s*(\d{1,2})\s*</span>')


def _text(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def _clock(hour: int, minute: int) -> int:
    return (hour + 24 if hour < FIRST_HOUR else hour) * 60 + minute


# ── The pages ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def parse_index(text: str) -> tuple[str, list[list[Any]]] | None:
    """A station's index: the month of its timetable ("2027-01") and, for each line and direction, [number of the
    direction, line, direction's text, days ("0", "1", or both) that have a page]. A station whose every direction is
    greyed out (`inactive`: a line closed for a while, such as the Rikuu East Line after a flood) has no month and a
    row with no number and no day for each direction: it is read, and has no timetable page."""
    if 'class="result_02"' not in text:
        return None
    months: set[tuple[str, str]] = set()
    rows: list[list[Any]] = []
    closed: list[list[Any]] = []
    for heading, towards, rest in _ROW.findall(text):
        links = _LINK.findall(rest)
        if not links:
            if 'class="inactive"' in rest:
                closed.append(["", _text(heading), _text(towards), ""])
            continue
        months |= {(link[0], link[1]) for link in links}
        numbers = {link[3] for link in links}
        if len(numbers) != 1:
            return None
        days = "".join(sorted({link[4] for link in links}))
        rows.append([numbers.pop(), _text(heading), _text(towards), days])
    if not rows and closed:
        return "", closed
    if not rows or len(months) != 1:
        return None
    year, month = months.pop()
    return f"20{year}-{month}", rows


def parse_timetable(text: str) -> tuple[str, list[list[Any]]] | None:
    """A timetable page: [line, direction's text, legend] then, for each departure, [train number ("" when the page
    links none), minute of the service day, type, destination, marks, folder of the train's page]; the type and the
    destination are the legend's abbreviations. None when a departure cannot be read, or the page has none."""
    heading = _HEADING.search(text)
    if heading is None:
        return None
    parts = re.split(r"[\s　]+", heading[1].strip(), maxsplit=2)
    if len(parts) < 3:
        return None
    rows: list[list[Any]] = [["tt", parts[1], parts[2], _legend(text)]]
    # An hour with no departure holds an empty `timetable_time` (no data-train): it is no departure.
    expected = text.count('class="timetable_time" data-train=')
    for hour, block in _HOUR.findall(text):
        for kind, destination, marks, item in _ITEM.findall(block):
            minute, number = _MINUTE.search(item), _NUMBER.search(item)
            if minute is None or int(minute[1]) > 59 or int(hour) > 27:
                return None
            rows.append(
                [
                    number[2] if number else "",
                    _clock(int(hour), int(minute[1])),
                    kind,
                    destination,
                    [mark for mark in marks.split(",") if mark],
                    number[1] if number else "",
                ]
            )
    if len(rows) == 1 or len(rows) - 1 != expected:
        return None
    return "", rows


def _legend(text: str) -> dict[str, dict[str, str]]:
    """What the abbreviations of a page mean: {"types": …, "dests": …, "marks": …}, each abbreviation to its meaning."""
    found: dict[str, dict[str, str]] = {"types": {}, "dests": {}, "marks": {}}
    start = text.find("timetable-daydetail-legend")
    for title, body in _LEGEND.findall(text[start:] if start >= 0 else ""):
        which = "types" if "種別" in title else "dests" if "行き先" in title else "marks" if "マーク" in title else ""
        for entry in _ENTRY.findall(body) if which else ():
            key, _, meaning = unescape(entry).partition("=")
            # Several abbreviations may share a meaning (`無印・普=普通`).
            for abbreviation in key.replace("(斜体)", "").split("・"):
                found[which][abbreviation.strip()] = meaning.strip()
    return found


def parse_train(text: str) -> tuple[str, list[list[Any]]] | None:
    """The page of a train: [number, type, days written (the 運転日 list), days it runs (ISO dates)] then each stop
    as [station, minute of arrival or None, minute of departure or None]; a stop with no time (a train that goes
    through) is left out. None when fewer than two stops can be read."""
    number = re.search(r"<th>列車番号</th>\s*<td[^>]*>(.*?)</td>", text, re.DOTALL)
    kind = re.search(r"<th>列車種別</th>\s*<td[^>]*>(.*?)</td>", text, re.DOTALL)
    written = re.search(r"<th>運転日</th>\s*<td[^>]*>(.*?)</td>", text, re.DOTALL)
    if number is None or kind is None or "tbl_train" not in text:
        return None
    days = [
        date(int(year), int(month), int(day)).isoformat()
        for year, month, body in _MONTH.findall(text)
        for day in _OK.findall(body)
    ]
    rows: list[list[Any]] = [
        [
            "train",
            _text(number[1]),
            _text(kind[1]),
            re.findall(r"<li>([^<]*)</li>", written[1]) if written else [],
            days,
        ]
    ]
    last = 0
    for block in _STOP.findall(text):
        code = _STOP_CODE.search(block)
        times: dict[str, int] = {}
        for hour, minute, label in _CLOCK.findall(block):
            moment = _clock(int(hour), int(minute))
            while moment < last:
                moment += 24 * 60
            times[label] = last = moment
        if code is not None and times:
            rows.append([code[1], times.get("着"), times.get("発")])
    return ("", rows) if len(rows) > 2 else None


# ── The trains ────────────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass(slots=True)
class _Train:
    """What the pages show of a train on a kind of day: where it was seen and when, and its text."""

    line: str
    kind: str
    destination: str
    first: int
    calls: set[tuple[int, str]] = field(default_factory=set)
    not_daily: bool = False

    def runs(self) -> list[list[tuple[str, int]]]:
        """The calls in time order, cut where a station comes again (a train that goes round a loop shows the same
        number twice at a station: it is two runs, each its own train)."""
        found: list[list[tuple[str, int]]] = []
        for minute, station in sorted(self.calls):
            if not found or any(station == seen for seen, _ in found[-1]):
                found.append([])
            found[-1].append((station, minute))
        return found


class JrEastProvider(StationPagesProvider):
    """JR East: every station and line, each page read when a station or a journey needs it."""

    id = "jreast"
    name = "JR East"
    area = "Japan"
    url = "https://www.jreast.co.jp/"
    needs_network = True
    host = HOST
    networks = (NETWORK,)
    stations = STATIONS
    page_lines = LINES
    loops = jreast_data.LOOPS
    credit = CREDIT
    extra_holidays = EXTRA_HOLIDAYS
    _REACH: ClassVar[dict[str, dict[str, int]]] = {}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        # The stations of the journey planned, and the stretches between them (`journey_scope`); the trains whose
        # pages are read for it (chosen once the timetable pages are, kept until the journey is planned again).
        self._journey_stations: frozenset[str] = frozenset()
        self._journey_segments: tuple[tuple[str, str], ...] = ()
        self._train_choice: frozenset[Page] | None = None
        self._train_month = ""
        self.left_out = 0

    def sources(self) -> dict[str, Any]:
        # The trains left out of the last timetable made (no days known), and the lines whose order is doubtful.
        return {"trains_left_out": self.left_out, "lines_cut": sorted(jreast_data.SPLIT)}

    # ── The pages and their addresses ──────────────────────────────────────────────────────────────────────────────
    def _month(self, page: Page) -> str:
        """The `YYMM` of the address of a page: its station's index, else (a train) the newest of the indexes read."""
        pages = self._store().pages
        index = pages.get(Page(page.code[:4], LIST)) if page.direction != TRAIN else None
        revisions = [index.revision] if index else [d.revision for p, d in pages.items() if p.direction == LIST]
        revision = max(revisions, default="")
        if not re.fullmatch(r"20\d\d-\d\d", revision):
            raise ProviderError(f"{self.network_name}: the index of the station of {page.code} is not read")
        return revision[2:4] + revision[5:7]

    def page_url(self, page: Page) -> str:
        if page.direction == LIST:
            return f"{ADDRESS}/timetable/list{page.code}.html"
        month = self._month(page)
        if page.direction == TRAIN:
            folder, _, number = page.code.partition("-")
            return f"{ADDRESS}/{month}/train/{folder}/{number}.html"
        return f"{ADDRESS}/{month}/timetable/tt{page.code[:4]}/{page.code}{page.direction}.html"

    def page_revision(self, page: Page, revision: str) -> str:
        if page.direction == LIST:
            return revision
        month = self._month(page)
        return f"20{month[:2]}-{month[2:]}"

    def parse_page(self, text: str) -> tuple[str, list[list[Any]]] | None:
        if 'id="tbl_train"' in text:
            return parse_train(text)
        if 'class="timetable_time"' in text:
            return parse_timetable(text)
        return parse_index(text)

    async def _download(self, path: Path, meta_path: Path, meta: dict[str, Any], *, renew: bool = False) -> None:
        await self._remember()
        try:
            await super()._download(path, meta_path, meta, renew=renew)
        finally:
            await self._remember()

    async def _load_static_locked(self, *, refresh: bool) -> GtfsStatic:
        await self._remember()
        try:
            return await super()._load_static_locked(refresh=refresh)
        finally:
            await self._remember()

    async def _read_page(self, store: _Store, page: Page) -> None:
        try:
            await super()._read_page(store, page)
        except PageGone:
            if page.direction == LIST:
                raise
            # The month of the timetable has changed, and with it the addresses: the index is read again (the pages
            # of the old month are no longer used), and the page once more.
            station = page.code[:4] if page.direction != TRAIN else min(self._followed | self._journey_stations)
            await super()._read_page(store, Page(station, LIST))
            await super()._read_page(store, page)

    # ── Which pages ────────────────────────────────────────────────────────────────────────────────────────────────
    def _reach_of(self, station: str) -> dict[str, int]:
        if station not in self._REACH:
            self._REACH[station] = self.line_map.reach([station])
        return self._REACH[station]

    def journey_scope(self, origin: Collection[str], destination: Collection[str], gateways: Collection[str]) -> None:
        """Both ends here: the cheapest way between them (else, if no line joins them, the ways to and from the
        nearest gateways); one end here: the ways between it and the nearest gateways, where a journey may change to
        another company."""
        where = self.line_map
        ways: list[list[str]] = []
        if origin and destination:
            way = where.waypoints(origin, destination)
            ways = [way] if way else self._through(origin, gateways, True) + self._through(destination, gateways, False)
        elif origin:
            ways = self._through(origin, gateways, True)
        elif destination:
            ways = self._through(destination, gateways, False)
        ways = [way for way in ways if way]
        self._journey_stations = frozenset(station for way in ways for station in way)
        self._journey_segments = tuple(pair for way in ways for pair in pairwise(way))
        self._train_choice = None

    def _through(self, end: Collection[str], gateways: Collection[str], towards: bool) -> list[list[str]]:
        """The ways between a station and the `MAX_GATEWAYS` gateways nearest to it (to them if `towards`)."""
        reach = self.line_map.reach(end)
        nearest = sorted((reach[g], g) for g in gateways if g in reach)[:MAX_GATEWAYS]
        return [
            self.line_map.waypoints(end, [gateway]) if towards else self.line_map.waypoints([gateway], end)
            for _, gateway in nearest
        ]

    def _named(self, towards: str) -> set[str]:
        """The stations a direction's text names (`大宮・川越方面 (下り)`)."""
        names = re.sub(r"[(（].*?[)）]|方面", "", towards)
        return {s.id for name in re.split(r"[・･、,/]", names) for s in _BY_NAME.get(name.strip(), ())}

    def _goes_along(self, row: list[Any], station: str, start: str, stop: str) -> bool:
        """Whether a direction of an index (`row`, at `station`: `start` or `stop`) serves the stretch from `start` to
        `stop`: its line is one of the lines that hold both stations (a line the lists do not know is let through),
        and it names a station that is `stop`, or one that `stop` lies on the way to from `start`. A text that names
        no station of the lines cannot be told: it is taken to go along."""
        lines = {line.id for line in _LINES_AT[start]} & {line.id for line in _LINES_AT[stop]}
        known = {line for line, _ in self._matches(row[1], station)}
        if known and lines and not known & lines:
            return False
        named = self._named(row[2])
        if not named:
            return True
        here, there = self._reach_of(start), self._reach_of(stop)
        far = 1 << 20
        return any(
            name == stop or here.get(stop, far) + there.get(name, far) <= here.get(name, far) + ROW_SLACK
            for name in named
        )

    def _rows(self, usable: Mapping[Page, PageData], station: str) -> list[list[Any]]:
        data = usable.get(Page(station, LIST))
        return list(data.rows) if data else []

    def _needed(self) -> set[Page]:
        usable = self._store().usable(station_pages._wall())
        stations = set(self._followed) | set(self._journey_stations)
        pages = {Page(station, LIST) for station in stations}
        for station in self._followed:
            pages |= {Page(station + row[0], day) for row in self._rows(usable, station) for day in row[3]}
        for start, stop in self._journey_segments:
            for station in (start, stop):
                pages |= {
                    Page(station + row[0], day)
                    for row in self._rows(usable, station)
                    if self._goes_along(row, station, start, stop)
                    for day in row[3]
                }
        return pages | self._trains(usable, pages)

    def _network_pages(self, usable: Mapping[Page, PageData]) -> set[Page]:
        """The whole network: the index of every station and, for each index read, the pages of its lines and
        directions for each kind of day (no page of a train)."""
        pages = {Page(station.id, LIST) for station in STATIONS}
        for station in STATIONS:
            pages |= {Page(station.id + row[0], day) for row in self._rows(usable, station.id) for day in row[3]}
        return pages

    def _station_of(self, page: Page) -> str:
        return page.code[:4]

    def _rank(self, page: Page) -> int:
        # Every index before the timetables: the indexes tell which timetables there are.
        return 0 if page.direction == LIST else 1

    # ── The pages of trains ────────────────────────────────────────────────────────────────────────────────────────
    def _trains(self, usable: Mapping[Page, PageData], pages: set[Page]) -> set[Page]:
        """The pages of the trains of the journey that need one, once the timetable pages are read: those that end at a
        station of the journey (their arrival is on no timetable page) and those that do not run every day (the days
        are on theirs); at most `TRAIN_PAGES`, the soonest first. The choice is made once for a journey and kept on
        disk for `PAGE_TTL` (a renewal of the pages): planned again, or after a restart, the same trains are asked
        for, not others (the limit is for a journey and a renewal, not for each time it is planned)."""
        if not self._journey_stations:
            return set()
        month = max((data.revision for page, data in usable.items() if page.direction == LIST), default="")
        if self._train_choice is None or self._train_month != month:
            # Only once every index and timetable page the journey needs is read: before, the choice would be of none.
            if not all(page in usable for page in pages):
                return set()
            self._train_month = month
            folder, key, now = self._store().folder, self._scope_key(), station_pages._wall()
            kept = _CHOICES.get(folder, {}).get(key)
            # The trains of another timetable may no longer be there: a new month makes the choice be made again.
            fresh = kept is not None and now - kept["at"] < station_pages.PAGE_TTL.total_seconds()
            if fresh and kept.get("month") == month:
                self._train_choice = frozenset(Page(code, TRAIN) for code in kept["pages"])
            else:
                timetables = [page for page in pages if page.direction in DAYS]
                chosen = self._choose(usable, timetables)
                self._train_choice = frozenset(chosen)
                _CHOICES.setdefault(folder, {})[key] = {
                    "at": now,
                    "month": month,
                    "pages": sorted(page.code for page in chosen),
                }
                _UNSAVED.add(folder)
        return set(self._train_choice)

    def _scope_key(self) -> str:
        """What tells a journey's scope from another's (the stations it reads)."""
        return hashlib.sha256(json.dumps(sorted(self._journey_stations)).encode()).hexdigest()[:16]

    async def _remember(self) -> None:
        """Load the choices of trains kept on disk (once), and keep the ones just made."""
        folder = self._store().folder
        if folder not in _CHOICES:
            _CHOICES[folder] = await self._executor(_read_json, folder / "trains.json")
        if folder in _UNSAVED:
            _UNSAVED.discard(folder)
            await self._executor(_write_json, folder / "trains.json", _CHOICES[folder])

    def _choose(self, usable: Mapping[Page, PageData], timetables: list[Page]) -> list[Page]:
        seen: set[tuple[str, str, str]] = set()
        for page in timetables:
            seen |= {(row[0], page.direction, page.code[:4]) for row in usable[page].rows[1:] if row[0]}
        moment = datetime.fromtimestamp(station_pages._wall(), JAPAN)
        today = "0" if moment.weekday() < 5 and moment.date() not in japan_holidays(moment.year) else "1"
        now = moment.hour * 60 + moment.minute
        found: dict[str, tuple[tuple[int, int, int], Page]] = {}
        for page in timetables:
            meta, rows = usable[page].rows[0], usable[page].rows[1:]
            legend = meta[3]
            for number, minute, _kind, destination, marks, folder in rows:
                if not number:
                    continue
                ends = {
                    s.id
                    for s in _BY_NAME.get(legend["dests"].get(destination, ""), ())
                    if s.id in self._journey_stations and (number, page.direction, s.id) not in seen
                }
                dated = any(_NOT_DAILY.search(legend["marks"].get(mark, "")) for mark in marks)
                if ends or dated:
                    # The day of the page, today's first, then by how soon the train leaves.
                    order = (0 if ends else 1, page.direction != today, (minute - now) % (24 * 60))
                    if number not in found or order < found[number][0]:
                        found[number] = (order, Page(f"{folder}-{number}", TRAIN))
        return [page for _, page in sorted(found.values())[:TRAIN_PAGES]]

    # ── The trains ─────────────────────────────────────────────────────────────────────────────────────────────────
    def assemble(self, pages: Mapping[Page, PageData]) -> list[PageTrip]:
        """The trains of all the pages kept, whoever asked for them: the zip is shared by every entry, so nothing here
        depends on the journey of this one (the arrivals are estimated at every station read)."""
        self.left_out = 0
        read = {page.code[:4] for page in pages if page.direction in DAYS}
        trains: dict[tuple[str, str], _Train] = {}
        for page, data in sorted(pages.items()):
            if page.direction not in DAYS or data.rows[0][0] != "tt":
                continue
            _, line, _, legend = data.rows[0]
            station = page.code[:4]
            for number, minute, kind, destination, marks, _ in data.rows[1:]:
                key = (number or f"{station}-{minute}-{kind}-{destination}", page.direction)
                train = trains.get(key)
                if train is None:
                    train = trains[key] = _Train(
                        line,
                        legend["types"].get(kind, kind),
                        legend["dests"].get(destination, ""),
                        minute,
                    )
                train.calls.add((minute, station))
                # One page may say it and another not: a train marked anywhere is not shown as daily.
                train.not_daily |= any(_NOT_DAILY.search(legend["marks"].get(mark, "")) for mark in marks)
                train.first = min(train.first, minute)
        runs = RunTimes()
        for train in trains.values():
            for run in train.runs():
                for i, (before, start) in enumerate(run):
                    for after, stop in run[i + 1 :]:
                        runs.add(before, after, train.kind, stop - start)
        stops = {page.code.partition("-")[2]: data.rows for page, data in pages.items() if page.direction == TRAIN}
        trips: list[PageTrip] = []
        dated: set[str] = set()
        for (key, day), train in sorted(trains.items(), key=lambda item: (item[1].first, item[0])):
            detail = stops.get(key)
            dates: tuple[date, ...] = ()
            if train.not_daily:
                days = detail[0][4] if detail else []
                if not days:
                    self.left_out += 1
                    continue
                if key in dated:
                    continue
                dated.add(key)
                dates = tuple(date.fromisoformat(d) for d in days)
            if detail:
                # The page of the train says all of it: one trip, whatever the runs the timetables showed.
                trips.append(self._trip(f"{day}-{key}", train, train.runs()[0], detail, runs, dates, read))
            else:
                trips.extend(
                    self._trip(f"{day}-{key}-{n}" if n else f"{day}-{key}", train, run, None, runs, dates, read)
                    for n, run in enumerate(train.runs())
                )
        return sorted(trips, key=lambda trip: (trip.service, trip.calls[0].departure, trip.id))

    def _trip(  # noqa: PLR0913
        self,
        ident: str,
        train: _Train,
        run: list[tuple[str, int]],
        detail: list[list[Any]] | None,
        runs: RunTimes,
        dates: tuple[date, ...],
        read: set[str],
    ) -> PageTrip:
        items = [Call(station, minute * 60, minute * 60) for station, minute in run]
        number = ""
        if detail:
            number = detail[0][1]
            known = [row for row in detail[1:] if row[0] in _BY_ID]
            if {c.station for c in items} <= {row[0] for row in known}:
                items = [
                    Call(
                        row[0],
                        (row[1] if row[1] is not None else row[2]) * 60,
                        (row[2] if row[2] is not None else row[1]) * 60,
                        board=row[2] is not None,
                    )
                    for row in known
                ]
        elif train.destination:
            ends = [s.id for s in _BY_NAME.get(train.destination, ()) if s.id in read]
            if len(ends) == 1 and ends[0] not in {station for station, _ in run}:
                gap = runs.get(run[-1][0], ends[0], train.kind)
                if gap is not None:
                    minute = run[-1][1] + gap
                    items.append(Call(ends[0], minute * 60, minute * 60, board=False))
        end = _BY_NAME.get(train.destination, [None])[0] if len(_BY_NAME.get(train.destination, ())) == 1 else None
        english = TYPES_EN.get(train.kind, train.kind)
        place = end.en if end is not None and end.en else DESTINATIONS_EN.get(train.destination, train.destination)
        plain = train.kind == "普通"
        return PageTrip(
            id=ident,
            line=self._route(train.line, items[0].station),
            service=DAYS[ident[0]],
            headsign=train.destination if plain else f"{train.kind} {train.destination}".strip(),
            headsign_en=place if plain else f"{english} {place}".strip(),
            number=number,
            direction=0,
            calls=items,
            dates=dates,
        )

    # ── The lines ──────────────────────────────────────────────────────────────────────────────────────────────────
    @staticmethod
    def _tokens(name: str) -> list[str]:
        """The names of the lines in a page's line (`京浜東北線・根岸線`), with the aliases put right."""
        tokens = []
        for part in re.split(r"[・･()（）\s/]+", unicodedata.normalize("NFKC", name)):
            token = part
            for alias, line in ALIASES.items():
                token = token.replace(alias, line)
            if len(token) > 1:
                tokens.append(token)
        return tokens

    def _matches(self, name: str, station: str) -> list[tuple[str, int]]:
        """The lines of the list that a page's line name is, among the lines of the station, with how well: the same
        name, else the line's name in the page's (総武線 in 総武線各駅停車), else the page's in the line's."""
        tokens = self._tokens(name)
        found = []
        for line in _LINES_AT[station]:
            best = 0
            for token in tokens:
                if token == line.name:
                    score = 100
                elif line.name in token:
                    score = len(line.name)
                else:
                    score = len(token) if token in line.name else 0
                best = max(best, score)
            if best:
                found.append((line.id, best))
        return found

    def _route(self, name: str, station: str) -> str:
        """The line of the list a page's line is, else a line of the page's own name."""
        found = self._matches(name, station)
        return max(found, key=lambda match: match[1])[0] if found else f"page:{name}"

    def lines_for(self, trips: Iterable[PageTrip]) -> Iterable[PageLine]:
        own = {line.id for line in LINES}
        extra = sorted({trip.line for trip in trips if trip.line not in own})
        return (*LINES, *(PageLine(line, line.removeprefix("page:"), None, ()) for line in extra))
