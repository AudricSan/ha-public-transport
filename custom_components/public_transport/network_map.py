"""The network map: the lines, the stations and the trains on their way, for the map card (a websocket command).

Read-only and from what is already loaded: it never asks a network for anything, neither a timetable, nor a page of a
company's site, nor real time (a timetable not loaded yet is "not ready"). The trains are the runs of the timetable
around now, over the service days, the time zone and the real-time corrections of the journey engine
(`journeys.Network`, `journeys._Plan`); each comes with its calls (station, arrival, departure) as absolute times, so
the card moves the dots by itself between two answers. A position is told only when it is sure: between two calls the
train goes along the stations of its line, and a train that cannot be placed along them (or is known at one station
only) is counted, never drawn.

Several stops and journeys make one map: the lines they follow, one part per network whatever the number of entries that
follow it. The lines can be chosen instead, among all those of these networks (`network_lines` lists them).

A train or a station selected on the map has its times (`network_times`): the calls ahead of the train until its
terminus, or the next departures of the station, from the same timetable and corrections.

The answer holds the stations and lines, nothing is written to the state machine, the history or the logs.
"""

from __future__ import annotations

import asyncio
import threading
import time
import zipfile
from collections import defaultdict
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from itertools import pairwise
from math import cos, hypot, radians
from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from . import journeys
from .const import CONF_KIND, DOMAIN, KIND_MOBILITY
from .coordinator import JourneyCoordinator, NetworkGroup, PublicTransportConfigEntry
from .providers import GtfsProvider, Provider, ProviderError
from .providers.gtfs import GtfsStatic, _int, _rows, _seconds

COMMAND = f"{DOMAIN}/network_map"
COMMAND_LINES = f"{DOMAIN}/network_lines"
COMMAND_TIMES = f"{DOMAIN}/network_times"
SCOPE_LINES, SCOPE_NETWORK = "lines", "network"
# What the card is given: the trains running or leaving within this many seconds.
WINDOW = 15 * 60
# An answer is shared by the screens that ask within this many seconds.
CACHE_SECONDS = 20
MAX_ANSWERS = 16
# The departures told for a station: this many, within a day; the stops one place of the map stands for at most.
MAX_DEPARTURES = 12
HORIZON = 24 * 3600
MAX_STOPS = 50
# The bounds of an answer: trains, lines (the rest is counted in `limits`), and the size of a network the map reads
# when the provider is not one of the small networks of the journeys: building its days turns every row of
# stop_times.txt into a tuple first (a hundred megabytes and more at this size), so a large network is left alone.
MAX_TRAINS = 150
MAX_LINES = 40
MAX_TRIPS = 20_000
# The networks built for the map alone (a journey's own is used when it has one): a few, and only the ones in use
# (the seven companies of the Japanese network entries, and one more).
MAX_NETWORKS = 8
# Per line: the tracks drawn at most, the points of its shape, the trains seen at one station kept to be counted.
MAX_SPINES = 6
MAX_SHAPE_POINTS = 150
MAX_SINGLES = 2000

DATA_CACHE = f"{DOMAIN}_network_map"
# A line's stations and shape, by network key and zip version (the lines asked for so far, read in one pass).
_LINES: dict[tuple[str, object], dict[str, _LineData]] = {}
_LINES_LOCK = threading.Lock()
_NETWORKS: dict[str, journeys.Network] = {}


@dataclass(slots=True)
class _LineData:
    """What a line's trips say apart from their times: its tracks (stations in order), its shape, and the trips known
    at one station only (trip id, seconds from the start of the service day, stop id)."""

    spines: list[list[str]]
    singles: list[tuple[str, int, str]]
    shape: list[tuple[float, float]] | None


@dataclass(slots=True)
class _Run:
    """A train of the window: its calls (stop id, arrival, departure; seconds since the epoch) from the last one
    already left, to the first one reached at the end of the window."""

    route: str
    trip: str
    day: str
    destination: str
    number: str | None
    calls: list[tuple[str, int, int]]
    delay: int | None
    live: bool


@dataclass(slots=True)
class _Followed:
    """A network of the map: a provider that has its timetable in memory, the lines its entries follow there, and the
    trip updates they read last (None without real time)."""

    provider: GtfsProvider
    static: GtfsStatic
    routes: set[str]
    updates: dict[str, Any] | None


# ── The lines' tracks and shapes ──────────────────────────────────────────────────────────────────────────────────
def _metres(a: tuple[float | None, float | None], b: tuple[float | None, float | None]) -> float | None:
    (lat_a, lon_a), (lat_b, lon_b) = a, b
    if lat_a is None or lon_a is None or lat_b is None or lon_b is None:
        return None
    return 111_195 * hypot(lat_b - lat_a, (lon_b - lon_a) * cos(radians((lat_a + lat_b) / 2)))


def _spines(trips: list[tuple[int | None, list[str]]]) -> list[list[str]]:
    """The tracks of a line from its trips' stations in order: the longest trip, then those that bring two stations
    more (a branch), at most `MAX_SPINES`. A trip back along a track is not another one."""
    spines: list[list[str]] = []
    covered: set[str] = set()
    for _, stops in sorted(trips, key=lambda t: -len(t[1])):
        stations = [s for i, s in enumerate(stops) if i == 0 or s != stops[i - 1]]
        if len(stations) < 2 or len(spines) >= MAX_SPINES:
            continue
        if not spines or len(set(stations) - covered) >= 2:
            spines.append(stations)
            covered.update(stations)
    return spines


def _shapes(archive: zipfile.ZipFile, routes: set[str], static: GtfsStatic) -> dict[str, list[tuple[float, float]]]:
    """One shape per line (that of its first trip with one), cut down to `MAX_SHAPE_POINTS` points."""
    shape_of: dict[str, str] = {}
    for row in _rows(archive, "trips.txt"):
        route = static.trips.get(row.get("trip_id", ""), ("",))[0]
        if route in routes and row.get("shape_id"):
            shape_of.setdefault(route, row["shape_id"])
    wanted = set(shape_of.values())
    points: dict[str, list[tuple[int, float, float]]] = defaultdict(list)
    for row in _rows(archive, "shapes.txt"):
        if row.get("shape_id") in wanted:
            try:
                points[row["shape_id"]].append(
                    (int(row["shape_pt_sequence"]), float(row["shape_pt_lat"]), float(row["shape_pt_lon"]))
                )
            except (KeyError, ValueError):
                continue
    found = {}
    for route, shape_id in shape_of.items():
        ordered = [(lat, lon) for _, lat, lon in sorted(points.get(shape_id, ()))]
        step = max(1, -(-len(ordered) // MAX_SHAPE_POINTS))
        if len(ordered) >= 2:
            found[route] = [*ordered[::step], ordered[-1]] if (len(ordered) - 1) % step else ordered[::step]
    return found


def _read_lines(static: GtfsStatic, routes: set[str]) -> dict[str, _LineData]:
    """The tracks, singles and shapes of these lines: one pass over stop_times.txt (the rows with no time too: the
    "map" trips of a network read from pages hold the order of the stations and no train)."""
    trips: dict[str, list[tuple[int, str]]] = defaultdict(list)
    timed: dict[str, list[tuple[int, str]]] = defaultdict(list)
    try:
        with zipfile.ZipFile(static.path) as archive:
            for row in _rows(archive, "stop_times.txt"):
                trip_id = row.get("trip_id", "")
                if static.trips.get(trip_id, ("",))[0] in routes and row.get("stop_id"):
                    trips[trip_id].append((_int(row.get("stop_sequence")), row["stop_id"]))
                    seconds = _seconds(row.get("departure_time") or row.get("arrival_time") or "")
                    if seconds is not None:
                        timed[trip_id].append((seconds, row["stop_id"]))
            shapes = _shapes(archive, routes, static)
    except (OSError, zipfile.BadZipFile) as err:
        raise ProviderError(f"Invalid GTFS file: {err}") from err
    by_route: dict[str, list[tuple[int | None, list[str]]]] = defaultdict(list)
    singles: dict[str, list[tuple[str, int, str]]] = defaultdict(list)
    for trip_id, rows in trips.items():
        route, _, _, direction, _ = static.trips[trip_id]
        by_route[route].append((direction, [stop for _, stop in sorted(rows)]))
        if len(timed[trip_id]) == 1 and len(singles[route]) < MAX_SINGLES:
            singles[route].append((trip_id, *timed[trip_id][0]))
    return {r: _LineData(_spines(by_route[r]), singles[r], shapes.get(r)) for r in routes}


def _line_data(network: journeys.Network, routes: set[str]) -> dict[str, _LineData]:
    """The data of the lines, read once per zip for the lines asked for (the ones not read yet, together)."""
    with _LINES_LOCK:
        known = _LINES.setdefault((network.key, network.version), {})
        if missing := routes - set(known):
            known.update(_read_lines(network.static, missing))
        for stale in [k for k in _LINES if k[0] == network.key and k != (network.key, network.version)]:
            del _LINES[stale]
        while len(_LINES) > 8:
            del _LINES[next(iter(_LINES))]
        return {r: known[r] for r in routes}


# ── The trains ────────────────────────────────────────────────────────────────────────────────────────────────────
def _clip(calls: list[tuple[str, int, int]], start: int, end: int) -> list[tuple[str, int, int]]:
    """The calls from the last one left by `start` (the train is on from it) to the first one reached by `end`."""
    low = max((k for k, call in enumerate(calls) if call[2] <= start), default=0)
    high = next((k for k, call in enumerate(calls) if call[1] >= end), len(calls) - 1)
    return calls[low : max(high, low) + 1]


def _live_calls(network: journeys.Network, connections: list[Any]) -> list[tuple[str, int, int]]:
    """The calls of a run corrected by a trip update, from its connections (a stop it skips is not there)."""
    stops = network.stop_ids
    calls = []
    for k, (departure, arrival, origin, target, *_) in enumerate(connections):
        if not k:
            calls.append((stops[origin], departure, departure))
        calls.append((stops[target], arrival, connections[k + 1][0] if k + 1 < len(connections) else arrival))
    return calls


def _delay(network: journeys.Network, built: Any, trip_id: str, connections: list[Any], start: int) -> int | None:
    """The minutes behind the timetable at the connection the train is on (the next one), when real time gave it."""
    template = network.templates[trip_id]
    departure, arrival, _, _, _, i, j, flags = next((c for c in connections if c[1] >= start), connections[-1])
    if flags & journeys.LIVE_DEPARTURE:
        return round((departure - built.base - template.departure[i]) / 60)
    if flags & journeys.LIVE_ARRIVAL:
        return round((arrival - built.base - template.arrival[j]) / 60)
    return None


def _scene(
    network: journeys.Network, updates: dict[str, Any], now: datetime
) -> tuple[journeys._Plan, dict[int, list[Any]]]:
    """The service days around now, and the connections of the runs that the trip updates correct (none: cancelled)."""
    today = now.astimezone(network.zone).date()
    network.prepare([today - timedelta(days=1), today, today + timedelta(days=1)])
    scene = journeys._Plan([network], {network.key: updates}, now)
    live: dict[int, list[Any]] = defaultdict(list)
    for connection in scene.live:
        live[connection[4]].append(connection)
    for connections in live.values():
        connections.sort(key=lambda c: c[5])
    return scene, live


def _timetable_calls(network: journeys.Network, built: Any, trip_id: str) -> list[tuple[str, int, int]]:
    template = network.templates[trip_id]
    return [
        (network.stop_ids[stop], built.base + arrival, built.base + departure)
        for stop, arrival, departure in zip(template.stops, template.arrival, template.departure, strict=True)
    ]


def _runs(network: journeys.Network, updates: dict[str, Any], routes: set[str], now: datetime) -> list[_Run]:
    """The runs of these lines on their way or leaving within `WINDOW`, corrected by the trip updates."""
    static = network.static
    scene, live = _scene(network, updates, now)
    start = int(now.timestamp())
    end = start + WINDOW
    found = []
    for _, day, built, base_run in scene.days:
        for run, trip_id in enumerate(built.trip_ids):
            route, _, headsign, _, number = static.trips[trip_id]
            if route not in routes:
                continue
            template = network.templates[trip_id]
            delay = None
            corrected = base_run + run in scene.overridden
            if corrected:
                # Cancelled (no connection left) or corrected: the times are the update's.
                if not (connections := live.get(base_run + run)):
                    continue
                calls = _live_calls(network, connections)
                delay = _delay(network, built, trip_id, connections, start)
            else:
                if built.base + template.departure[0] > end or built.base + template.arrival[-1] < start:
                    continue
                calls = _timetable_calls(network, built, trip_id)
            if calls[0][2] > end or calls[-1][1] < start:
                continue
            found.append(
                _Run(
                    route, trip_id, day.strftime("%Y%m%d"), headsign, number, _clip(calls, start, end), delay, corrected
                )
            )
    return found


def _between(spines: list[list[str]], first: str, second: str) -> list[str] | None:
    """The stations passed between two calls, along a track that holds both (none when they are neighbours, or the
    same station); None when no track does: the way between them is not known. A loop's track holds a station twice:
    the shortest way is taken."""
    for spine in spines:
        ends = [(a, b) for a, s in enumerate(spine) if s == first for b, t in enumerate(spine) if t == second]
        if ends:
            a, b = min(ends, key=lambda pair: abs(pair[0] - pair[1]))
            return spine[a + 1 : b] if a < b else spine[b + 1 : a][::-1]
    return None


def _along(
    static: GtfsStatic, calls: list[tuple[str, int, int]], spines: list[list[str]]
) -> list[tuple[str, int, int]] | None:
    """The calls with the stations passed between them (arrival and departure alike, the time shared by the distance
    between stations, equally without their places); None when one stretch cannot be placed along the tracks."""
    placed = [calls[0]]
    for before, after in pairwise(calls):
        passed = _between(spines, before[0], after[0])
        if passed is None:
            return None
        chain = [before[0], *passed, after[0]]
        lengths = [_metres(_place(static, a), _place(static, b)) for a, b in pairwise(chain)]
        legs = [1.0] * len(lengths) if None in lengths else [length or 0.0 for length in lengths]
        total = sum(legs) or 1.0
        done = 0.0
        for station, length in zip(passed, legs, strict=False):
            done += length
            moment = round(before[2] + (after[1] - before[2]) * done / total)
            placed.append((station, moment, moment))
        placed.append(after)
    return placed


def _place(static: GtfsStatic, stop_id: str) -> tuple[float | None, float | None]:
    _, lat, lon, _ = static.stops.get(stop_id, ("", None, None, ""))
    return lat, lon


def _script(text: str) -> int:
    """How far a name is written in Japanese or Chinese: 0 in letters, 1 in kana, 2 with a character."""
    return max((2 if "㐀" <= c <= "鿿" else 1 if "぀" <= c <= "ヿ" else 0 for c in text), default=0)


def _second_name(name: str, aliases: Iterable[str]) -> str | None:
    """The name in the other script, as Japanese station signs give both: in letters for a Japanese name, and the
    other way round. None where the feed has none."""
    if _script(name):
        return next((a for a in aliases if not _script(a) and any(c.isascii() and c.isalpha() for c in a)), None)
    return max((a for a in aliases if _script(a)), key=_script, default=None)


def _singles(network: journeys.Network, data: dict[str, _LineData], now: datetime, routes: set[str]) -> int:
    """How many trains of these lines are known at one station only, and run within the window."""
    start = int(now.timestamp())
    today = now.astimezone(network.zone).date()
    count = 0
    for day in (today - timedelta(days=1), today, today + timedelta(days=1)):
        base = network.base(day)
        for route in routes:
            for trip_id, seconds, _ in data[route].singles:
                if start <= base + seconds <= start + WINDOW and network.static.runs(
                    network.static.trips[trip_id][1], day
                ):
                    count += 1
    return count


def _network_map(
    network: journeys.Network, updates: dict[str, Any], routes: set[str] | None, now: datetime
) -> dict[str, Any]:
    """The map of a network (blocking: reads the timetable once per zip): lines, stations, trains, what was left out."""
    static = network.static
    routes = set(static.lines) if routes is None else routes & set(static.lines)
    runs = _runs(network, updates, routes, now)
    seen: dict[str, int] = defaultdict(int)
    for run in runs:
        seen[run.route] += 1
    ranked = sorted(routes, key=lambda r: (-seen[r], static.lines[r].short_name.casefold(), r))
    shown = set(ranked[:MAX_LINES])
    data = _line_data(network, shown)
    prefix = f"{network.key}|"
    trains, unplaced = [], 0
    for run in runs:
        if run.route not in shown:
            continue
        calls = _along(static, run.calls, data[run.route].spines)
        if calls is None:
            unplaced += 1
            continue
        trains.append(
            {
                "id": f"{prefix}{run.trip}|{run.day}",
                "line": f"{prefix}{run.route}",
                "destination": run.destination,
                "number": run.number,
                "delay": run.delay,
                "realtime": run.live,
                "calls": [[f"{prefix}{stop}", arrival, departure] for stop, arrival, departure in calls],
            }
        )
    stations = {s for run_data in data.values() for spine in run_data.spines for s in spine}
    stations.update(call[0].removeprefix(prefix) for train in trains for call in train["calls"])
    lines = []
    for route in sorted(shown, key=ranked.index):
        line = static.lines[route]
        lines.append(
            {
                "id": f"{prefix}{route}",
                "name": line.short_name,
                "long_name": line.long_name,
                "color": line.color,
                "text_color": line.text_color,
                "mode": line.mode,
                "paths": [[f"{prefix}{s}" for s in spine] for spine in data[route].spines],
                "shape": data[route].shape,
            }
        )
    return {
        "lines": lines,
        "stations": [
            {
                "id": f"{prefix}{s}",
                "name": static.stops[s][0],
                "second": _second_name(static.stops[s][0], static.aliases.get(s, ())),
                "lat": static.stops[s][1],
                "lon": static.stops[s][2],
            }
            for s in sorted(stations)
            if s in static.stops
        ],
        "trains": trains,
        "unplaced": unplaced + _singles(network, data, now, shown),
        "lines_hidden": len(ranked) - len(shown),
    }


# ── The times of a train or of a station ──────────────────────────────────────────────────────────────────────────
def _train_times(network: journeys.Network, updates: dict[str, Any], train: str, now: datetime) -> list[dict[str, Any]]:
    """The calls ahead of a train (trip id and service day, as the map names it), to its terminus: only the stations
    it calls at, with the times known. None left once it has arrived, or when it is cancelled."""
    trip_id, _, service_day = train.rpartition("|")
    scene, live = _scene(network, updates, now)
    start = int(now.timestamp())
    for _, day, built, base_run in scene.days:
        run = built.index.get(trip_id)
        if run is None or day.strftime("%Y%m%d") != service_day:
            continue
        if base_run + run in scene.overridden:
            calls = _live_calls(network, live.get(base_run + run, []))
        else:
            calls = _timetable_calls(network, built, trip_id)
        return [
            {"station": f"{network.key}|{stop}", "name": network.static.stops[stop][0], "time": arrival}
            for stop, arrival, departure in calls
            if departure >= start
        ]
    return []


def _station_times(
    network: journeys.Network, updates: dict[str, Any], stops: set[str], now: datetime
) -> list[dict[str, Any]]:
    """The next departures from these stops, whatever the line: a train that ends there, or that nobody may board, is
    not one."""
    static = network.static
    scene, live = _scene(network, updates, now)
    start = int(now.timestamp())
    end = start + HORIZON
    wanted = {network.stop_index[s] for s in stops if s in network.stop_index}
    # (time, trip, minutes late, corrected by real time)
    found: list[tuple[int, str, int | None, bool]] = []
    for _, _, built, base_run in scene.days:
        for run, trip_id in enumerate(built.trip_ids):
            template = network.templates[trip_id]
            if base_run + run in scene.overridden:
                for departure, _, origin, _, _, i, _, flags in live.get(base_run + run, ()):
                    if origin in wanted and flags & journeys.BOARD and start <= departure <= end:
                        known = flags & journeys.LIVE_DEPARTURE
                        delay = round((departure - built.base - template.departure[i]) / 60) if known else None
                        found.append((departure, trip_id, delay, bool(known)))
            elif built.base + template.departure[0] <= end and built.base + template.departure[-1] >= start:
                found.extend(
                    (built.base + template.departure[i], trip_id, None, False)
                    for i, stop in enumerate(template.stops[:-1])
                    if stop in wanted
                    and template.flags[i] & journeys.BOARD
                    and start <= built.base + template.departure[i] <= end
                )
    # The trains known at this station only: no place on the map, but their time here is sure.
    for data in _line_data(network, _routes_of(static, sorted(stops)) & set(static.lines)).values():
        for trip_id, seconds, stop in data.singles:
            if stop in stops:
                found.extend(
                    (network.base(day) + seconds, trip_id, None, False)
                    for _, day, _, _ in scene.days
                    if start <= network.base(day) + seconds <= end and static.runs(static.trips[trip_id][1], day)
                )
    departures = []
    for moment, trip_id, delay, corrected in sorted(found, key=lambda f: f[:2])[:MAX_DEPARTURES]:
        route, _, headsign, _, number = static.trips[trip_id]
        line = static.lines[route]
        departures.append(
            {
                "time": moment,
                "line": line.short_name,
                "line_id": f"{network.key}|{route}",
                "color": line.color,
                "destination": headsign,
                "number": number,
                "delay": delay,
                "realtime": corrected,
            }
        )
    return departures


# ── The command ───────────────────────────────────────────────────────────────────────────────────────────────────
def _network_of(provider: GtfsProvider, static: GtfsStatic, zone: tzinfo, version: object) -> journeys.Network:
    """The network the engine reads for this provider: the one a journey holds when it is the same zip, else one of
    the map's own (kept in `_NETWORKS`, not in the journeys' cache, which only a journey entry's unloading empties)."""
    held = journeys._NETWORKS.get(provider.key)
    if held is not None and held.version == version and held.zone == zone:
        return held
    network = _NETWORKS.get(provider.key)
    if network is None or network.version != version or network.zone != zone:
        network = _NETWORKS[provider.key] = journeys.Network(provider.key, provider.network_name, static, zone, version)
    network.static, network.name = static, provider.network_name
    return network


def _forget_unused(hass: HomeAssistant) -> None:
    """Let go of the map's networks and lines that no loaded entry follows any more (or beyond `MAX_NETWORKS`)."""
    used = set()
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry.state is ConfigEntryState.LOADED and entry.data.get(CONF_KIND) != KIND_MOBILITY:
            coordinator = entry.runtime_data
            used.update(
                p.key
                for p in (
                    coordinator.providers
                    if isinstance(coordinator, JourneyCoordinator | NetworkGroup)
                    else [coordinator.provider]
                )
            )
    for key in [k for k in _NETWORKS if k not in used]:
        del _NETWORKS[key]
    while len(_NETWORKS) > MAX_NETWORKS:
        del _NETWORKS[next(iter(_NETWORKS))]
    with _LINES_LOCK:
        for stale in [k for k in _LINES if k[0] not in used]:
            del _LINES[stale]


def _unavailable(reason: str) -> dict[str, Any]:
    return {"available": False, "reason": reason}


def _routes_of(static: GtfsStatic, stops: list[str]) -> set[str]:
    return {route for stop in stops for route in static.stop_routes.get(stop, ())}


def _targets(entry: PublicTransportConfigEntry) -> list[tuple[Provider, set[str] | None, list[str]]]:
    """What the entry follows: (provider, the lines a journey rides there, the stops that tell the lines otherwise).
    A whole network rides every line of each of its companies (none until the company's timetable is loaded)."""
    coordinator = entry.runtime_data
    if isinstance(coordinator, NetworkGroup):
        return [
            (p, set(static.lines) if (static := getattr(p, "_static", None)) is not None else None, [])
            for p in coordinator.providers
        ]
    if isinstance(coordinator, JourneyCoordinator):
        ridden: dict[str, set[str]] = defaultdict(set)
        for journey in coordinator.journeys_now():
            for leg in journey.trains:
                for part in leg.parts:
                    ridden[part.network].add(part.line_id.partition("|")[2])
        ends: dict[str, list[str]] = defaultdict(list)
        for place in (coordinator.origin, coordinator.destination):
            for key, stop in place.stops:
                ends[key].append(stop)
        return [(p, ridden.get(p.key), ends.get(p.key, [])) for p in coordinator.providers]
    stop = coordinator.stops.get(entry.entry_id)
    return [(coordinator.provider, None, [stop.id] if stop else [])]


def _usable(
    entries: list[PublicTransportConfigEntry],
) -> tuple[list[PublicTransportConfigEntry], list[str]]:
    """The entries with something to draw, and why the others have nothing."""
    usable, reasons = [], []
    for entry in entries:
        if entry.state is not ConfigEntryState.LOADED:
            reasons.append("not_ready")
        elif entry.data.get(CONF_KIND) == KIND_MOBILITY:
            reasons.append("no_stop")
        else:
            usable.append(entry)
    return usable, reasons


def _followed(entries: list[PublicTransportConfigEntry]) -> tuple[list[_Followed], list[str]]:
    """The networks these entries follow, each once, and why the others cannot be drawn.

    Only a timetable already in memory: nothing is downloaded, no page of a company's site is read. The trip updates are
    those the entities read last: the map asks the network for nothing, whatever the screens open."""
    networks: dict[str, _Followed] = {}
    reasons: list[str] = []
    for entry in entries:
        for provider, ridden, stops in _targets(entry):
            static = provider._static if isinstance(provider, GtfsProvider) else None
            if not isinstance(provider, GtfsProvider):
                reasons.append("no_timetable")
            elif static is None:
                reasons.append("not_ready")
            elif not provider.journeys and len(static.trips) > (provider.map_trips or MAX_TRIPS):
                reasons.append("too_large")
            else:
                network = networks.setdefault(provider.key, _Followed(provider, static, set(), None))
                network.routes |= ridden or _routes_of(network.static, stops)
                if network.updates is None:
                    network.updates = provider.recent_trip_updates()
    return list(networks.values()), reasons


def _chosen(network: _Followed, lines: tuple[str, ...]) -> set[str]:
    """The lines of this network among the ids chosen in the card."""
    prefix = f"{network.provider.key}|"
    return {line.removeprefix(prefix) for line in lines if line.startswith(prefix)} & set(network.static.lines)


async def async_network_map(
    hass: HomeAssistant, entries: list[PublicTransportConfigEntry], scope: str, lines: tuple[str, ...] = ()
) -> dict[str, Any]:
    """The map for these entries, from what is loaded (shared for a few seconds by every screen that asks)."""
    usable, reasons = _usable(entries)
    if not usable:
        return _unavailable(reasons[0])
    cache: dict[str, Any] = hass.data.setdefault(DATA_CACHE, {"locks": {}, "answers": {}})
    locks, answers = cache["locks"], cache["answers"]
    key = (tuple(entry.entry_id for entry in usable), scope, lines)
    async with locks.setdefault(key, asyncio.Lock()):
        found = answers.get(key)
        if found is not None and time.monotonic() - found[0] < CACHE_SECONDS:
            return found[1]
        _forget_unused(hass)
        answer = await _answer(hass, usable, scope, lines)
        answers[key] = (time.monotonic(), answer)
        while len(answers) > MAX_ANSWERS:
            del answers[next(iter(answers))]
        for stale in [k for k, lock in locks.items() if k not in answers and not lock.locked()]:
            del locks[stale]
        return answer


async def _loaded(hass: HomeAssistant, followed: _Followed) -> journeys.Network:
    static = followed.static
    zone = dt_util.get_time_zone(static.timezone) or dt_util.get_default_time_zone()
    version = await hass.async_add_executor_job(static.zip_version)
    return _network_of(followed.provider, static, zone, version)


async def async_network_times(
    hass: HomeAssistant, entries: list[PublicTransportConfigEntry], train: str | None, stations: list[str]
) -> dict[str, Any]:
    """The calls ahead of a train, or the next departures of a place of the map (its stops, of one network or more)."""
    now = dt_util.now()
    asked: dict[str, set[str]] = defaultdict(set)
    for item in [train] if train is not None else stations:
        key, _, ident = item.partition("|")
        asked[key].add(ident)
    answer: dict[str, Any] = {"now": int(now.timestamp()), "time_zone": None}
    times: list[dict[str, Any]] = []
    for followed in _followed(_usable(entries)[0])[0]:
        if not (idents := asked.get(followed.provider.key)):
            continue
        network = await _loaded(hass, followed)
        answer["time_zone"] = answer["time_zone"] or followed.static.timezone or None
        if train is not None:
            [ident] = idents
            times += await hass.async_add_executor_job(_train_times, network, followed.updates or {}, ident, now)
        else:
            times += await hass.async_add_executor_job(_station_times, network, followed.updates or {}, idents, now)
    if train is not None:
        return {**answer, "calls": times}
    return {**answer, "departures": sorted(times, key=lambda d: d["time"])[:MAX_DEPARTURES]}


async def _answer(
    hass: HomeAssistant, entries: list[PublicTransportConfigEntry], scope: str, lines: tuple[str, ...]
) -> dict[str, Any]:
    now = dt_util.now()
    networks, reasons = _followed(entries)
    # The lines chosen, wherever they are; those of the scope when none of them exists (any more).
    chosen = {n.provider.key: routes for n in networks if (routes := _chosen(n, lines))}
    if chosen:
        networks = [n for n in networks if n.provider.key in chosen]
    sections: list[dict[str, Any]] = []
    for followed in networks:
        provider = followed.provider
        routes = chosen.get(provider.key) or (None if scope == SCOPE_NETWORK else followed.routes)
        network = await _loaded(hass, followed)
        sections.append(
            {
                "network": {"id": provider.key, "name": provider.network_name},
                **await hass.async_add_executor_job(_network_map, network, followed.updates or {}, routes, now),
            }
        )
    if not sections:
        return _unavailable(reasons[0] if reasons else "no_timetable")
    trains = sorted(
        (t for s in sections for t in s["trains"]),
        key=lambda t: (t["calls"][0][2] > int(now.timestamp()), t["calls"][0][2]),
    )
    return {
        "available": True,
        "now": int(now.timestamp()),
        "window": WINDOW,
        "realtime": any(n.updates is not None for n in networks),
        "networks": [s["network"] for s in sections],
        "lines": [line for s in sections for line in s["lines"]],
        "stations": [station for s in sections for station in s["stations"]],
        "trains": trains[:MAX_TRAINS],
        "unplaced": sum(s["unplaced"] for s in sections),
        "limits": {
            "max_trains": MAX_TRAINS,
            "trains_hidden": max(0, len(trains) - MAX_TRAINS),
            "lines_hidden": sum(s["lines_hidden"] for s in sections),
        },
    }


def _entries_of(hass: HomeAssistant, msg: dict[str, Any]) -> list[PublicTransportConfigEntry]:
    """The entries asked for, each once: by their id or their entities (one that is gone is left out)."""
    if (entry_id := msg.get("entry_id")) is not None:
        ids = [entry_id]
    else:
        registry = er.async_get(hass)
        asked = msg.get("entity_id", [])
        entities = [registry.async_get(e) for e in ([asked] if isinstance(asked, str) else asked)]
        ids = [e.config_entry_id for e in entities if e is not None and e.platform == DOMAIN and e.config_entry_id]
    entries = [hass.config_entries.async_get_entry(i) for i in dict.fromkeys(ids)]
    return [entry for entry in entries if entry is not None and entry.domain == DOMAIN]


async def _reply(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    ask: Callable[[list[PublicTransportConfigEntry]], Awaitable[dict[str, Any]]],
) -> None:
    """Send the answer of `ask` for the entries of a message, or why there is none."""
    if not (entries := _entries_of(hass, msg)):
        connection.send_error(msg["id"], websocket_api.ERR_NOT_FOUND, "No such Public Transport entry")
        return
    try:
        answer = await ask(entries)
    except ProviderError:
        connection.send_error(msg["id"], websocket_api.ERR_UNKNOWN_ERROR, "The timetable could not be read")
        return
    connection.send_result(msg["id"], answer)


_TARGET = {vol.Optional("entry_id"): str, vol.Optional("entity_id"): vol.Any(str, [str])}


@websocket_api.websocket_command(
    {
        vol.Required("type"): COMMAND,
        **_TARGET,
        vol.Optional("scope", default=SCOPE_LINES): vol.In((SCOPE_LINES, SCOPE_NETWORK)),
        vol.Optional("lines", default=[]): vol.All([str], vol.Length(max=MAX_LINES)),
    }
)
@websocket_api.async_response
async def _ws_network_map(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    await _reply(hass, connection, msg, lambda e: async_network_map(hass, e, msg["scope"], tuple(msg["lines"])))


@websocket_api.websocket_command({vol.Required("type"): COMMAND_LINES, **_TARGET})
@callback
def _ws_network_lines(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """All the lines of the networks these entries follow, for the card's editor."""
    networks, _ = _followed(_usable(_entries_of(hass, msg))[0])
    connection.send_result(
        msg["id"],
        {
            "lines": [
                {
                    "id": f"{n.provider.key}|{route}",
                    "name": line.short_name,
                    "long_name": line.long_name,
                    "network": n.provider.network_name,
                }
                for n in networks
                for route, line in sorted(n.static.lines.items(), key=lambda item: item[1].short_name.casefold())
            ]
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): COMMAND_TIMES,
        **_TARGET,
        vol.Exclusive("train", "selected"): str,
        vol.Exclusive("stations", "selected"): vol.All([str], vol.Length(min=1, max=MAX_STOPS)),
    }
)
@websocket_api.async_response
async def _ws_network_times(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    await _reply(
        hass, connection, msg, lambda e: async_network_times(hass, e, msg.get("train"), msg.get("stations", []))
    )


def async_setup(hass: HomeAssistant) -> None:
    """Register the commands (once, with the integration)."""
    websocket_api.async_register_command(hass, _ws_network_map)
    websocket_api.async_register_command(hass, _ws_network_lines)
    websocket_api.async_register_command(hass, _ws_network_times)
