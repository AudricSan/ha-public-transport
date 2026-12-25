"""Companies that publish a timetable page for each station and direction, read page by page by each installation.

Some Japanese companies publish no open data, only timetable pages: the departures of one station, in one direction.
This provider reads them from the company's official website and turns what it read into a GTFS zip kept in the usual
place (`<slug>.zip`), so that the GTFS provider and the journey engine work on it without changes. A company is a
subclass that knows its address, its stations and lines, how to read a page and how to join the pages' trains.

- The search of a station needs no page: the zip holds, from the start, a "map" trip for each line and direction (calls
  with no time, on a day no service runs), which lists the stations of each line and nothing else.
- Only the pages that are needed are read: both directions of the followed stations, and for a journey the pages of the
  stations on the possible ways from the departure to the arrival, in the direction of the way, changes included
  (computed from the map of the lines alone, with no request). A journey with another company's network may change
  at any station a walk away from it (`journey_scope`).
- With the option "whole network" (`whole_network`, set by the entries) every page of the company's network is read
  too, after those that are needed and in the background: at most `NETWORK_PAGES_PER_SYNC` of them each time the
  timetable is asked for, the stations nearest to the followed ones first, and renewed when old. A page of the network
  not read yet is not an error, and the zip is made again for them at most every `NETWORK_REBUILD_EVERY`.
- The pages are kept on disk (`<slug>.pages/`), shared by every entry of the company: the zip is made from all of them,
  a page already read is not read again before `PAGE_TTL`, and one is renewed a few at a time, not all at once.
- One request at a time per site, at least `request_interval` seconds apart, whatever the entries. An answer 403 or 429
  stops every reading from the site for a day (longer when `Retry-After` says so), told in the log; nothing works around
  it. A page that cannot be read, or that has changed so that no departure is found, keeps its last version.
- A zip made on a PC from pages read there (`scripts/build_fallback.py`) can be copied by hand next to the zip as
  `<slug>.fallback.zip` with its `<slug>.fallback.json`. It is the "fallback zip": used only when the pages read here
  do not give a timetable (`_load_static_locked`), never written, renamed or deleted by this code.
"""

from __future__ import annotations

import asyncio
import hashlib
import heapq
import json
import logging
import time
from abc import abstractmethod
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any, ClassVar, NamedTuple

import aiohttp

from .base import Departure, ProviderError, ProviderRateLimitError, Stop
from .gtfs import _LOCKS, GtfsStatic, _file_version, _is_timetable, _read_json, _write_json
from .gtfs_build import ROUTE_TRAIN, PageLine, PageStation, PageStop, PageTrip, build_zip
from .japan import USER_AGENT, JapanProvider

_LOGGER = logging.getLogger(__name__)

PAGE_TIMEOUT = aiohttp.ClientTimeout(total=30)
# A page is read again after this long, a few at a time (`RENEW_PER_SYNC`), and no longer used after `PAGE_MAX_AGE`.
PAGE_TTL = timedelta(days=7)
PAGE_MAX_AGE = timedelta(days=30)
RENEW_PER_SYNC = 4
# With the whole network read: the pages of it read (or renewed) at most at each reading (about two minutes at 2 s a
# page, so that the departures asked for never wait for hours), and the time between two makings of the zip while only
# such pages changed (a page that is needed makes it at once).
NETWORK_PAGES_PER_SYNC = 60
NETWORK_REBUILD_EVERY = timedelta(minutes=15)
# A site that refused (HTTP 403 or 429) is left alone this long, or as long as it asks for.
BLOCK_TIME = timedelta(hours=24)
# A page of an older revision than another one is out of date when it was read this long before it, or more. Read since
# (or together), it is what the site shows: its revision is just older, and asking again would not change it.
REVISION_GRACE = timedelta(hours=1)
# A page that failed is not asked for again before this many seconds; reading stops after this many failures in a row.
RETRY_FAILED = 3600
MAX_FAILURES = 3
REBUILD_AFTER = timedelta(days=30)
# With the whole network read, the own zip is kept over the fallback zip while at most this share of the network's
# pages is missing.
FALLBACK_MISSING_SHARE = 0.02
# What the zip is made of changes with this number: bumped whenever the way it is built does.
BUILD_VERSION = 1

# The map of the lines: a change from a line to another costs as much as this many stations, and the pages kept are
# those of the ways that cost at most this much more than the cheapest one.
CHANGE_COST = 3
SLACK = 1
# Where a way ends in a direction that has no page, the pages of the other direction are also read for these stations
# before it: the arrival of a train that ends there is not on any page and is estimated from them.
END_STATIONS = 6

# Time since the last request, per site, and the clocks: replaced by the tests.
_clock = time.monotonic
_wall = time.time
_sleep = asyncio.sleep


class PageGone(ProviderError):
    """The site answered that the page is not there (HTTP 404 or 410): a page of a revision the site has dropped."""


class Page(NamedTuple):
    """A timetable page: the departures at one station of one line, in one direction."""

    code: str  # the company's code of the station on the line
    direction: str


@dataclass(slots=True)
class PageData:
    """A page as it was read: when, the timetable's revision (an ISO date, or empty) and its rows as the company's
    reader made them (JSON data)."""

    at: float
    revision: str
    rows: list[list[Any]]


class PageInfo(NamedTuple):
    """Where a page is on the map: its line, its place in the line's stops and the way it goes (+1 toward the end)."""

    line: str
    position: int
    step: int
    station: str


class RunTimes:
    """The shortest time the trains seen at two stations take to run between them, by type of train and for any."""

    def __init__(self) -> None:
        self._typed: dict[tuple[str, str, str], int] = {}
        self._any: dict[tuple[str, str], int] = {}

    def add(self, start: str, end: str, kind: str, gap: int) -> None:
        if gap > 0:
            self._typed[start, end, kind] = min(gap, self._typed.get((start, end, kind), gap))
            self._any[start, end] = min(gap, self._any.get((start, end), gap))

    def get(self, start: str, end: str, kind: str) -> int | None:
        """The minutes a train of this type takes from `start` to `end`, else the shortest of any type."""
        return self._typed.get((start, end, kind)) or self._any.get((start, end))


# ── The map of the lines ──────────────────────────────────────────────────────────────────────────────────────────────
class LineMap:
    """The stations and the lines, to tell which pages a station or a journey needs (no timetable, no request)."""

    def __init__(
        self, lines: Iterable[PageLine], transfers: Mapping[str, str] | None = None, loops: Collection[str] = ()
    ) -> None:
        self.lines = tuple(lines)
        # The lines that run in a circle: the last stop of its list is next to the first.
        self._loops = {number for number, line in enumerate(self.lines) if line.id in loops}
        # The stations that are a change of lines though they are two stations (a walk away, under the same name): each
        # to the one it is a change with. A change is made from the one to the other as at a station of two lines.
        members: dict[str, set[str]] = {}
        for name in (*(transfers or {}), *(transfers or {}).values()):
            members.setdefault((transfers or {}).get(name, name), set()).add(name)
        self._groups = {name: group for group in members.values() for name in group}
        # The states are (line, position): a station on two lines is two states.
        self._at: dict[str, list[tuple[int, int]]] = {}
        self.info: dict[Page, PageInfo] = {}
        for number, line in enumerate(self.lines):
            for position, stop in enumerate(line.stops):
                self._at.setdefault(stop.station, []).append((number, position))
                for digit, step in ((stop.up, -1), (stop.down, 1)):
                    if digit:
                        self.info[Page(stop.code, digit)] = PageInfo(line.id, position, step, stop.station)

    def _changes(self, station: str) -> list[tuple[int, int]]:
        """The states a change can be made to from a station: those of the station and of those it is a change with."""
        return [state for name in sorted(self._groups.get(station, {station})) for state in self._at.get(name, ())]

    def pages_of(self, stations: Iterable[str]) -> set[Page]:
        """Every page of these stations."""
        return {
            page
            for station in stations
            for number, position in self._at.get(station, ())
            for page in self._pages(self.lines[number].stops[position])
        }

    @staticmethod
    def _pages(stop: PageStop) -> list[Page]:
        return [Page(stop.code, digit) for digit in (stop.up, stop.down) if digit]

    def _distances(
        self, stations: Iterable[str], parents: dict[tuple[int, int], tuple[int, int]] | None = None
    ) -> dict[tuple[int, int], int]:
        """The cost from these stations to every state: a station along a line costs 1, a change `CHANGE_COST`.
        `parents` (when given) is filled with the state each one was reached from."""
        found: dict[tuple[int, int], int] = {}
        queue: list[tuple[int, tuple[int, int]]] = []
        for station in stations:
            for state in self._at.get(station, ()):
                found[state] = 0
                queue.append((0, state))
        heapq.heapify(queue)
        while queue:
            cost, state = heapq.heappop(queue)
            if cost > found.get(state, cost):
                continue
            number, position = state
            stops = self.lines[number].stops
            nearby = (self._next(number, position, step) for step in (-1, 1))
            moves = [(1, (number, target)) for target in nearby if target is not None]
            moves += [(CHANGE_COST, other) for other in self._changes(stops[position].station) if other != state]
            for price, target in moves:
                if cost + price < found.get(target, cost + price + 1):
                    found[target] = cost + price
                    if parents is not None:
                        parents[target] = state
                    heapq.heappush(queue, (cost + price, target))
        return found

    def _next(self, number: int, position: int, step: int) -> int | None:
        """The place of the stop after this one in a direction (None at the end of a line; a loop has none)."""
        size = len(self.lines[number].stops)
        target = position + step
        if number in self._loops:
            return target % size
        return target if 0 <= target < size else None

    def reach(self, stations: Iterable[str]) -> dict[str, int]:
        """The cost from these stations to every station (the cheapest of its states)."""
        best: dict[str, int] = {}
        for (number, position), cost in self._distances(stations).items():
            station = self.lines[number].stops[position].station
            if cost < best.get(station, cost + 1):
                best[station] = cost
        return best

    def waypoints(self, origin: Iterable[str], goal: Iterable[str]) -> list[str]:
        """The stations of the cheapest way from `origin` to `goal` where it starts, changes line, and ends (none when
        no line joins them)."""
        ends, parents = set(goal), {}
        found = self._distances(origin, parents)
        reached = [
            (cost, state) for state, cost in found.items() if self.lines[state[0]].stops[state[1]].station in ends
        ]
        if not reached:
            return []
        state = min(reached)[1]
        way = [state]
        while state in parents:
            state = parents[state]
            way.append(state)
        way.reverse()
        names = [self.lines[number].stops[position].station for number, position in way]
        # A change is two states of one station; the stations along a line are not waypoints.
        return list(
            dict.fromkeys(
                name
                for i, name in enumerate(names)
                if i in (0, len(names) - 1) or (name == names[i + 1] and way[i][0] != way[i + 1][0])
            )
        )

    def pages_between(self, origin: Iterable[str], destination: Iterable[str]) -> set[Page]:
        """The pages of the ways from the stations of `origin` to those of `destination`: those that cost at most
        `SLACK` more than the cheapest, each station in the direction of the way, changes between lines included."""
        goals = set(destination)
        forward, backward = self._distances(origin), self._distances(goals)
        best = min(
            (
                cost
                for (number, position), cost in forward.items()
                if self.lines[number].stops[position].station in goals
            ),
            default=None,
        )
        if best is None:
            return set()
        pages: set[Page] = set()
        for (number, position), cost in forward.items():
            for step in (-1, 1):
                target = self._next(number, position, step)
                left = backward.get((number, target))
                if target is not None and left is not None and cost + 1 + left <= best + SLACK:
                    pages |= self._ride(number, position, step, target)
        return pages

    def _ride(self, number: int, position: int, step: int, after: int) -> set[Page]:
        """The pages for a ride from a stop to the next one: the two stops', in the direction of the ride; where the
        next one has none (the way ends there), the other direction's of the stops before it, for the estimate."""
        stops = self.lines[number].stops
        found: set[Page] = set()
        for stop in (stops[position], stops[after]):
            digit = stop.down if step > 0 else stop.up
            if digit:
                found.add(Page(stop.code, digit))
        if not (stops[after].down if step > 0 else stops[after].up):
            for back in range(END_STATIONS + 1):
                index = after - step * back
                if 0 <= index < len(stops):
                    stop = stops[index]
                    digit = stop.up if step > 0 else stop.down
                    if digit:
                        found.add(Page(stop.code, digit))
        return found


# ── What is on disk, and the sites ────────────────────────────────────────────────────────────────────────────────────
class _Store:
    """The pages of a company kept on disk, one file each, and in memory (shared by all the entries of the company)."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.pages: dict[Page, PageData] = {}
        self.blocked_until = 0.0
        self.loaded = False

    def _file(self, page: Page) -> Path:
        return self.folder / f"{page.code}_{page.direction}.json"

    def load(self) -> None:
        if self.loaded:
            return
        for file in sorted(self.folder.glob("*_*.json")) if self.folder.is_dir() else ():
            code, _, direction = file.stem.rpartition("_")
            data = _read_json(file)
            try:
                self.pages[Page(code, direction)] = PageData(
                    float(data["at"]), str(data.get("revision") or ""), list(data["rows"])
                )
            except (KeyError, TypeError, ValueError):
                _LOGGER.debug("Ignoring the damaged page file %s", file.name)
        self.blocked_until = float(_read_json(self.folder / "state.json").get("blocked_until") or 0)
        self.loaded = True

    def write(self, page: Page, data: PageData) -> None:
        _write_json(self._file(page), {"at": data.at, "revision": data.revision, "rows": data.rows})

    def block(self, until: float) -> None:
        self.blocked_until = until
        _write_json(self.folder / "state.json", {"blocked_until": until})

    def usable(self, now: float) -> dict[Page, PageData]:
        """The pages still good: not older than `PAGE_MAX_AGE`, nor read before a newer revision of the timetable
        came out (`REVISION_GRACE`)."""
        fresh = {p: d for p, d in self.pages.items() if now - d.at < PAGE_MAX_AGE.total_seconds()}
        newest = max((d.revision for d in fresh.values()), default="")
        since = min((d.at for d in fresh.values() if d.revision == newest), default=0) - REVISION_GRACE.total_seconds()
        return {p: d for p, d in fresh.items() if not d.revision or d.revision == newest or d.at >= since}


_STORES: dict[Path, _Store] = {}


@dataclass(slots=True)
class _Site:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last: float = float("-inf")


_SITES: dict[str, _Site] = {}
# The fallback zips looked at, by path: the versions of its two files and what was found (its description, or None
# when it is not usable), so that the log tells a problem once and not at each update.
_FALLBACKS: dict[Path, tuple[tuple[tuple[float, int], tuple[float, int]], dict[str, Any] | None]] = {}
# The pages that failed, by store and page: when (clock time).
_FAILED: dict[tuple[Path, Page], float] = {}


def _retry_after(value: str | None) -> float:
    """What the header `Retry-After` asks for, in seconds (a number, or a date); 0 when it says nothing usable."""
    if not value:
        return 0
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        return max(0.0, parsedate_to_datetime(value).timestamp() - _wall())
    except (TypeError, ValueError):
        return 0


class StationPagesProvider(JapanProvider):
    """A company's network read from its timetable pages (see the module's text); a subclass fills in the company."""

    journeys = True
    api_key_mode = "optional"
    # The site the pages are on, and the seconds between two requests to it.
    host: ClassVar[str]
    request_interval: ClassVar[float] = 2.0
    stations: ClassVar[tuple[PageStation, ...]]
    page_lines: ClassVar[tuple[PageLine, ...]]
    # Stations that are a change of lines with another station, and the lines that run in a circle (see `LineMap`).
    transfers: ClassVar[Mapping[str, str]] = {}
    loops: ClassVar[Collection[str]] = ()
    # The credit of the entities (what the company's pages are, and that this is not the company).
    credit: ClassVar[str] = ""
    # The kind of vehicle of its lines (GTFS route type): trains, or (the subways) metro.
    route_type: ClassVar[int] = ROUTE_TRAIN
    # The days (month, day) the company runs its holiday timetable every year besides the national holidays.
    extra_holidays: ClassVar[tuple[tuple[int, int], ...]] = ()
    # The way the company's trains are put together from its pages: bumped whenever it changes, so that the zip is made
    # again from the pages kept, even when none of them changed.
    build_version: ClassVar[int] = 0
    _MAPS: ClassVar[dict[type, LineMap]] = {}

    def __init__(self, session: aiohttp.ClientSession, api_key: str | None = None, **kwargs: Any) -> None:
        super().__init__(session, api_key, **kwargs)
        # The pages of the journey planned (`journey_scope`): the followed stations' are `_followed`'s.
        self._journey_pages: frozenset[Page] = frozenset()
        self._warned_until = 0.0
        # Whether the pages of the whole network are read, besides the needed ones (set by the entries' option).
        self.whole_network = False
        # Which zip the timetable was read from last (see `timetable_source`), and the fallback's description.
        self._source = "pages"
        self._fallback_meta: dict[str, Any] = {}
        self._costs: tuple[frozenset[str], dict[str, int]] = (frozenset(), {})

    @property
    def attribution(self) -> str:
        return self.credit or super().attribution

    @property
    def timetable_source(self) -> str:
        """Where the timetable in use comes from: `pages` (read here) or `fallback` (the zip made on a PC)."""
        return self._source

    @property
    def fallback_details(self) -> dict[str, Any]:
        """When the fallback zip is in use, when it was made (ISO time) and the newest revision of its pages."""
        if self._source != "fallback":
            return {}
        built = float(self._fallback_meta.get("built") or 0)
        return {
            "built": datetime.fromtimestamp(built).isoformat(timespec="minutes") if built else None,
            "revision": str(self._fallback_meta.get("revision") or ""),
        }

    # ── What the company's subclass says ───────────────────────────────────────────────────────────────────────────
    @abstractmethod
    def page_url(self, page: Page) -> str:
        """The address of a page."""

    @abstractmethod
    def parse_page(self, text: str) -> tuple[str, list[list[Any]]] | None:
        """The revision (an ISO date, or empty) and the rows of a page as JSON data; None when the page is not one
        that can be read (an error page, a layout that changed): nothing is guessed."""

    def page_revision(self, page: Page, revision: str) -> str:
        """The revision kept with a page (what the reader found in it, unless the company says it elsewhere)."""
        return revision

    def lines_for(self, trips: Iterable[PageTrip]) -> Iterable[PageLine]:
        """The lines of the zip: the company's, and those its trains need that the map does not have."""
        return self.page_lines

    @abstractmethod
    def assemble(self, pages: Mapping[Page, PageData]) -> list[PageTrip]:
        """The trains the pages show, each with the stations it was seen at (the departures at the pages' stations,
        joined across the pages that show the same train)."""

    # ── The map ────────────────────────────────────────────────────────────────────────────────────────────────────
    @property
    def line_map(self) -> LineMap:
        cls = type(self)
        if cls not in self._MAPS:
            self._MAPS[cls] = LineMap(cls.page_lines, cls.transfers, cls.loops)
        return self._MAPS[cls]

    def station_points(self) -> dict[str, tuple[float | None, float | None, frozenset[str]]]:
        """For each station its place and its names (every language), as the journeys find stations by them."""
        return {
            s.id: (s.latitude, s.longitude, frozenset(n for n in (s.name, s.en, s.kana) if n)) for s in self.stations
        }

    def journey_scope(self, origin: Collection[str], destination: Collection[str], gateways: Collection[str]) -> None:
        """Both ends here: the ways between them (else, if no line joins them, the ways to and from the gateways);
        one end here: the ways between it and the gateways, where a journey may change to another company."""
        where, goal = self.line_map, set(destination)
        if origin and destination:
            pages = where.pages_between(origin, goal) or (
                where.pages_between(origin, gateways) | where.pages_between(gateways, goal)
            )
        elif origin:
            pages = where.pages_between(origin, gateways)
        elif destination:
            pages = where.pages_between(gateways, goal)
        else:
            pages = set()
        self._journey_pages = frozenset(pages)

    def _needed(self) -> set[Page]:
        return self.line_map.pages_of(self._followed) | set(self._journey_pages)

    # ── The pages of the whole network ─────────────────────────────────────────────────────────────────────────────
    def _network_pages(self, usable: Mapping[Page, PageData]) -> set[Page]:
        """Every page of the company's network that can be known (the map's, or what the indexes read show)."""
        return self.line_map.pages_of(station.id for station in self.stations)

    def _station_of(self, page: Page) -> str:
        info = self.line_map.info.get(page)
        return info.station if info else page.code

    def _rank(self, page: Page) -> int:
        """The order of the kinds of page of the network (the lowest first)."""
        return 0

    def _network_todo(self, store: _Store, now: float) -> list[Page]:
        """The pages of the network to read now, in order: those with no usable version (the indexes first, then the
        stations nearest to the followed ones), else, none being left to read, the old ones, the oldest first. The
        needed pages are not of the network, and a page that failed lately waits."""
        if not self.whole_network or store.blocked_until > now:
            return []
        usable = store.usable(now)
        pages = [p for p in self._network_pages(usable) - self._needed() if self._may_retry(store, p)]
        if self._costs[0] != self._followed:
            self._costs = (self._followed, self.line_map.reach(self._followed))
        costs, far = self._costs[1], 1 << 20
        missing = [p for p in pages if p not in usable]
        if missing:
            return sorted(missing, key=lambda p: (self._rank(p), costs.get(self._station_of(p), far), p))
        old = [p for p in pages if now - usable[p].at >= PAGE_TTL.total_seconds()]
        return sorted(old, key=lambda p: (usable[p].at, p))

    # ── Reading the pages ──────────────────────────────────────────────────────────────────────────────────────────
    def _store(self) -> _Store:
        base = self.cache_dir or Path(".")
        folder = self._paths()[0].with_suffix(".pages")
        return _STORES.setdefault(base / folder.name, _Store(base / folder.name))

    def _unread(self, store: _Store, now: float) -> list[Page]:
        """The needed pages with no usable version, but those that failed lately; none while the site refuses."""
        if store.blocked_until > now:
            return []
        usable = store.usable(now)
        return sorted(page for page in self._needed() if page not in usable and self._may_retry(store, page))

    @staticmethod
    def _may_retry(store: _Store, page: Page) -> bool:
        """Whether a page did not fail lately (a failed one is asked for again after `RETRY_FAILED` seconds)."""
        return _clock() - _FAILED.get((store.folder, page), -RETRY_FAILED) >= RETRY_FAILED

    def _renewable(self, store: _Store, now: float) -> list[Page]:
        """The needed pages usable but older than `PAGE_TTL`, the oldest first, at most `RENEW_PER_SYNC`."""
        if store.blocked_until > now:
            return []
        usable = store.usable(now)
        old = sorted(
            (
                page
                for page in self._needed()
                if page in usable and now - usable[page].at >= PAGE_TTL.total_seconds() and self._may_retry(store, page)
            ),
            key=lambda page: usable[page].at,
        )
        return old[:RENEW_PER_SYNC]

    async def read_pages(self) -> None:
        """Read the pages the journey or the stations need and that are not read yet (an error when it could not)."""
        path, meta_path = self._paths()
        async with _LOCKS.setdefault(path, asyncio.Lock()):
            try:
                await self._download(path, meta_path, {})
            except ProviderError as err:
                # A fallback zip is a timetable all the same: the journey can be made while the site refuses.
                if await self._executor(self._fallback) is None:
                    raise
                self._warn(err, self._store())

    async def _load_static_locked(self, *, refresh: bool) -> GtfsStatic:
        path, meta_path = self._paths()
        meta = await self._executor(_read_json, meta_path)
        store = self._store()
        await self._executor(store.load)
        now = _wall()
        problem: ProviderError | None = None
        built = (
            bool(await self._executor(path.exists))
            and meta.get("url") == self.feed.gtfs_url
            and meta.get("build", 0) == self.build_version
        )
        if (
            not built
            or self._unread(store, now)
            or (refresh and self._renewable(store, now))
            or self._network_todo(store, now)
            or meta.get("signature") != self._signature(store, now)
        ):
            try:
                await self._download(path, meta_path, meta, renew=refresh)
            except ProviderError as err:
                problem = err
        fallback = await self._executor(self._fallback)
        own = await self._executor(path.exists)
        if fallback is not None and not (own and self._complete(store, _wall())):
            if problem is not None:
                self._warn(problem, store)
            self._source, self._fallback_meta = "fallback", fallback
            return await self._read_static(self._fallback_paths()[0])
        self._source, self._fallback_meta = "pages", {}
        if problem is not None:
            if not own:
                raise problem
            self._warn(problem, store)
        return await super()._load_static_locked(refresh=False)

    def _complete(self, store: _Store, now: float) -> bool:
        """Whether the pages read give the timetable: every needed page is usable and, with the whole network read, at
        most `FALLBACK_MISSING_SHARE` of the network's pages are not."""
        usable = store.usable(now)
        if any(page not in usable for page in self._needed()):
            return False
        if self.whole_network:
            network = self._network_pages(usable)
            return sum(page not in usable for page in network) <= FALLBACK_MISSING_SHARE * len(network)
        return True

    def _fallback_paths(self) -> tuple[Path, Path]:
        """The fallback zip and its description, next to the zip made here."""
        path = self._paths()[0]
        return path.with_name(f"{path.stem}.fallback.zip"), path.with_name(f"{path.stem}.fallback.json")

    def _fallback(self) -> dict[str, Any] | None:
        """The description of the fallback zip when there is a usable one: a GTFS zip made for this feed's address.
        One that is not is left alone and told once. One built another way (`build_version`) is used all the same, being
        better than nothing. Blocking: run in the executor; nothing is ever written."""
        path, meta_path = self._fallback_paths()
        try:
            zip_version = _file_version(path)
        except OSError:
            return None
        try:
            meta_version = _file_version(meta_path)
        except OSError:
            meta_version = (0.0, 0)
        versions = (zip_version, meta_version)
        known = _FALLBACKS.get(path)
        if known is not None and known[0] == versions:
            return known[1]
        meta = _read_json(meta_path)
        found: dict[str, Any] | None = meta
        if meta.get("url") != self.feed.gtfs_url or not _is_timetable(path):
            _LOGGER.warning(
                "%s: the fallback zip %s is not a timetable of this network, it is ignored",
                self.network_name,
                path.name,
            )
            found = None
        elif meta.get("build", 0) != self.build_version:
            _LOGGER.debug("%s: the fallback zip was made another way than this version does", self.network_name)
        _FALLBACKS[path] = (versions, found)
        return found

    def _warn(self, err: ProviderError, store: _Store) -> None:
        """What could not be read, said once while the site is refusing (the log is not for each update)."""
        if store.blocked_until <= self._warned_until:
            _LOGGER.debug("%s", err)
            return
        self._warned_until = store.blocked_until
        _LOGGER.warning("%s", err)

    async def _download(
        self, path: Path, meta_path: Path, meta: dict[str, Any], *, renew: bool = False
    ) -> None:  # replaces the download of the GTFS zip: the pages are read, and the zip made from them
        store = self._store()
        await self._executor(store.load)
        problem: ProviderError | None = None
        try:
            await self._read(store, renew)
        except ProviderError as err:
            problem = err
        now = _wall()
        signature = self._signature(store, now)
        meta = await self._executor(_read_json, meta_path)
        # The zip is made again only when a page changed, or the way it is made (its time stamp, for the journeys,
        # tells a new file).
        if (
            meta.get("url") != self.feed.gtfs_url
            or meta.get("build", 0) != self.build_version
            or not await self._executor(path.exists)
            or (meta.get("signature") != signature and self._rebuild_due(store, meta, now))
        ):
            await self._executor(self._write_zip, path, store, now)
            meta = {"signature": signature, "built": now, "month": self._month_of(now), "build": self.build_version}
        await self._executor(_write_json, meta_path, {**meta, "url": self.feed.gtfs_url, "fetched": now})
        usable = store.usable(now)
        missing = [page for page in sorted(self._needed()) if page not in usable]
        if problem is None and missing:
            problem = (
                ProviderRateLimitError(self._blocked_message(store))
                if store.blocked_until > now
                else ProviderError(f"{self.network_name}: {len(missing)} timetable pages could not be read")
            )
        if problem is not None:
            raise problem

    def _rebuild_due(self, store: _Store, meta: dict[str, Any], now: float) -> bool:
        """Whether the zip, out of date, is made again now: always, but while the whole network is read, when only
        pages of the network changed: then every `NETWORK_REBUILD_EVERY` (a page that is needed, or a new month, makes
        it at once)."""
        built = float(meta.get("built") or 0)
        if not self.whole_network or now - built >= NETWORK_REBUILD_EVERY.total_seconds():
            return True
        usable = store.usable(now)
        return meta.get("month") != self._month_of(now) or any(
            page in usable and usable[page].at > built for page in self._needed()
        )

    @staticmethod
    def _month_of(now: float) -> int:
        return datetime.fromtimestamp(now).date().toordinal() // REBUILD_AFTER.days

    def _signature(self, store: _Store, now: float) -> str:
        """What the zip is made from: the pages usable (each with its time of reading), the month of its calendar."""
        usable = store.usable(now)
        month = self._month_of(now)
        parts = [[p.code, p.direction, d.at, d.revision] for p, d in sorted(usable.items())]
        return hashlib.sha256(json.dumps([BUILD_VERSION, month, parts]).encode()).hexdigest()

    async def _read(self, store: _Store, renew: bool) -> None:
        """Read the pages that are missing, and with `renew` a few of those that are old, one at a time. What a page
        read shows can make other pages needed (a company's index of its pages): the pages needed are asked again
        until nothing is left to read. Then, with the whole network read, some of its pages (`_read_network`)."""
        failures, tried = 0, set[Page]()
        while True:
            now = _wall()
            todo = [
                page
                for page in self._unread(store, now) + (self._renewable(store, now) if renew and not tried else [])
                if page not in tried
            ]
            if not todo:
                break
            tried.update(todo)
            for page in todo:
                if await self._read_one(store, page):
                    failures = 0
                    continue
                failures += 1
                if failures >= MAX_FAILURES:
                    raise ProviderError(f"{self.network_name}: reading stopped after {failures} pages failed")
        await self._read_network(store, tried)

    async def _read_network(self, store: _Store, tried: set[Page]) -> None:
        """The pages of the whole network (when asked for): at most `NETWORK_PAGES_PER_SYNC`, asked again after each
        batch since an index read shows more pages. A page not read is no error: the next reading goes on."""
        budget, failures = NETWORK_PAGES_PER_SYNC, 0
        while budget > 0:
            todo = [page for page in self._network_todo(store, _wall()) if page not in tried][:budget]
            if not todo:
                return
            for page in todo:
                tried.add(page)
                budget -= 1
                if await self._read_one(store, page):
                    failures = 0
                    continue
                failures += 1
                if failures >= MAX_FAILURES:
                    return

    async def _read_one(self, store: _Store, page: Page) -> bool:
        """Read a page: whether it could be (a refusal of the site is raised; a page that failed is told and is not
        asked for again for `RETRY_FAILED` seconds)."""
        try:
            await self._read_page(store, page)
        except ProviderRateLimitError:
            raise
        except ProviderError as err:
            _FAILED[store.folder, page] = _clock()
            _LOGGER.warning("%s", err)
            return False
        _FAILED.pop((store.folder, page), None)
        return True

    async def _read_page(self, store: _Store, page: Page) -> None:
        text = await self._fetch(store, self.page_url(page))
        try:
            parsed = self.parse_page(text)
        except (ValueError, IndexError, KeyError, TypeError):
            parsed = None
        if parsed is None or not parsed[1]:
            kept = "keeping the last version" if page in store.pages else "no earlier version"
            raise ProviderError(f"{self.network_name}: the page {page.code}/{page.direction} cannot be read ({kept})")
        revision, rows = parsed
        data = PageData(_wall(), self.page_revision(page, revision), rows)
        await self._executor(store.write, page, data)
        store.pages[page] = data

    async def _fetch(self, store: _Store, url: str) -> str:
        """The text of a page: alone on the site, `request_interval` after its last request; a refusal blocks it."""
        site = _SITES.setdefault(self.host, _Site())
        async with site.lock:
            if store.blocked_until > _wall():
                raise ProviderRateLimitError(self._blocked_message(store))
            wait = site.last + self.request_interval - _clock()
            if wait > 0:
                await _sleep(wait)
            try:
                async with self._session.get(
                    url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"}, timeout=PAGE_TIMEOUT
                ) as resp:
                    site.last = _clock()
                    if resp.status in (403, 429):
                        await self._refused(store, resp)
                    if resp.status >= 400:
                        error = PageGone if resp.status in (404, 410) else ProviderError
                        raise error(f"{self.network_name}: {self.host} answered HTTP {resp.status}")
                    return await resp.text(encoding="utf-8", errors="replace")
            except TimeoutError as err:
                raise ProviderError(f"{self.network_name}: timeout while reading from {self.host}") from err
            except aiohttp.ClientError as err:
                raise ProviderError(f"{self.network_name}: cannot read from {self.host}: {err}") from err
            finally:
                site.last = _clock()

    async def _refused(self, store: _Store, resp: aiohttp.ClientResponse) -> None:
        """The site refused (403, 429): no more request to it for a day, or as long as `Retry-After` asks."""
        wait = max(BLOCK_TIME.total_seconds(), _retry_after(resp.headers.get("Retry-After")))
        await self._executor(store.block, _wall() + wait)
        message = (
            f"{self.network_name}: {self.host} answered HTTP {resp.status}. No page is read from it for "
            f"{round(wait / 3600)} hours; the timetable stays as it was last read. Nothing works around the refusal."
        )
        _LOGGER.error("%s", message)
        raise ProviderRateLimitError(message)

    def _blocked_message(self, store: _Store) -> str:
        until = datetime.fromtimestamp(store.blocked_until).isoformat(timespec="minutes")
        return f"{self.network_name}: {self.host} refused the requests, none is sent before {until}"

    # ── The zip made from the pages ────────────────────────────────────────────────────────────────────────────────
    def make_zip(self, pages: Mapping[Page, PageData], now: float) -> bytes:
        """The GTFS zip these pages make, with a calendar from the day of `now` (also what the PC script makes)."""
        trips = self.assemble(pages)
        day = datetime.fromtimestamp(now).date()
        return build_zip(
            self.feed, self.stations, self.lines_for(trips), trips, day, self.extra_holidays, self.route_type
        )

    def _write_zip(self, path: Path, store: _Store, now: float) -> None:
        data = self.make_zip(store.usable(now), now)
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".part")
        partial.write_bytes(data)
        partial.replace(path)

    async def departures(self, stops: list[Stop]) -> dict[str, list[Departure]]:
        # The pages of a stop followed since the last reading are read first (nothing is, when they all are).
        self._followed |= frozenset(s.id for s in stops)
        await self._load_static()
        return await super().departures(stops)
