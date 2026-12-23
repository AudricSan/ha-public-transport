"""The joining of the departures at the stations of a line into trains (`providers/train_join.py`), by itself."""

from __future__ import annotations

from collections import Counter

from custom_components.public_transport.providers.train_join import MIN_SHARE, Joiner, Node, Place, Way, anchors, pair

NAMES = ("A", "B", "C", "D")


def ways() -> list[Way]:
    stations = [Place(i, f"stop-{name}", name) for i, name in enumerate(NAMES)]
    return [Way("1", 0, stations), Way("2", 1, stations[::-1])]


def departures(place: int, start: int, count: int, dest: str, step: int = 12, offset: int = 3) -> list[Node]:
    """`count` departures from a station, `step` minutes apart, each `offset` minutes after the station before."""
    return [Node(place, start + offset * place + step * n, dest) for n in range(count)]


def english(name: str) -> str:
    return f"en-{name}"


def line(first: list[list[Node] | None], second: list[list[Node] | None] | None = None, **kwargs) -> Joiner:
    nodes = {("1", "weekday"): first}
    if second is not None:
        nodes["2", "weekday"] = second
    return Joiner("L", ways(), nodes, english, **kwargs)


def calls(trip) -> list[tuple[str, int, bool]]:
    return [(call.station, call.departure // 60, call.board) for call in trip.calls]


def test_the_departures_of_neighbouring_stations_are_joined() -> None:
    joiner = line([*(departures(place, 600, 5, "D") for place in range(3)), []])
    result = joiner.join()
    assert (result.joined, result.expected, result.share) == (10, 10, 1.0) and result.share >= MIN_SHARE
    trips = joiner.trips(chained=True)
    assert len(trips) == 5
    first = min(trips, key=lambda trip: trip.calls[0].departure)
    # Joined from station to station; the end of the line shows no arrival when nothing tells the running time.
    assert calls(first) == [("stop-A", 600, True), ("stop-B", 603, True), ("stop-C", 606, True)]
    assert (first.line, first.direction, first.service, first.headsign, first.headsign_en) == (
        "L",
        0,
        "weekday",
        "D",
        "en-D",
    )
    assert first.id == "L-0-weekday-600-0"
    # Not chained: a train of one call for each departure.
    assert len(joiner.trips(chained=False)) == 15


def test_a_station_that_was_not_read_is_not_the_end_of_the_line() -> None:
    lists = [departures(0, 600, 5, "D"), departures(1, 600, 5, "D"), None, None]
    joiner = line(lists)
    result = joiner.join()
    assert (result.joined, result.expected) == (5, 5)
    trips = joiner.trips(chained=True)
    # Joined from A to B, and nothing after B: it is not known where the train goes after the last station read.
    assert sorted(len(trip.calls) for trip in trips) == [2] * 5
    assert all(call.board for trip in trips for call in trip.calls)
    # A station with no departure (`[]`) is the end of the line: the trains that go to it end there, the arrival is
    # estimated from the other way (here, none was read: no arrival).
    ended = line([departures(0, 600, 5, "B"), [], None, None])
    ended.join()
    assert {len(trip.calls) for trip in ended.trips(chained=True)} == {1}


def test_the_arrival_at_the_end_of_the_line_is_estimated_from_the_other_way() -> None:
    # Way 1 goes from A to D (the end: no page), way 2 from D to A and is numbered along itself: D, C, B, A.
    first = [departures(0, 600, 5, "D"), departures(1, 600, 5, "D"), departures(2, 600, 5, "D"), []]
    second: list[list[Node] | None] = [
        [Node(0, 600 + 12 * n, "A") for n in range(5)],
        [Node(1, 604 + 12 * n, "A") for n in range(5)],
        None,
        None,
    ]
    joiner = line(first, second)
    joiner.join()
    trips = sorted((t for t in joiner.trips(chained=True) if t.direction == 0), key=lambda t: t.calls[0].departure)
    # The trains of the other way take 4 minutes from D to C: the train from C takes that, and one minute more.
    assert calls(trips[0]) == [
        ("stop-A", 600, True),
        ("stop-B", 603, True),
        ("stop-C", 606, True),
        ("stop-D", 611, False),
    ]
    assert len(trips) == 5


def test_a_departure_that_leaves_the_line_is_dropped_only_when_asked() -> None:
    # Trains of the next station go on to D, those of this one to a station that is not on the line.
    lists = [
        [Node(0, 600 + 12 * n, "elsewhere") for n in range(4)],
        [Node(1, 603 + 12 * n, "D") for n in range(4)],
        None,
        None,
    ]
    kept, dropped = line(lists), line(lists, drop_leaving=True)
    for joiner in (kept, dropped):
        joiner.join()
    assert len(kept.trips(chained=True)) == 8
    assert len([t for t in dropped.trips(chained=True) if t.calls[0].station == "stop-A"]) == 0


def test_the_pairing_of_departures() -> None:
    assert pair([(0, "x"), (10, "x"), (20, "x")], [(2, "x"), (12, "x"), (22, "x")], (2, 2)) == [0, 1, 2]
    assert pair([(0, "x"), (10, "y")], [(2, "x"), (12, "x")], (2, 2)) == [0, None]
    assert anchors([(0, "x"), (30, "x")], [(2, "x"), (32, "x")]) == Counter({2: 2})
