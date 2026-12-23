"""Trains made of the departures at the stations of a line, for the companies that publish no train numbers.

Some timetables give the departures at each station, in one direction (the subways of Nagoya, Osaka and Kobe), and
no train. This joins the departures from station to station into trains where it is sure of it, and leaves the
others alone:

- between two neighbouring stations, in one direction, on a kind of day, no train overtakes another: the departures at
  the first station and those at the next one go in the same order, the destination is the same, and the time between
  them stays in a narrow range, learned from the data (from the departures that have one possible partner only);
- a departure is joined to its successor only when every complete way to pair the two lists agrees on it; one with no
  sure successor ends its piece: the next station's departure starts another, and no time is made up;
- the arrival of a train at its last station, which shows no departure, is estimated from the running time of the
  trains that go on (at a station in the middle of the line), else of the other direction, and one minute;
- a station whose page was not read (`None` in the lists) is not a station with no departure: the departures before it
  stay as they are, nothing is made up there, and a train is not joined past it;
- the share joined is measured for a line: below `MIN_SHARE` the line is left as departures alone.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter, deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from statistics import median_low
from typing import NamedTuple

from .gtfs_build import Call, PageLine, PageStop, PageTrip

# The ways of a line whose pages show both directions: toward the end of the list of its stations ("1"), toward its
# beginning ("2"), and their GTFS direction.
DIRECTIONS = {"1": 0, "2": 1}
# A line left as departures alone when less than this share of its departures is joined to the next station's.
MIN_SHARE = 0.95
# A departure is the only one within this many minutes of its successor (and the other way round): a sure pair.
ANCHOR_WINDOW = 8
# A departure may be this many minutes sooner or later at the next station than the gaps learned say (the times are
# rounded to the minute).
GAP_SLACK = 1
# The gaps seen in less than this share of the sure pairs are not kept (an oddity of the timetable).
MIN_GAP_SHARE = 0.02


@dataclass(slots=True, eq=False)
class Node:
    """A departure: where it is on the way, its minute and its destination, and what it was joined to."""

    place: int
    minute: int
    dest: str
    # An unmarked departure at the end of a line that goes on to another company: where it goes is not said there.
    wild: bool = False
    next: Node | None = None
    previous: bool = False
    # The train leaves the line at this station (for another line of the network): nobody boards it here.
    leaves: bool = False
    # The estimated arrival after it (the place, the minute), when it is the last of a run.
    arrival: tuple[int, int] | None = None


@dataclass(slots=True)
class Result:
    """What was made of a line: how many departures were joined to the next station's, out of how many."""

    joined: int = 0
    expected: int = 0
    departures: dict[str, int] = field(default_factory=dict)

    @property
    def share(self) -> float:
        return self.joined / self.expected if self.expected else 0.0


class Place(NamedTuple):
    """A station along a way: its code (what tells it from the others of the line), the id of its stop in the
    timetable, and its name (the one the destinations of the departures are written with)."""

    code: int | str
    stop: str
    name: str


@dataclass(frozen=True, slots=True)
class Way:
    """A direction of a line: the company's name for it, its GTFS direction, and the stations along it, in order."""

    key: str
    direction: int
    stations: Sequence[Place]


def anchors(first: list[tuple[int, str]], second: list[tuple[int, str]]) -> Counter[int]:
    """The gaps between a departure and the next station's where each is the only possible partner of the other."""
    gaps: Counter[int] = Counter()
    times_a, times_b = [t for t, _ in first], [t for t, _ in second]
    for t, dest in first:
        low, high = bisect_left(times_b, t), bisect_right(times_b, t + ANCHOR_WINDOW)
        found = [j for j in range(low, high) if second[j][1] == dest]
        if len(found) != 1:
            continue
        u = second[found[0]][0]
        low, high = bisect_left(times_a, u - ANCHOR_WINDOW), bisect_right(times_a, u)
        if sum(1 for k in range(low, high) if first[k][1] == dest) == 1:
            gaps[u - t] += 1
    return gaps


def window(gaps: Counter[int]) -> tuple[int, int] | None:
    """The range of the gaps (less the rare ones), None where there are too few to tell."""
    total = sum(gaps.values())
    if total < 3:
        return None
    kept = [gap for gap, count in gaps.items() if count >= max(1.0, total * MIN_GAP_SHARE)]
    return min(kept), max(kept)


def typical(gaps: Counter[int]) -> int | None:
    return median_low(list(gaps.elements())) if gaps else None


def pair(first: list[tuple[int, str]], second: list[tuple[int, str]], limits: tuple[int, int]) -> list[int | None]:
    """For each departure of `first`, the index of its successor in `second` when every way to pair them (in order,
    the same destination, a time within the window, the gaps seen less `GAP_SLACK` and more) gives it that one: the
    earliest and the latest successors that keep the order are the same. None otherwise, also for one that has no
    possible successor."""
    low, high = limits[0] - GAP_SLACK, limits[1] + GAP_SLACK
    size = len(second)
    earliest: list[int | None] = []
    start = 0
    for t, dest in first:
        j = start
        while j < size and (second[j][0] < t + low or (second[j][0] <= t + high and second[j][1] != dest)):
            j += 1
        found = j < size and second[j][0] <= t + high
        earliest.append(j if found else None)
        start = j + 1 if found else start
    latest: list[int | None] = []
    stop = size - 1
    for t, dest in reversed(first):
        j = stop
        while j >= 0 and (second[j][0] > t + high or (second[j][0] >= t + low and second[j][1] != dest)):
            j -= 1
        found = j >= 0 and second[j][0] >= t + low
        latest.append(j if found else None)
        stop = j - 1 if found else stop
    latest.reverse()
    return [a if a == b else None for a, b in zip(earliest, latest, strict=True)]


@dataclass(slots=True)
class _Plan:
    """What happens to the departures of a station at the next one, in one way on one kind of day."""

    here: list[Node]
    there: list[Node]
    ending: list[Node] = field(default_factory=list)  # the trains that end their run at the next station
    going: list[Node] = field(default_factory=list)  # those that go on to a departure there
    leaving: list[Node] = field(default_factory=list)  # those that leave the line (their destination is elsewhere)
    first: list[tuple[int, str]] = field(default_factory=list)
    second: list[tuple[int, str]] = field(default_factory=list)


class Joiner:
    """The departures of a line joined into trains (see the module's text).

    `nodes` are the departures at each place of each way on each kind of day (a list for each station of the way,
    in order: `None` for a station whose page was not read). `loop` is a line that runs in a circle. `drop_leaving`:
    a departure that leaves the line at the next station, with nothing before it, is left out (the line it goes on to
    has it)."""

    def __init__(  # noqa: PLR0913
        self,
        line: str,
        ways: Sequence[Way],
        nodes: Mapping[tuple[str, str], list[list[Node] | None]],
        english: Callable[[str], str],
        *,
        loop: bool = False,
        drop_leaving: bool = False,
    ) -> None:
        self.line, self.loop, self.drop_leaving, self.english = line, loop, drop_leaving, english
        self.ways = {way.key: way for way in ways}
        self.names = {place.name for way in ways for place in way.stations}
        self.nodes = dict(nodes)
        self.gaps: dict[tuple[str, str, int], Counter[int]] = {}

    def _pairs(self, way: str) -> list[tuple[int, int]]:
        count = len(self.ways[way].stations)
        return [(p, (p + 1) % count) for p in range(count if self.loop else count - 1)]

    def _plan(self, way: str, day: str, place: int, following: int) -> _Plan:
        lists = self.nodes[way, day]
        plan = _Plan(lists[place] or [], lists[following] or [])
        next_name = self.ways[way].stations[following].name
        if not plan.there and not self.loop:
            # The next station has no departure this way: the line ends there, and the trains end their run with it.
            plan.ending = list(plan.here)
            return plan
        explicit = {n.dest for n in plan.there if not n.wild}
        wild = any(n.wild for n in plan.there)
        for node in plan.here:
            if node.dest == next_name:
                plan.ending.append(node)
            elif node.dest in explicit or node.dest in self.names or wild:
                plan.going.append(node)
            else:
                plan.leaving.append(node)
        # A wild departure takes any destination that the departures there do not name and the line has not.
        plan.first = [
            (n.minute, "" if wild and n.dest not in explicit and n.dest not in self.names else n.dest)
            for n in plan.going
        ]
        plan.second = [(n.minute, "" if n.wild else n.dest) for n in plan.there]
        return plan

    def _arrival(self, way: str, day: str, place: int, node: Node, *, ending: bool) -> None:
        """The estimated arrival of a train that ends at the next station: after the time the trains that go on take
        (at a station in the middle of the line), else after the time of the other way's, and one minute (the end)."""
        path = [place.code for place in self.ways[way].stations]
        following = (place + 1) % len(path)
        gap = None if ending else typical(self.gaps.get((way, day, place), Counter()))
        if gap is None:
            other = next((w for w in self.ways if w != way), None)
            back = [place.code for place in self.ways[other].stations] if other else []
            where = back.index(path[following]) if path[following] in back else -1
            if where >= 0 and where + 1 < len(back) and back[where + 1] == path[place]:
                gap = typical(self.gaps.get((other, day, where), Counter()))
                gap = None if gap is None else gap + 1
        if gap is not None:
            node.arrival = (following, node.minute + gap)

    def join(self) -> Result:
        result = Result()
        plans: dict[tuple[str, str, int], _Plan] = {}
        for way, day in self.nodes:
            lists = self.nodes[way, day]
            for place, following in self._pairs(way):
                # A station not read has no departures to join: it is not the end of the line.
                if lists[place] is None or lists[following] is None:
                    continue
                plan = self._plan(way, day, place, following)
                plans[way, day, place] = plan
                self.gaps[way, day, place] = anchors(plan.first, plan.second)
        for (way, day, place), plan in plans.items():
            ends_the_line = not plan.there and not self.loop
            for node in plan.ending:
                self._arrival(way, day, place, node, ending=ends_the_line)
            for node in plan.leaving:
                node.leaves = True
            result.expected += len(plan.going)
            limits = window(self.gaps[way, day, place])
            if limits is None or not plan.going:
                continue
            found = pair(plan.first, plan.second, limits)
            for node, index in zip(plan.going, found, strict=True):
                if index is not None and not plan.there[index].previous:
                    node.next, plan.there[index].previous = plan.there[index], True
                    result.joined += 1
        for (_, day), lists in self.nodes.items():
            result.departures[day] = result.departures.get(day, 0) + sum(len(items or ()) for items in lists)
        return result

    def trips(self, *, chained: bool) -> list[PageTrip]:
        """The trains: each chain of joined departures, from one that has no predecessor (a loop's is cut where it
        comes back to a station); or each departure alone. With `drop_leaving`, a departure of a train that leaves the
        line there, with nothing before it, is left out: the other line has it."""
        trips: list[PageTrip] = []
        for (way, day), lists in self.nodes.items():
            pending = deque(n for items in lists for n in items or () if not (chained and n.previous))
            while pending:
                node = pending.popleft()
                chain, visited, cut = [node], {node.place}, None
                while chained and node.next is not None:
                    if node.next.place in visited:
                        cut = node.next
                        pending.append(cut)
                        break
                    node = node.next
                    chain.append(node)
                    visited.add(node.place)
                if len(chain) > 1 or not (chain[0].leaves and self.drop_leaving):
                    trips.append(self._trip(self.ways[way], day, chain, cut, chained))
        return trips

    def _trip(self, way: Way, day: str, chain: list[Node], cut: Node | None, chained: bool) -> PageTrip:
        stations = way.stations
        calls = [Call(stations[n.place].stop, n.minute * 60, n.minute * 60) for n in chain]
        last = chain[-1]
        if last.leaves:
            calls[-1] = Call(calls[-1].station, calls[-1].arrival, calls[-1].departure, board=False)
        elif cut is not None:
            # Back at a station of its run (a loop): the train is the next trip's from there, and this one ends in it.
            calls.append(Call(stations[cut.place].stop, cut.minute * 60, cut.minute * 60, board=False))
        elif chained and last.arrival is not None:
            place, minute = last.arrival
            calls.append(Call(stations[place].stop, minute * 60, minute * 60, board=False))
        return PageTrip(
            id=f"{self.line}-{way.direction}-{day}-{chain[0].minute}-{stations[chain[0].place].code}",
            line=self.line,
            service=day,
            headsign=chain[0].dest,
            headsign_en=self.english(chain[0].dest),
            number="",
            direction=way.direction,
            calls=calls,
        )


def trips_of_line(
    line: PageLine,
    names: Mapping[str, str],
    departures: Callable[[str, int, PageStop, str], list[Node] | None],
    days: Mapping[str, str],
    english: Callable[[str], str],
) -> list[PageTrip]:
    """The trains of a line with two ways. `names` are the stations' names (as the destinations are written) by id;
    `days` the name of each kind of day the pages have; `departures(way, place, stop, kind)` the departures at a stop
    of a way on a kind of day (`None`: its page was not read). A line joined below `MIN_SHARE` is left as departures
    alone."""
    ordered = (("1", line.stops), ("2", line.stops[::-1]))
    ways = [
        Way(key, DIRECTIONS[key], [Place(stop.station, stop.station, names[stop.station]) for stop in stops])
        for key, stops in ordered
    ]
    nodes = {
        (key, day): [departures(key, place, stop, kind) for place, stop in enumerate(stops)]
        for key, stops in ordered
        for kind, day in days.items()
    }
    joiner = Joiner(line.id, ways, nodes, english)
    return joiner.trips(chained=joiner.join().share >= MIN_SHARE)
