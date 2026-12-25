"""Journeys from one station to another with changes, over one or several GTFS networks (no Home Assistant object).

The Connection Scan Algorithm (Dibbelt, Pajor, Strasser, Wagner): the timetable is a list of connections (a train
from one stop to the next one), sorted by departure time, scanned once from the wanted start. Every stop keeps its
earliest arrival for each number of trains used, so that the journey with the fewest changes among the ones that
arrive about the same time is not lost to a faster one with more of them.

- A connection is a train going from one called stop to the next, whatever the stops it passes without calling
  (express trains): a direct train is one run of the scan, never two legs.
- Stops are numbered over all the networks given (their identifiers are the network's key and the stop's id, so that
  two networks using the same stop id or trip id never meet). A change at a stop takes `MIN_CHANGE`; a walk to another
  stop (any network) `WALK_BASE` seconds plus the distance, to stops within `WALK_RADIUS` or, for the same name,
  `SAME_NAME_RADIUS`. Two walks never follow each other, and a walk at the start leaves the stops of the chosen
  station for other stops, as one at the end reaches them from other stops.
- A train that goes on from one network to another (a Shinkansen published by two companies, each for its own rails)
  is two runs with the same train number and a name in common in their headsigns (the type of train left aside, so
  that a Sonic 2 is no Nozomi 2; a run with no such word is joined on the number alone): the first one ends at a
  stop, the second begins at a stop of the same name within `SAME_NAME_RADIUS`, at most `JOIN_WINDOW` after. Going
  from the one to the other is staying in the train: no walk, no `MIN_CHANGE`, no change counted, and one leg for
  both (see `Leg.runs`). The second run is boarded only when
  the first has arrived by its departure (a delay that passes it breaks the join: the train is not waited for).
- The journey kept is the one whose arrival plus `CHANGE_PENALTY` for each change is the lowest, then the latest
  departure that still arrives as soon and with as few trains. The next ones are searched from just after it.
- Real time (GTFS-RT trip updates) is applied to the runs it concerns before the scan: delays can break a change, and a
  cancelled run or a skipped stop is no longer there.
- The days are built from stop_times.txt once (in the executor: `Network.prepare`) and kept as compact columns for
  yesterday, today and tomorrow of each network; they are built again when the zip changes.
"""

from __future__ import annotations

import threading
from array import array
from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta, tzinfo
from itertools import islice, pairwise
from math import cos, hypot, radians
from typing import TYPE_CHECKING

from .providers.base import Line, fold
from .providers.gtfs import HORIZON, LOOKAHEAD
from .providers.gtfs_rt import TRIP_CANCELED, Correction, TripUpdate

if TYPE_CHECKING:
    from .providers.gtfs import GtfsStatic

# A walk from a stop to another: this many seconds (finding the way, the gates) plus the distance at this speed.
WALK_BASE = 120
WALK_SPEED = 1.0
# Stops this far apart (metres, as the crow flies) are a walk away; stops of the same name, this far.
WALK_RADIUS = 400
SAME_NAME_RADIUS = 800
# A run that ends and a run of another network with the same train number that begins at a stop of the same name nearby
# are one train when the second leaves at most this many seconds after the first has arrived.
JOIN_WINDOW = 600
# The words of a headsign that are the type of a train, not its name (folded, as `fold` writes them).
TRAIN_KINDS = tuple(
    fold(kind)
    for kind in (
        *("新幹線", "特急", "急行", "快速", "普通"),
        *("shinkansen", "limited", "express", "rapid", "local", "special"),
    )
)
# Seconds needed to change trains at the same stop.
MIN_CHANGE = 60
# A change is worth this many seconds of arrival: a simpler journey is preferred unless it arrives much later.
CHANGE_PENALTY = 300
# Trains of a journey, at most (so four changes).
MAX_TRAINS = 5
# A journey lasts this long at most (seconds).
MAX_DURATION = 6 * 3600
# What the refined search may repeat to find a later departure for the same arrival.
MAX_REFINEMENTS = 12
# Searches for a journey, per journey wanted, that may find one too long.
MAX_SKIPPED = 4

# Flags of a connection: boarding allowed at its first stop, alighting allowed at its last one, and whether the
# departure and the arrival come from real time.
BOARD, ALIGHT, LIVE_DEPARTURE, LIVE_ARRIVAL = 1, 2, 4, 8
KIND_TRAIN, KIND_WALK = "train", "walk"
# A connection: (departure, arrival, from stop, to stop, run, position of the first call in its trip, position of the
# second, flags); times are seconds since the epoch, stops and runs are numbers over all the networks.
type Connection = tuple[int, int, int, int, int, int, int, int]
# A run that ends: (its last stop, the (run, first stop) of those the same train goes on as); stops and runs are
# numbers over all the networks.
type Join = tuple[int, tuple[tuple[int, int], ...]]


@dataclass(frozen=True, slots=True)
class Leg:
    """A train ridden from one stop to another, or a walk."""

    kind: str
    origin: str
    destination: str
    departure: datetime
    arrival: datetime
    network: str = ""
    line_id: str = ""
    line: Line | None = None
    direction: str = ""
    train_number: str | None = None
    trip_id: str = ""
    # The timetable's departure, when real time moved it.
    scheduled: datetime | None = None
    realtime: bool = False
    # A train that goes on from one network to another is one leg from where it starts to where it ends, with the
    # direction of the last run; the network, the line and the departure are the first run's. Its runs, one for each
    # network (as legs of their own), are here; a leg of a single run has none.
    runs: tuple[Leg, ...] = ()

    @property
    def parts(self) -> tuple[Leg, ...]:
        """The runs of the train, one for each network it rides."""
        return self.runs or (self,)

    @property
    def delay(self) -> int | None:
        """Minutes behind (positive) or ahead of (negative) the timetable, when it is known."""
        if self.scheduled is None:
            return None
        return round((self.departure - self.scheduled).total_seconds() / 60)


@dataclass(frozen=True, slots=True)
class Journey:
    """The legs of a journey, from the first departure to the last arrival."""

    legs: tuple[Leg, ...]

    @property
    def departure(self) -> datetime:
        return self.legs[0].departure

    @property
    def arrival(self) -> datetime:
        return self.legs[-1].arrival

    @property
    def trains(self) -> tuple[Leg, ...]:
        return tuple(leg for leg in self.legs if leg.kind == KIND_TRAIN)

    @property
    def changes(self) -> int:
        return len(self.trains) - 1

    @property
    def minutes(self) -> int:
        return round((self.arrival - self.departure).total_seconds() / 60)


@dataclass(frozen=True, slots=True)
class Station:
    """The stops of the same name close to each other (the platforms, the lines, even the companies of a station)."""

    name: str
    # (network key, stop id) of each stop.
    stops: tuple[tuple[str, str], ...]
    networks: tuple[str, ...]
    lines: tuple[str, ...]
    # The names the station is found by: the folded ones in every language of its stops.
    search: str


@dataclass(frozen=True, slots=True)
class Place:
    """The station chosen as the start or the end of a journey: its name and its stops (network key, stop id)."""

    name: str
    stops: tuple[tuple[str, str], ...]


class _Template:
    """The calls of a trip, as columns: stop (the network's own number), arrival and departure (seconds from the
    service day's start), stop sequence, and the flags BOARD and ALIGHT of each call."""

    __slots__ = ("arrival", "departure", "flags", "sequence", "stops")

    def __init__(self) -> None:
        self.stops = array("i")
        self.arrival = array("i")
        self.departure = array("i")
        self.sequence = array("i")
        self.flags = array("B")


class _Day:
    """The connections of one service day, sorted by departure, as columns."""

    __slots__ = ("arrival", "base", "departure", "flags", "frm", "index", "position", "run", "to", "trip_ids")

    def __init__(self, base: int, trip_ids: list[str], rows: list[tuple[int, ...]]) -> None:
        self.base = base
        self.trip_ids = trip_ids
        self.index = {trip_id: run for run, trip_id in enumerate(trip_ids)}
        rows.sort()
        self.departure = array("q", (r[0] for r in rows))
        self.arrival = array("q", (r[1] for r in rows))
        self.frm = array("i", (r[2] for r in rows))
        self.to = array("i", (r[3] for r in rows))
        self.run = array("i", (r[4] for r in rows))
        self.position = array("i", (r[5] for r in rows))
        self.flags = array("B", (r[6] for r in rows))


class Network:
    """One GTFS network, its trips turned into columns (built once per zip) and its days into connections."""

    def __init__(self, key: str, name: str, static: GtfsStatic, zone: tzinfo, version: object) -> None:
        self.key = key
        self.name = name
        # Names and lines are read from it (it follows Home Assistant's language); the zip is the same for a version.
        self.static = static
        self.zone = zone
        self.version = version
        self.stop_ids: list[str] = []
        self.stop_index: dict[str, int] = {}
        # Latitude and longitude, and the folded names, of each stop (the network's own numbers).
        self.coords: list[tuple[float, float] | None] = []
        self.names: list[frozenset[str]] = []
        self.templates: dict[str, _Template] = {}
        # Train number -> the trips that have one (those a train of another network may go on as).
        self.numbered: dict[str, list[str]] = {}
        self.days: dict[date, _Day] = {}
        self._built = False
        self._lock = threading.Lock()

    def base(self, day: date) -> int:
        """Seconds since the epoch at the start of a service day (noon minus 12 h: midnight but on daylight saving
        days), from which the times of its trips count."""
        return int((datetime(day.year, day.month, day.day, 12, tzinfo=self.zone) - timedelta(hours=12)).timestamp())

    def prepare(self, days: Iterable[date]) -> None:
        """Read the timetable and build these days when they are not (blocking: reads the zip once per version)."""
        wanted = sorted(set(days))
        with self._lock:
            if not self._built:
                self._build_templates()
                self._built = True
            for day in wanted:
                if day not in self.days:
                    self.days[day] = self._build_day(day)
            for day in [d for d in self.days if d < wanted[0]]:
                del self.days[day]

    def _stop(self, stop_id: str) -> int:
        number = self.stop_index.get(stop_id)
        if number is None:
            number = self.stop_index[stop_id] = len(self.stop_ids)
            self.stop_ids.append(stop_id)
            name, lat, lon, _ = self.static.stops.get(stop_id, (stop_id, None, None, ""))
            self.coords.append((lat, lon) if lat is not None and lon is not None else None)
            self.names.append(frozenset(fold(n) for n in (name, *self.static.aliases.get(stop_id, ()))))
        return number

    def _build_templates(self) -> None:
        for trip_id, calls in self.static.stop_calls().items():
            if len(calls) < 2:
                continue
            template = _Template()
            last = 0
            for sequence, arrives, leaves, stop_id, board, alight in calls:
                # A broken timetable never goes back in time.
                arrival = max(arrives, last)
                last = max(leaves, arrival)
                template.stops.append(self._stop(stop_id))
                template.arrival.append(arrival)
                template.departure.append(last)
                template.sequence.append(sequence)
                template.flags.append((BOARD if board else 0) | (ALIGHT if alight else 0))
            self.templates[trip_id] = template
            if number := self.static.trips[trip_id][4]:
                self.numbered.setdefault(number, []).append(trip_id)

    def _build_day(self, day: date) -> _Day:
        base = self.base(day)
        trip_ids: list[str] = []
        rows: list[tuple[int, ...]] = []
        for trip_id, template in self.templates.items():
            if not self.static.runs(self.static.trips[trip_id][1], day):
                continue
            run = len(trip_ids)
            trip_ids.append(trip_id)
            stops, arrival, departure, flags = template.stops, template.arrival, template.departure, template.flags
            rows.extend(
                (
                    base + departure[i],
                    base + arrival[i + 1],
                    stops[i],
                    stops[i + 1],
                    run,
                    i,
                    (flags[i] & BOARD) | (flags[i + 1] & ALIGHT),
                )
                for i in range(len(stops) - 1)
            )
        return _Day(base, trip_ids, rows)


# What is shared by the journey entries: a network is built once per zip, whoever asks.
_NETWORKS: dict[str, Network] = {}
_LOCK = threading.Lock()


def forget(key: str) -> None:
    """Let go of a network nothing uses any more (the memory of its days and of the walks it is in)."""
    with _LOCK:
        _NETWORKS.pop(key, None)
        for walks in [w for w in _WALKS if any(name == key for name, _, _ in w)]:
            del _WALKS[walks]


def network_for(key: str, name: str, static: GtfsStatic, zone: tzinfo, version: object) -> Network:
    """The network built from this zip (kept until the zip changes), with the names of `static`."""
    with _LOCK:
        network = _NETWORKS.get(key)
        if network is None or network.version != version or network.zone != zone:
            network = _NETWORKS[key] = Network(key, name, static, zone, version)
        network.static = static
        network.name = name
        return network


# ── Walks ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _metres(a: tuple[float, float], b: tuple[float, float]) -> float:
    """The distance between two points (latitude, longitude), as the crow flies."""
    return 111_195 * hypot(b[0] - a[0], (b[1] - a[1]) * cos(radians((a[0] + b[0]) / 2)))


def _train_names(headsign: str) -> frozenset[str]:
    """The words of a headsign that can name a train ("Shinkansen Sakura Shin-Ōsaka", "新幹線さくら 新大阪"): folded,
    without the type of train, before or as a word of its own, nor the numbers."""
    names = set()
    for written in fold(headsign).split():
        word = written
        for kind in TRAIN_KINDS:
            word = word.removeprefix(kind)
        if word and not word.isdigit() and word not in TRAIN_KINDS:
            names.add(word)
    return frozenset(names)


def _near(points: Sequence[tuple[float, float] | None], radius: float) -> Iterable[tuple[int, int, float]]:
    """The pairs (a, b, metres) of points at most `radius` apart, found with a grid (no pass over all the pairs)."""
    placed = [p for p in points if p is not None]
    if not placed:
        return
    # Longitudes shrink with latitude: the grid is a little coarser than the radius so that no pair is missed.
    scale = cos(radians(sum(p[0] for p in placed) / len(placed)))
    cell = radius * 1.4
    grid: dict[tuple[int, int], list[int]] = {}
    for number, point in enumerate(points):
        if point is not None:
            x, y = int(point[1] * 111_195 * scale // cell), int(point[0] * 111_195 // cell)
            grid.setdefault((x, y), []).append(number)
    for (x, y), members in grid.items():
        for a in members:
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for b in grid.get((x + dx, y + dy), ()):
                        point_a, point_b = points[a], points[b]
                        if b > a and point_a is not None and point_b is not None:
                            distance = _metres(point_a, point_b)
                            if distance <= radius:
                                yield a, b, distance


def _footpaths(networks: Sequence[Network]) -> dict[int, list[tuple[int, int]]]:
    """For each stop (numbered over the networks), the stops one can walk to and the seconds it takes."""
    points: list[tuple[float, float] | None] = []
    names: list[frozenset[str]] = []
    for network in networks:
        points.extend(network.coords)
        names.extend(network.names)
    walks: dict[int, list[tuple[int, int]]] = {}
    for a, b, distance in _near(points, SAME_NAME_RADIUS):
        if distance <= WALK_RADIUS or names[a] & names[b]:
            seconds = int(WALK_BASE + distance / WALK_SPEED)
            walks.setdefault(a, []).append((b, seconds))
            walks.setdefault(b, []).append((a, seconds))
    return walks


def gateways(
    own: Mapping[str, tuple[float | None, float | None, Iterable[str]]], others: Sequence[GtfsStatic]
) -> set[str]:
    """The stops of a network (id -> latitude, longitude, names) that the engine can walk to from a stop of the other
    timetables: within `WALK_RADIUS`, or of the same name within `SAME_NAME_RADIUS` (where a journey may change)."""
    ids = list(own)
    points: list[tuple[float, float] | None] = []
    names: list[frozenset[str]] = []
    for lat, lon, labels in own.values():
        points.append((lat, lon) if lat is not None and lon is not None else None)
        names.append(frozenset(fold(label) for label in labels))
    for static in others:
        for stop_id, (name, lat, lon, _) in static.stops.items():
            if stop_id in static.stop_routes:
                points.append((lat, lon) if lat is not None and lon is not None else None)
                names.append(frozenset(fold(n) for n in (name, *static.aliases.get(stop_id, ()))))
    found: set[str] = set()
    for a, b, distance in _near(points, SAME_NAME_RADIUS):
        # `a` comes before `b`: it is a stop of the network when the other one is not.
        if a < len(ids) <= b and (distance <= WALK_RADIUS or names[a] & names[b]):
            found.add(ids[a])
    return found


_WALKS: dict[tuple[tuple[str, object, int], ...], dict[int, list[tuple[int, int]]]] = {}


def _walks(networks: Sequence[Network]) -> dict[int, list[tuple[int, int]]]:
    key = tuple((n.key, n.version, len(n.stop_ids)) for n in networks)
    with _LOCK:
        walks = _WALKS.get(key)
    if walks is None:
        walks = _footpaths(networks)
        with _LOCK:
            # Only the latest few combinations of networks are kept.
            while len(_WALKS) >= 4:
                _WALKS.pop(next(iter(_WALKS)))
            _WALKS[key] = walks
    return walks


# ── Stations ──────────────────────────────────────────────────────────────────────────────────────────────────────
def station_groups(statics: Sequence[tuple[str, GtfsStatic]]) -> list[Station]:
    """The stations of the networks (key, timetable): the stops of the same name, whatever their company, within
    `SAME_NAME_RADIUS` of each other, are one station. A stop is alone when its place is unknown."""
    stops: list[tuple[str, str, str, frozenset[str], tuple[float, float] | None]] = []
    for key, static in statics:
        for stop_id, (name, lat, lon, _) in static.stops.items():
            if stop_id in static.stop_routes:
                names = frozenset(fold(n) for n in (name, *static.aliases.get(stop_id, ())))
                stops.append((key, stop_id, name, names, (lat, lon) if lat is not None and lon is not None else None))
    parent = list(range(len(stops)))

    def root(number: int) -> int:
        while parent[number] != number:
            parent[number] = parent[parent[number]]
            number = parent[number]
        return number

    for a, b, _ in _near([s[4] for s in stops], SAME_NAME_RADIUS):
        if stops[a][3] & stops[b][3]:
            parent[root(a)] = root(b)
    groups: dict[int, list[int]] = {}
    for number in range(len(stops)):
        groups.setdefault(root(number), []).append(number)
    by_key = dict(statics)
    stations = []
    for members in groups.values():
        shown = sorted(stops[m][2] for m in members)
        lines = set()
        for m in members:
            static = by_key[stops[m][0]]
            lines.update(
                static.lines[r].short_name for r in static.stop_routes.get(stops[m][1], ()) if r in static.lines
            )
        stations.append(
            Station(
                # The name most of its stops have.
                name=max(dict.fromkeys(shown), key=shown.count),
                stops=tuple(sorted((stops[m][0], stops[m][1]) for m in members)),
                networks=tuple(sorted({stops[m][0] for m in members})),
                lines=tuple(sorted(lines)),
                search=" ".join(sorted(set().union(*(stops[m][3] for m in members)))),
            )
        )
    return sorted(stations, key=lambda s: (fold(s.name), s.stops))


def search_stations(stations: Iterable[Station], query: str) -> list[Station]:
    """The stations whose name, in any language, holds every word of the query (case and accents ignored)."""
    words = fold(query).split()
    return [s for s in stations if words and all(w in s.search for w in words)]


# ── The scan ──────────────────────────────────────────────────────────────────────────────────────────────────────
class _Label:
    """The earliest arrival at a stop with a number of trains, and how it was reached (a chain back to the start)."""

    __slots__ = ("alight", "arrival", "board", "prev", "stop", "trains", "walk")

    def __init__(
        self,
        arrival: int,
        stop: int,
        trains: int,
        walk: bool,
        prev: _Label | None,
        board: Connection | None = None,
        alight: Connection | None = None,
    ) -> None:
        self.arrival = arrival
        self.stop = stop
        self.trains = trains
        self.walk = walk
        self.prev = prev
        self.board = board
        self.alight = alight


class _Scan:
    """Searches over the connections of a window: the journey to the destination for a start time."""

    def __init__(
        self,
        connections: list[Connection],
        walks: dict[int, list[tuple[int, int]]],
        origin: frozenset[int],
        destination: frozenset[int],
        joins: Mapping[int, Join] | None = None,
    ) -> None:
        self.connections = connections
        self.walks = walks
        self.joins = joins or {}
        self.origin = origin
        self.destination = destination

    def best(self, start: int, max_trains: int, limit: int) -> _Label | None:
        """The journey arriving by `limit` with at most `max_trains` trains whose arrival plus a penalty for each
        change is the lowest, leaving from the origin at `start` or later (None without one)."""
        walks, destination = self.walks, self.destination
        trains: dict[int, list[_Label | None]] = {}
        foot: dict[int, list[_Label | None]] = {}
        # run -> number of trains -> (label the run was boarded from, the connection boarded)
        riding: dict[int, dict[int, tuple[_Label, Connection]]] = {}
        # run -> number of trains -> (label of the run the train comes from, the stop it goes on at): the runs that a
        # train which has just ended goes on as
        pending: dict[int, dict[int, tuple[_Label, int]]] = {}
        joins = self.joins
        slots = max_trains + 1
        for stop in self.origin:
            foot[stop] = [_Label(start, stop, 0, True, None)] + [None] * max_trains
        # Walking out of the stations of the origin, to other stops.
        for stop in self.origin:
            for other, seconds in walks.get(stop, ()):
                if other not in self.origin and start + seconds <= limit:
                    slot = foot.setdefault(other, [None] * slots)
                    if slot[0] is None or start + seconds < slot[0].arrival:
                        slot[0] = _Label(start + seconds, other, 0, True, foot[stop][0])
        best: _Label | None = None
        best_score = limit + CHANGE_PENALTY * max_trains + 1
        until = limit
        for connection in islice(self.connections, bisect_left(self.connections, (start,)), None):
            departure, arrival, origin, target, run, _, _, flags = connection
            if departure >= until:
                break
            rides = riding.get(run)
            waiting = pending.get(run)
            if (rides is None and waiting is None and origin not in trains and origin not in foot) or arrival > limit:
                continue
            for count in range(1, max_trains + 1):
                ride = rides.get(count) if rides else None
                carried = waiting.get(count) if waiting else None
                if (
                    carried is not None
                    and flags & BOARD
                    and carried[1] == origin
                    and carried[0].arrival <= departure
                    and (ride is None or ride[1] == connection)
                ):
                    # The train goes on: no train more, and no change.
                    if rides is None:
                        rides = riding[run] = {}
                    ride = rides[count] = (carried[0], connection)
                elif ride is None:
                    if not flags & BOARD:
                        continue
                    ready = self._ready(trains, foot, origin, count - 1, departure, run)
                    if ready is None:
                        continue
                    if rides is None:
                        rides = riding[run] = {}
                    ride = rides[count] = (ready, connection)
                if not flags & ALIGHT:
                    continue
                if (join := joins.get(run)) is not None and join[0] == target:
                    # The run ends here and the train goes on as other runs: kept even when another train got here
                    # sooner, which is no reason to lose this one.
                    ended = _Label(arrival, target, count, False, ride[0], ride[1], connection)
                    for follower, stop in join[1]:
                        old = pending.setdefault(follower, {}).get(count)
                        if old is None or ended.arrival < old[0].arrival:
                            pending[follower][count] = (ended, stop)
                slot = trains.setdefault(target, [None] * slots)
                old = slot[count]
                if (old is not None and old.arrival <= arrival) or any(
                    (other := slot[n]) is not None and other.arrival <= arrival for n in range(1, count)
                ):
                    continue
                label = slot[count] = _Label(arrival, target, count, False, ride[0], ride[1], connection)
                reached = [label] if target in destination else self._walk_from(label, foot, limit, slots)
                for found in reached:
                    score = found.arrival + CHANGE_PENALTY * (found.trains - 1)
                    # At the same score the simpler journey wins, whichever the scan met first.
                    if score < best_score or (best is not None and score == best_score and found.trains < best.trains):
                        best, best_score = found, score
                        until = min(until, score)
        return best

    def _walk_from(self, label: _Label, foot: dict[int, list[_Label | None]], limit: int, slots: int) -> list[_Label]:
        """Walk from the stop a train reached; the labels that end in the destination."""
        reached = []
        for other, seconds in self.walks.get(label.stop, ()):
            arrival = label.arrival + seconds
            if arrival > limit:
                continue
            slot = foot.setdefault(other, [None] * slots)
            old = slot[label.trains]
            if old is None or arrival < old.arrival:
                slot[label.trains] = walked = _Label(arrival, other, label.trains, True, label)
                if other in self.destination:
                    reached.append(walked)
        return reached

    @staticmethod
    def _ready(
        trains: dict[int, list[_Label | None]],
        foot: dict[int, list[_Label | None]],
        stop: int,
        count: int,
        departure: int,
        run: int,
    ) -> _Label | None:
        """A label to board a run from at this stop after `count` trains: one that walked here, or a train that arrived
        long enough before (and is not the run itself)."""
        walked = foot.get(stop)
        if walked is not None and (label := walked[count]) is not None and label.arrival <= departure:
            return label
        arrived = trains.get(stop)
        label = arrived[count] if count and arrived is not None else None
        if (
            label is not None
            and label.arrival + MIN_CHANGE <= departure
            and (label.board is None or label.board[4] != run)
        ):
            return label
        return None


def _start_of(label: _Label) -> int:
    """When the journey ending at this label leaves: the first train, earlier by the walk that leads to it."""
    chain = _chain(label)
    if chain[0].walk and chain[0].prev is not None and chain[1].board is not None:
        return chain[1].board[0] - (chain[0].arrival - chain[0].prev.arrival)
    return chain[0].board[0] if chain[0].board is not None else chain[0].arrival


def _chain(label: _Label) -> list[_Label]:
    """The labels from the first leg (after the start) to this one."""
    chain = []
    while label.prev is not None:
        chain.append(label)
        label = label.prev
    chain.reverse()
    return chain


class _Plan:
    """The networks of a search: their stops and runs numbered together, their connections and what to say of them."""

    def __init__(self, networks: Sequence[Network], updates: dict[str, dict[str, TripUpdate]], now: datetime) -> None:
        self.networks = networks
        self.now = int(now.timestamp())
        self.offsets: list[int] = []
        total = 0
        for network in networks:
            self.offsets.append(total)
            total += len(network.stop_ids)
        # The service days of each network (with the number of their first run, over all the networks).
        self.days: list[tuple[int, date, _Day, int]] = []
        runs = 0
        for number, network in enumerate(networks):
            today = now.astimezone(network.zone).date()
            for day in (today - timedelta(days=1), today, today + timedelta(days=1)):
                if (built := network.days.get(day)) is not None:
                    self.days.append((number, day, built, runs))
                    runs += len(built.trip_ids)
        # The runs a trip update changes (their connections come from `live` instead of the days).
        self.overridden: set[int] = set()
        self.live: list[Connection] = []
        for number, day, built, base_run in self.days:
            self._apply(number, day, built, base_run, updates.get(networks[number].key) or {})
        self.joins = self._joins()

    def stops(self, places: Iterable[tuple[str, str]]) -> frozenset[int]:
        """The numbers of stops of the networks given (key, stop id); a stop of another network is unknown."""
        keys = {network.key: number for number, network in enumerate(self.networks)}
        found = set()
        for key, stop_id in places:
            number = keys.get(key)
            if number is not None and stop_id in self.networks[number].stop_index:
                found.add(self.offsets[number] + self.networks[number].stop_index[stop_id])
        return frozenset(found)

    def _joins(self) -> dict[int, Join]:
        """The runs that end where the same train goes on as a run of another network: the same train number, a stop of
        the same name within `SAME_NAME_RADIUS`, leaving from 0 to `JOIN_WINDOW` seconds after the first one arrives."""
        counts = Counter(number for network in self.networks for number in network.numbered)
        shared = {number for number, found in counts.items() if found > 1}
        # Train number -> (network, run, stop of the network, time, names of the headsign) of the end of each run, and
        # of its beginning.
        ends: dict[str, list[tuple[int, int, int, int, frozenset[str]]]] = {}
        starts: dict[str, list[tuple[int, int, int, int, frozenset[str]]]] = {}
        for number, _, built, base_run in self.days:
            network = self.networks[number]
            for train_number in shared.intersection(network.numbered):
                for trip_id in network.numbered[train_number]:
                    run = built.index.get(trip_id)
                    if run is None:
                        continue
                    template = network.templates[trip_id]
                    names = _train_names(network.static.trips[trip_id][2])
                    last = (number, base_run + run, template.stops[-1], built.base + template.arrival[-1], names)
                    first = (number, base_run + run, template.stops[0], built.base + template.departure[0], names)
                    ends.setdefault(train_number, []).append(last)
                    starts.setdefault(train_number, []).append(first)
        joins: dict[int, Join] = {}
        for train_number, found in ends.items():
            for a, run, stop, arrived, names in found:
                followers = tuple(
                    (other_run, self.offsets[b] + other_stop)
                    for b, other_run, other_stop, left, other_names in starts[train_number]
                    if b != a
                    and 0 <= left - arrived <= JOIN_WINDOW
                    # The numbers of two companies' trains often meet (a Sonic 2, a Nozomi 2): the names must too.
                    and (not names or not other_names or bool(names & other_names))
                    and self._same_station(a, stop, b, other_stop)
                )
                if followers:
                    joins[run] = (self.offsets[a] + stop, followers)
        return joins

    def _same_station(self, a: int, stop: int, b: int, other: int) -> bool:
        """Whether a stop of the network `a` and one of the network `b` (by their own numbers) have a name in common and
        are within `SAME_NAME_RADIUS` of each other."""
        first, second = self.networks[a], self.networks[b]
        here, there = first.coords[stop], second.coords[other]
        return (
            here is not None
            and there is not None
            and bool(first.names[stop] & second.names[other])
            and _metres(here, there) <= SAME_NAME_RADIUS
        )

    # ── Real time ────────────────────────────────────────────────────────────────────────────────────────────────
    def _apply(self, number: int, day: date, built: _Day, base_run: int, updates: dict[str, TripUpdate]) -> None:
        """The runs of this day that trip updates change: their connections are rebuilt with the corrected times."""
        network, service_date = self.networks[number], day.strftime("%Y%m%d")
        for trip_id, update in updates.items():
            run = built.index.get(trip_id)
            if run is None or (update.start_date and update.start_date != service_date):
                continue
            if not update.start_date and not self._nearest(network, trip_id, day):
                continue
            self.overridden.add(base_run + run)
            if update.relationship != TRIP_CANCELED:
                self._run(number, built, base_run + run, trip_id, Correction(update, service_date))

    def _nearest(self, network: Network, trip_id: str, day: date) -> bool:
        """Whether, of the days a trip runs, this one is the nearest to now: the run of an update with no date."""
        first = network.templates[trip_id].departure[0]
        # Another entry may be building a day of the network meanwhile: a copy of what it holds is read.
        bases = {d: built.base for d, built in list(network.days.items()) if trip_id in built.index}
        return day == min(bases, key=lambda d: abs(bases[d] + first - self.now))

    def _run(self, number: int, built: _Day, run: int, trip_id: str, correction: Correction) -> None:
        """The connections of one run with the times of its trip update; a stop it skips is a stop it passes."""
        network = self.networks[number]
        template, offset = network.templates[trip_id], self.offsets[number]
        # (call, arrival, departure, arrival is real time, departure is real time) of the stops it calls at.
        kept: list[tuple[int, int, int, bool, bool]] = []
        last = 0
        for i, stop in enumerate(template.stops):
            stop_id, sequence = network.stop_ids[stop], template.sequence[i]
            scheduled = [
                datetime.fromtimestamp(built.base + t, UTC) for t in (template.arrival[i], template.departure[i])
            ]
            arrival = correction.at(stop_id, sequence, scheduled[0], arrival=True)
            departure = correction.at(stop_id, sequence, scheduled[1])
            if arrival is None or departure is None:
                continue
            at = max(int(arrival[0].timestamp()), last)
            last = max(int(departure[0].timestamp()), at)
            kept.append((i, at, last, arrival[1], departure[1]))
        for (i, _, departure, _, live_departure), (j, arrival, _, live_arrival, _) in pairwise(kept):
            flags = (template.flags[i] & BOARD) | (template.flags[j] & ALIGHT)
            flags |= (LIVE_DEPARTURE if live_departure else 0) | (LIVE_ARRIVAL if live_arrival else 0)
            self.live.append(
                (departure, arrival, offset + template.stops[i], offset + template.stops[j], run, i, j, flags)
            )

    # ── Connections ──────────────────────────────────────────────────────────────────────────────────────────────
    def window(self, low: int, high: int) -> list[Connection]:
        """The connections leaving between two times, over every network, sorted."""
        found: list[Connection] = [c for c in self.live if low <= c[0] <= high]
        for number, _, built, base_run in self.days:
            offset = self.offsets[number]
            for k in range(bisect_left(built.departure, low), bisect_right(built.departure, high)):
                run = base_run + built.run[k]
                if run not in self.overridden:
                    position = built.position[k]
                    found.append(
                        (
                            built.departure[k],
                            built.arrival[k],
                            offset + built.frm[k],
                            offset + built.to[k],
                            run,
                            position,
                            position + 1,
                            built.flags[k],
                        )
                    )
        found.sort()
        return found

    # ── Journeys ─────────────────────────────────────────────────────────────────────────────────────────────────
    def _where(self, stop: int) -> tuple[Network, str]:
        number = bisect_right(self.offsets, stop) - 1
        network = self.networks[number]
        return network, network.stop_ids[stop - self.offsets[number]]

    def _name(self, stop: int) -> str:
        network, stop_id = self._where(stop)
        return network.static.stops[stop_id][0] if stop_id in network.static.stops else stop_id

    def journey(self, label: _Label) -> Journey:
        """The legs of the journey that ends at this label."""
        chain = _chain(label)
        legs = []
        for position, step in enumerate(chain):
            if step.board is not None and step.alight is not None:
                leg = self._train(step.board, step.alight)
                if step.prev is not None and step.prev.alight is not None and step.prev.trains == step.trains:
                    # A run of the same train on another network (no train more): one leg with the run before.
                    before = legs[-1]
                    leg = replace(
                        before,
                        destination=leg.destination,
                        arrival=leg.arrival,
                        direction=leg.direction or before.direction,
                        realtime=before.realtime or leg.realtime,
                        runs=(*before.parts, leg),
                    )
                    legs[-1] = leg
                else:
                    legs.append(leg)
                continue
            assert step.prev is not None
            seconds = step.arrival - step.prev.arrival
            arrival = step.arrival
            if position == 0 and chain[1].board is not None:
                # Out of the origin: it leaves as late as it can, to be at the first train when it leaves.
                arrival = chain[1].board[0]
            zone = self._where(step.stop)[0].zone
            legs.append(
                Leg(
                    kind=KIND_WALK,
                    origin=self._name(step.prev.stop),
                    destination=self._name(step.stop),
                    departure=datetime.fromtimestamp(arrival - seconds, zone),
                    arrival=datetime.fromtimestamp(arrival, zone),
                )
            )
        return Journey(tuple(legs))

    def _train(self, board: Connection, alight: Connection) -> Leg:
        number, _, built, base_run = next(d for d in reversed(self.days) if d[3] <= board[4])
        network = self.networks[number]
        trip_id = built.trip_ids[board[4] - base_run]
        route_id, _, headsign, _, train_number = network.static.trips[trip_id]
        live = bool(board[7] & LIVE_DEPARTURE or alight[7] & LIVE_ARRIVAL)
        scheduled = built.base + network.templates[trip_id].departure[board[5]]
        return Leg(
            kind=KIND_TRAIN,
            origin=self._name(board[2]),
            destination=self._name(alight[3]),
            departure=datetime.fromtimestamp(board[0], network.zone),
            arrival=datetime.fromtimestamp(alight[1], network.zone),
            network=network.key,
            line_id=f"{network.key}|{route_id}",
            line=network.static.lines.get(route_id),
            direction=headsign,
            train_number=train_number,
            trip_id=trip_id,
            scheduled=datetime.fromtimestamp(scheduled, network.zone) if live else None,
            realtime=live,
        )


def plan(
    networks: Sequence[Network],
    updates: dict[str, dict[str, TripUpdate]],
    origin: Iterable[tuple[str, str]],
    destination: Iterable[tuple[str, str]],
    now: datetime,
    *,
    count: int,
    horizon: timedelta = HORIZON,
    lookahead: timedelta = LOOKAHEAD,
) -> list[Journey]:
    """The next journeys from the stops of one station to those of another, earliest departure first.

    `updates` are the trip updates by network key, then trip id. The journeys are those leaving within `horizon`, else
    the first ones leaving within `lookahead` (as the departures of a stop). Blocking: reads the timetables not read
    yet.
    """
    networks = sorted(networks, key=lambda n: n.key)
    for network in networks:
        today = now.astimezone(network.zone).date()
        network.prepare([today - timedelta(days=1), today, today + timedelta(days=1)])
    scene = _Plan(networks, updates, now)
    start, goal = scene.stops(origin), scene.stops(destination)
    if not start or not goal or start & goal:
        return []
    walks = _walks(networks)
    for span in (horizon, lookahead):
        last = scene.now + int(span.total_seconds())
        high = last + MAX_DURATION
        scan = _Scan(scene.window(scene.now, high), walks, start, goal, scene.joins)
        found = _collect(scene, scan, scene.now, last, high, count)
        if found:
            return _undominated(found)[:count]
    return []


def _collect(scene: _Plan, scan: _Scan, start: int, last: int, high: int, count: int) -> list[Journey]:
    """The journeys leaving no later than `last`, one after the other: each search starts after the previous one."""
    found: list[Journey] = []
    seen: set[tuple[tuple[str, int], ...]] = set()
    # A journey longer than `MAX_DURATION` (the night spent waiting for a first train) is no journey: a few are
    # skipped, then the search ends.
    for _ in range(count * MAX_SKIPPED):
        if len(found) >= count:
            break
        label = scan.best(start, MAX_TRAINS, high)
        if label is None:
            break
        # The same arrival with no more trains, leaving later: that is the journey to show.
        for _ in range(MAX_REFINEMENTS):
            later = scan.best(_start_of(label) + 1, label.trains, label.arrival)
            if later is None:
                break
            label = later
        leaves = _start_of(label)
        if leaves > last:
            break
        start = leaves + 1
        if label.arrival - leaves > MAX_DURATION:
            continue
        journey = scene.journey(label)
        signature = tuple((leg.trip_id, int(leg.departure.timestamp())) for leg in journey.trains)
        if signature not in seen:
            seen.add(signature)
            found.append(journey)
    return found


def _undominated(journeys: list[Journey]) -> list[Journey]:
    """Without a journey that another one beats: that one leaves later, arrives no later, with no more changes."""
    return [
        j
        for j in journeys
        if not any(o.departure > j.departure and o.arrival <= j.arrival and o.changes <= j.changes for o in journeys)
    ]
