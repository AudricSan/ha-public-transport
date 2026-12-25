"""The journey engine alone: connections, changes, walks, several networks, real time, the stations."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from custom_components.public_transport import journeys as engine
from custom_components.public_transport.entity import JourneyEntity
from custom_components.public_transport.providers.gtfs_rt import STOP_SKIPPED, StopTimeUpdate, TripUpdate

from .journey_data import ZONE, write

TOKYO = ZoneInfo(ZONE)
NOW = datetime(2026, 3, 10, 8, 0, tzinfo=TOKYO)  # a Tuesday
# Stops far apart, along a meridian (0.05 degrees are about 5.5 km); and a few metres of latitude for the walks.
LAT, LON = 35.0, 139.0


def stop(name: str, rank: float, east: float = 0) -> tuple[str, float, float]:
    return name, LAT + rank * 0.05, LON + east


STOPS = {k: stop(k.title() * 3, i) for i, k in enumerate("ABCDEF")}


def build(tmp_path: Path, key: str, trips: dict, stops: dict | None = None, **kwargs) -> engine.Network:
    """A network of trips written as trip id -> (line, service, headsign, [(stop, call), ...])."""
    static = write(tmp_path / key, stops or STOPS, trips, **kwargs)
    return engine.Network(key, key, static, TOKYO, static.zip_version())


def go(networks, origin, destination, *, now=NOW, updates=None, count=5, **kwargs):
    """The journeys from one stop to another, each as the places and times of its legs."""
    ends = ([(k, s) for k, s in origin], [(k, s) for k, s in destination])
    found = engine.plan(networks, updates or {}, *ends, now, count=count, **kwargs)
    return [shape(j) for j in found]


def shape(journey: engine.Journey) -> list[tuple[str, str, str, str, str]]:
    return [
        (
            leg.line.short_name if leg.line else "walk",
            leg.origin,
            leg.destination,
            f"{leg.departure:%H:%M}",
            f"{leg.arrival:%H:%M}",
        )
        for leg in journey.legs
    ]


def at(*pairs: str) -> list[tuple[str, str]]:
    return [(k, s) for k, _, s in (p.partition(":") for p in pairs)]


def train(stop_id: str, text: str) -> tuple[str, str]:
    return stop_id, text


def update(trip_id: str, *stops: StopTimeUpdate, relationship: int = 0, delay: int | None = None) -> TripUpdate:
    return TripUpdate(
        trip_id=trip_id, start_date="20260310", relationship=relationship, delay=delay, stop_time_updates=list(stops)
    )


def late(sequence: int, seconds: int) -> StopTimeUpdate:
    return StopTimeUpdate(stop_sequence=sequence, arrival_delay=seconds, departure_delay=seconds)


AAA, BBB, CCC, DDD = (STOPS[k][0] for k in "ABCD")


# ── Trains and changes ────────────────────────────────────────────────────────────────────────────────────────────
def test_a_direct_train_is_one_leg_whatever_the_stops_between(tmp_path) -> None:
    net = build(
        tmp_path,
        "n1",
        {
            "t1": ("L1", "DAILY", "Dddd", [("A", "08:10"), ("B", "08:20"), ("C", "08:30"), ("D", "08:40")]),
            "t2": ("L1", "DAILY", "Dddd", [("A", "08:30"), ("B", "08:40"), ("C", "08:50"), ("D", "09:00")]),
        },
    )
    found = go([net], at("n1:A"), at("n1:D"))
    assert found == [[("L1", AAA, DDD, "08:10", "08:40")], [("L1", AAA, DDD, "08:30", "09:00")]]
    # A stop in the middle is a destination too, and a train never goes back.
    assert go([net], at("n1:B"), at("n1:C"))[0] == [("L1", BBB, CCC, "08:20", "08:30")]
    assert go([net], at("n1:D"), at("n1:A")) == []


def test_a_change_between_two_lines_of_a_network(tmp_path) -> None:
    net = build(
        tmp_path,
        "n1",
        {
            "t1": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:20")]),
            "t2": ("L2", "DAILY", "Ccc", [("B", "08:25"), ("C", "08:40")]),
        },
    )
    [journey] = engine.plan([net], {}, at("n1:A"), at("n1:C"), NOW, count=3)
    assert shape(journey) == [("L1", AAA, BBB, "08:10", "08:20"), ("L2", BBB, CCC, "08:25", "08:40")]
    assert (journey.changes, journey.minutes) == (1, 30)
    assert journey.departure == datetime(2026, 3, 10, 8, 10, tzinfo=TOKYO)


def test_a_change_takes_a_minute_at_least(tmp_path) -> None:
    """Arriving at 08:20:00, a train at 08:21:00 is caught; one at 08:20:59 is missed and the next one is taken."""

    def world(name: str, onward: str):
        (tmp_path / name).mkdir()
        return build(
            tmp_path / name,
            "n1",
            {
                "t1": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:20:00")]),
                "onward": ("L2", "DAILY", "Ccc", [("B", onward), ("C", "08:30")]),
                "next": ("L3", "DAILY", "Ccc", [("B", "08:35"), ("C", "08:45")]),
            },
        )

    [caught] = go([world("caught", "08:21:00")], at("n1:A"), at("n1:C"), count=1)
    assert [leg[0] for leg in caught] == ["L1", "L2"]
    [missed] = go([world("missed", "08:20:59")], at("n1:A"), at("n1:C"), count=1)
    assert [(leg[0], leg[3]) for leg in missed] == [("L1", "08:10"), ("L3", "08:35")]


def test_the_simpler_journey_wins_unless_the_other_arrives_much_sooner(tmp_path) -> None:
    def world(name: str, change_arrival: str):
        (tmp_path / name).mkdir()
        return build(
            tmp_path / name,
            "n1",
            {
                "direct": ("L1", "DAILY", "Ddd", [("A", "08:10"), ("D", "08:40")]),
                "first": ("L2", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:15")]),
                "second": ("L3", "DAILY", "Ddd", [("B", "08:20"), ("D", change_arrival)]),
            },
        )

    # Four minutes sooner for one change: the direct train.
    assert [leg[0] for leg in go([world("four", "08:36")], at("n1:A"), at("n1:D"))[0]] == ["L1"]
    # Ten minutes sooner: worth the change.
    assert [leg[0] for leg in go([world("ten", "08:30")], at("n1:A"), at("n1:D"))[0]] == ["L2", "L3"]


def test_five_minutes_a_change_is_a_tie_the_simpler_journey_wins(tmp_path) -> None:
    """Arriving 08:35 with a change counts 08:40, as the direct train arriving then does: the direct train."""
    net = build(
        tmp_path,
        "n1",
        {
            "first": ("L1", "DAILY", "Bbb", [("A", "08:00"), ("B", "08:05")]),
            "second": ("L2", "DAILY", "Ddd", [("B", "08:06"), ("D", "08:35")]),
            "direct": ("L3", "DAILY", "Ddd", [("A", "08:10"), ("D", "08:40")]),
        },
    )
    assert go([net], at("n1:A"), at("n1:D"), count=1) == [[("L3", AAA, DDD, "08:10", "08:40")]]


def test_the_latest_departure_for_the_same_arrival(tmp_path) -> None:
    """Two trains to the change reach the same onward train: the later one is shown."""
    net = build(
        tmp_path,
        "n1",
        {
            "early": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:20")]),
            "late": ("L1", "DAILY", "Bbb", [("A", "08:15"), ("B", "08:25")]),
            "onward": ("L2", "DAILY", "Ccc", [("B", "08:30"), ("C", "08:45")]),
        },
    )
    [journey] = engine.plan([net], {}, at("n1:A"), at("n1:C"), NOW, count=1)
    assert shape(journey)[0][3] == "08:15"


def test_successive_journeys_in_order_without_repeats_or_dominated_ones(tmp_path) -> None:
    net = build(
        tmp_path,
        "n1",
        {f"t{i}": ("L1", "DAILY", "Bbb", [("A", f"08:{10 + 10 * i}"), ("B", f"08:{15 + 10 * i}")]) for i in range(4)}
        | {"slow": ("L2", "DAILY", "Bbb", [("A", "08:11"), ("B", "08:50")])},
    )
    found = go([net], at("n1:A"), at("n1:B"), count=10)
    departures = [j[0][3] for j in found]
    assert departures == sorted(set(departures))
    # The slow train leaves a minute after the first fast one and arrives long after it: beaten, never shown.
    assert "L2" not in {leg[0] for j in found for leg in j}
    assert departures == ["08:10", "08:20", "08:30", "08:40"]


def test_no_journey(tmp_path) -> None:
    net = build(tmp_path, "n1", {"t1": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:20")])})
    assert go([net], at("n1:A"), at("n1:E")) == []
    assert go([net], at("n1:A"), at("n1:A")) == []
    assert go([net], [], at("n1:B")) == []
    # A station of a network that is not there is not a stop.
    assert go([net], at("n9:A"), at("n1:B")) == []


# ── The timetable's oddities ──────────────────────────────────────────────────────────────────────────────────────
def test_an_express_train_passes_stops_without_times(tmp_path) -> None:
    net = build(
        tmp_path,
        "n1",
        {
            "express": ("L1", "DAILY", "Ddd", [("A", "08:10"), ("B", ""), ("C", ""), ("D", "08:30")]),
            "local": ("L2", "DAILY", "Ddd", [("A", "08:12"), ("B", "08:22"), ("C", "08:32"), ("D", "08:42")]),
        },
    )
    assert go([net], at("n1:A"), at("n1:D"), count=1) == [[("L1", AAA, DDD, "08:10", "08:30")]]
    # The express never serves B: only the local train does.
    [found] = go([net], at("n1:A"), at("n1:B"), count=1)
    assert found == [("L2", AAA, BBB, "08:12", "08:22")]


def test_a_call_with_one_time_uses_it_for_both(tmp_path) -> None:
    net = build(
        tmp_path,
        "n1",
        {
            "t1": ("L1", "DAILY", "Ccc", [("A", "/08:10"), ("B", "08:20/"), ("C", "08:30")]),
            "t2": ("L2", "DAILY", "Ddd", [("B", "/08:25"), ("D", "08:40")]),
        },
    )
    assert go([net], at("n1:A"), at("n1:D"), count=1) == [
        [("L1", AAA, BBB, "08:10", "08:20"), ("L2", BBB, DDD, "08:25", "08:40")]
    ]


def test_boarding_and_alighting_can_be_forbidden_while_the_train_goes_on(tmp_path) -> None:
    net = build(
        tmp_path,
        "n1",
        {"t1": ("L1", "DAILY", "Ddd", [("A", "08:10"), ("B", "08:20!p"), ("C", "08:30!d"), ("D", "08:40")])},
    )
    assert go([net], at("n1:A"), at("n1:D"), count=1) == [[("L1", AAA, DDD, "08:10", "08:40")]]
    assert go([net], at("n1:B"), at("n1:D")) == []
    assert go([net], at("n1:A"), at("n1:C")) == []
    assert go([net], at("n1:A"), at("n1:B"), count=1) == [[("L1", AAA, BBB, "08:10", "08:20")]]


def test_a_train_after_midnight_is_found_from_the_day_before(tmp_path) -> None:
    net = build(tmp_path, "n1", {"night": ("L1", "DAILY", "Bbb", [("A", "25:10"), ("B", "25:30")])})
    now = datetime(2026, 3, 11, 0, 30, tzinfo=TOKYO)
    assert go([net], at("n1:A"), at("n1:B"), now=now) == [[("L1", AAA, BBB, "01:10", "01:30")]]
    # Seen from the evening, it is the next day's night: still tomorrow's 01:10 (within the day ahead).
    evening = datetime(2026, 3, 10, 22, 0, tzinfo=TOKYO)
    assert go([net], at("n1:A"), at("n1:B"), now=evening, count=1) == [[("L1", AAA, BBB, "01:10", "01:30")]]


def test_nothing_within_three_hours_looks_a_day_ahead(tmp_path) -> None:
    net = build(tmp_path, "n1", {"t1": ("L1", "DAILY", "Bbb", [("A", "06:00"), ("B", "06:10")])})
    now = datetime(2026, 3, 10, 22, 0, tzinfo=TOKYO)
    [found] = go([net], at("n1:A"), at("n1:B"), now=now, count=1)
    assert found[0][3:] == ("06:00", "06:10")
    # Never more than a day ahead.
    assert go([net], at("n1:A"), at("n1:B"), now=now, count=1, lookahead=timedelta(hours=7)) == []


def test_a_night_spent_waiting_is_no_journey(tmp_path) -> None:
    """The only train on from the change leaves at 08:00 the next morning: a day long is not a journey."""
    net = build(
        tmp_path,
        "n1",
        {
            "t1": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:20")]),
            "t2": ("L2", "DAILY", "Ccc", [("B", "32:00"), ("C", "32:10")]),
        },
    )
    assert go([net], at("n1:A"), at("n1:C")) == []
    assert go([net], at("n1:A"), at("n1:B"), count=1) == [[("L1", AAA, BBB, "08:10", "08:20")]]


def test_a_holiday_runs_the_services_of_its_calendar_dates(tmp_path) -> None:
    trips = {
        "week": ("L1", "WEEKDAY", "Bbb", [("A", "08:10"), ("B", "08:20")]),
        "holiday": ("L1", "HOLIDAY", "Bbb", [("A", "08:40"), ("B", "08:50")]),
    }
    net = build(
        tmp_path,
        "n1",
        trips,
        extra_services={"HOLIDAY": "0000000"},
        exceptions=("WEEKDAY,20260310,2", "HOLIDAY,20260310,1"),
    )
    assert go([net], at("n1:A"), at("n1:B"), count=1) == [[("L1", AAA, BBB, "08:40", "08:50")]]
    # The next day is a plain one.
    tomorrow = NOW + timedelta(days=1)
    assert go([net], at("n1:A"), at("n1:B"), now=tomorrow, count=1) == [[("L1", AAA, BBB, "08:10", "08:20")]]


# ── Walks ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_two_networks_with_the_same_ids_meet_only_where_they_stand(tmp_path) -> None:
    """Both have a stop "B" and a trip "t1": they are told apart, and join by a walk when the stops are close."""
    close = {"B": STOPS["B"], "C": STOPS["C"]}
    one = build(tmp_path, "n1", {"t1": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:20")])})
    two = build(tmp_path, "n2", {"t1": ("L9", "DAILY", "Ccc", [("B", "08:30"), ("C", "08:45")])}, stops=close)
    [found] = go([one, two], at("n1:A"), at("n2:C"), count=1)
    assert found == [
        ("L1", AAA, BBB, "08:10", "08:20"),
        ("walk", BBB, BBB, "08:20", "08:22"),
        ("L9", BBB, CCC, "08:30", "08:45"),
    ]
    # The same ids a few kilometres away are another stop.
    away = {"B": stop("Bbb far", 9), "C": STOPS["C"]}
    far = build(tmp_path, "n3", {"t1": ("L9", "DAILY", "Ccc", [("B", "08:30"), ("C", "08:45")])}, stops=away)
    assert go([one, far], at("n1:A"), at("n3:C")) == []


def test_a_walk_between_other_stops_and_the_arrival_by_foot(tmp_path) -> None:
    """The change walks 300 m; the arrival is reached on foot after the train, out of the chosen station."""
    stops = {
        "A": stop(AAA, 0),
        "B": stop(BBB, 1),
        "B2": ("Other", LAT + 0.05 + 0.0027, LON),
        "C": stop(CCC, 3),
        "X": stop("Xxx", 6),
        "Y": ("Yyy", LAT + 0.3 + 0.003, LON),
    }
    net = build(
        tmp_path,
        "n1",
        {
            "t1": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:20")]),
            "t2": ("L2", "DAILY", "Ccc", [("B2", "08:30"), ("C", "08:45")]),
            "t3": ("L3", "DAILY", "Xxx", [("C", "08:50"), ("X", "09:00")]),
            # Y is a stop of the network only if a train calls there.
            "t4": ("L4", "DAILY", "Xxx", [("Y", "06:00"), ("X", "06:10")]),
        },
        stops=stops,
    )
    [found] = go([net], at("n1:A"), at("n1:Y"), count=1)
    assert [leg[0] for leg in found] == ["L1", "walk", "L2", "L3", "walk"]
    walk = found[1]
    # 120 s and 300 m at a metre per second: 7 minutes.
    assert (walk[1], walk[2], walk[3], walk[4]) == (BBB, "Other", "08:20", "08:27")
    assert found[-1][1:3] == ("Xxx", "Yyy")


def test_a_walk_out_of_the_origin_station_leaves_as_late_as_it_can(tmp_path) -> None:
    stops = {"A": stop(AAA, 0), "A2": ("Near", LAT + 0.0027, LON), "B": stop(BBB, 1)}
    trips = {
        "t1": ("L1", "DAILY", "Bbb", [("A2", "08:30"), ("B", "08:40")]),
        # A is a stop of the network only if a train calls there.
        "t0": ("L0", "DAILY", "Bbb", [("A", "06:00"), ("B", "06:10")]),
    }
    net = build(tmp_path, "n1", trips, stops=stops)
    [found] = go([net], at("n1:A"), at("n1:B"), count=1)
    assert found[0] == ("walk", AAA, "Near", "08:23", "08:30")
    assert found[1][3:] == ("08:30", "08:40")


def test_two_walks_never_follow_each_other(tmp_path) -> None:
    """P and Q are 350 m apart, as Q and R: P to R, 700 m, is no walk, and no two walks make it one."""
    stops = {
        "A": stop(AAA, 0),
        "P": ("Pee", LAT + 0.05, LON),
        "Q": ("Que", LAT + 0.05 + 0.0032, LON),
        "R": ("Arr", LAT + 0.05 + 0.0064, LON),
        "C": stop(CCC, 3),
        "E": stop("Eee", 4),
    }
    net = build(
        tmp_path,
        "n1",
        {
            "t1": ("L1", "DAILY", "Pee", [("A", "08:10"), ("P", "08:20")]),
            "t2": ("L2", "DAILY", "Ccc", [("R", "08:40"), ("C", "08:50")]),
            "t3": ("L3", "DAILY", "Eee", [("Q", "06:00"), ("E", "06:10")]),
        },
        stops=stops,
    )
    assert go([net], at("n1:A"), at("n1:C")) == []


def test_stations_of_the_same_name_far_apart_stay_two(tmp_path) -> None:
    statics = [
        _static(tmp_path, "n1", {"P1": ("Central", LAT, LON), "P2": ("Central", LAT + 0.004, LON)}),
        _static(
            tmp_path,
            "n2",
            {"P3": ("Central", LAT, LON + 0.002), "P4": ("Central", LAT + 0.2, LON), "P5": ("Elsewhere", LAT, LON)},
        ),
    ]
    stations = engine.station_groups(statics)
    by_stops = {s.stops: s for s in stations}
    # Within 800 m, two networks included: one station; 20 km away: another one; another name: another one.
    joined = by_stops[(("n1", "P1"), ("n1", "P2"), ("n2", "P3"))]
    assert (("n2", "P4"),) in by_stops
    assert (("n2", "P5"),) in by_stops
    assert len(stations) == 3
    assert (joined.name, joined.networks, joined.lines) == ("Central", ("n1", "n2"), ("L1",))
    assert [s.stops for s in engine.search_stations(stations, "CENTRAL")] == [joined.stops, (("n2", "P4"),)]
    assert engine.search_stations(stations, "") == []
    assert engine.search_stations(stations, "central nowhere") == []


def _static(tmp_path: Path, key: str, stops: dict[str, tuple[str, float, float]]):
    trips = {f"t{i}": ("L1", "DAILY", "x", [(sid, "08:00"), (sid, "08:10")]) for i, sid in enumerate(stops)}
    return key, write(tmp_path / key, stops, trips)


# ── A train that goes on on another network ─────────────────────────────────────────────────────────────────────────
def _hand_over(
    tmp_path: Path,
    *,
    second: str = "08:35",
    numbers: tuple[str, str] = ("740", "740"),
    first_goes_on: bool = False,
    second_begins_here: bool = True,
    headsign: str = "Ccc",
) -> list[engine.Network]:
    """n1 runs A to B (08:30) as "t1" toward `headsign`, n2 runs B (next to n1's, same name) to C as "t1", and "later"
    at 09:00 (no number).
    The second begins at B at `second`, unless it begins at Z before; the first goes on to D when asked."""
    tmp_path.mkdir(exist_ok=True)
    stops = {"B": (BBB, LAT + 0.05 + 0.0027, LON), "C": STOPS["C"], "Z": stop("Zzz", 9)}
    first = [("A", "08:10"), ("B", "08:30")] + ([("D", "08:40")] if first_goes_on else [])
    onward = [("B", second), ("C", "08:50")]
    if not second_begins_here:
        onward = [("Z", "08:20"), *onward]
    one = build(tmp_path, "n1", {"t1": ("L1", "DAILY", headsign, first)}, numbers={"t1": numbers[0]})
    two = build(
        tmp_path,
        "n2",
        {"t1": ("L2", "DAILY", "Ccc", onward), "later": ("L2", "DAILY", "Ccc", [("B", "09:00"), ("C", "09:20")])},
        stops=stops,
        numbers={"t1": numbers[1]},
    )
    return [one, two]


def test_the_same_train_going_on_to_another_network_is_one_leg_and_no_change(tmp_path) -> None:
    [journey, *_] = engine.plan(_hand_over(tmp_path), {}, at("n1:A"), at("n2:C"), NOW, count=3)
    assert shape(journey) == [("L1", AAA, CCC, "08:10", "08:50")]
    assert (journey.changes, journey.minutes, len(journey.legs)) == (0, 40, 1)
    [leg] = journey.trains
    # The first run's network and line, the direction and the arrival of the last one.
    assert (leg.network, leg.line_id, leg.train_number, leg.direction) == ("n1", "n1|L1", "740", "Ccc")
    assert [(part.network, part.origin, part.destination) for part in leg.parts] == [
        ("n1", AAA, BBB),
        ("n2", BBB, CCC),
    ]


def test_a_gap_up_to_the_window_is_the_same_train_a_longer_one_is_not(tmp_path) -> None:
    [journey, *_] = engine.plan(_hand_over(tmp_path / "ten", second="08:40"), {}, at("n1:A"), at("n2:C"), NOW, count=1)
    assert shape(journey) == [("L1", AAA, CCC, "08:10", "08:50")]
    # Eleven minutes after: another train, so a walk and the next one.
    [journey, *_] = engine.plan(
        _hand_over(tmp_path / "eleven", second="08:41"), {}, at("n1:A"), at("n2:C"), NOW, count=1
    )
    assert [leg[0] for leg in shape(journey)] == ["L1", "walk", "L2"]
    assert journey.changes == 1


def test_trains_with_other_numbers_or_none_are_not_the_same_train(tmp_path) -> None:
    for name, numbers in (("other", ("740", "742")), ("none", ("", "")), ("one", ("740", ""))):
        networks = _hand_over(tmp_path / name, numbers=numbers)
        [journey, *_] = engine.plan(networks, {}, at("n1:A"), at("n2:C"), NOW, count=1)
        # A walk of 7 minutes does not catch the 08:35: the 09:00 is taken, with a change.
        assert [leg[0] for leg in shape(journey)] == ["L1", "walk", "L2"], name
        assert (journey.changes, f"{journey.arrival:%H:%M}") == (1, "09:20"), name


def test_trains_of_one_number_and_other_names_are_not_the_same_train(tmp_path) -> None:
    # A Sonic 2 that ends where a Nozomi 2 begins: two trains.
    networks = _hand_over(tmp_path, headsign="Limited Express Sonic Bbb")
    [journey, *_] = engine.plan(networks, {}, at("n1:A"), at("n2:C"), NOW, count=1)
    assert [leg[0] for leg in shape(journey)] == ["L1", "walk", "L2"]
    # The type of a train is no name: "Shinkansen Sakura" and "Sakura" are one.
    assert engine._train_names("Shinkansen Sakura Shin-Ōsaka") == {"sakura", "shin-osaka"}
    assert engine._train_names("新幹線さくら 新大阪") == engine._train_names("さくら 新大阪")
    assert not engine._train_names("Limited Express 12")


def test_a_train_must_end_where_the_other_begins(tmp_path) -> None:
    # The first goes on past B: it does not end there.
    [journey, *_] = engine.plan(
        _hand_over(tmp_path / "goes_on", first_goes_on=True), {}, at("n1:A"), at("n2:C"), NOW, count=1
    )
    assert [leg[0] for leg in shape(journey)] == ["L1", "walk", "L2"]
    # The second begins before B (at Z): it does not begin there.
    [journey, *_] = engine.plan(
        _hand_over(tmp_path / "begins_before", second_begins_here=False), {}, at("n1:A"), at("n2:C"), NOW, count=1
    )
    assert [leg[0] for leg in shape(journey)] == ["L1", "walk", "L2"]
    assert journey.changes == 1


def test_a_train_going_on_counts_one_train_among_the_changes(tmp_path) -> None:
    networks = _hand_over(tmp_path)
    # A first train to A (n1), then the train that goes on: one change.
    extra = build(tmp_path, "n3", {"t0": ("L0", "DAILY", "Aaa", [("E", "07:50"), ("A", "08:00")])}, stops=STOPS)
    # n3 has A and E too: A of n3 and of n1 are the same place, a walk of 2 minutes.
    [journey, *_] = engine.plan([*networks, extra], {}, at("n3:E"), at("n2:C"), NOW, count=1)
    assert [leg[0] for leg in shape(journey)] == ["L0", "walk", "L1"]
    assert journey.changes == 1 and len(journey.trains) == 2


def test_two_runs_of_a_network_with_the_same_number_are_not_joined(tmp_path) -> None:
    net = build(
        tmp_path,
        "n1",
        {
            "t1": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:30")]),
            "t2": ("L2", "DAILY", "Ccc", [("B", "08:35"), ("C", "08:50")]),
        },
        numbers={"t1": "740", "t2": "740"},
    )
    [journey] = engine.plan([net], {}, at("n1:A"), at("n1:C"), NOW, count=1)
    assert shape(journey) == [("L1", AAA, BBB, "08:10", "08:30"), ("L2", BBB, CCC, "08:35", "08:50")]
    assert journey.changes == 1 and all(not leg.runs for leg in journey.trains)


def test_a_delay_that_passes_the_departure_of_the_next_run_breaks_the_join(tmp_path) -> None:
    networks = _hand_over(tmp_path)
    # Three minutes late at B (08:33): the 08:35 of the other network still leaves after it.
    updates = {"n1": {"t1": update("t1", late(2, 180))}}
    [journey, *_] = engine.plan(networks, updates, at("n1:A"), at("n2:C"), NOW, count=1)
    assert shape(journey) == [("L1", AAA, CCC, "08:10", "08:50")]
    assert journey.trains[0].realtime is True
    # Six minutes late (08:36): it is not waited for, and the 09:00 is taken.
    updates = {"n1": {"t1": update("t1", late(2, 360))}}
    [journey, *_] = engine.plan(networks, updates, at("n1:A"), at("n2:C"), NOW, count=1)
    assert [leg[0] for leg in shape(journey)] == ["L1", "walk", "L2"]
    assert f"{journey.arrival:%H:%M}" == "09:20"


def test_the_runs_of_a_leg_that_goes_on_are_all_listed_in_the_attributes() -> None:
    first = engine.Leg("train", "A", "B", NOW, NOW, network="n1", line_id="n1|L1", direction="x", realtime=False)
    second = engine.Leg("train", "B", "C", NOW, NOW, network="n2", line_id="n2|L2", direction="y", realtime=True)
    leg = replace(first, destination="C", runs=(first, second))
    assert [part.network for part in leg.parts] == ["n1", "n2"] and first.parts == (first,)
    entity = SimpleNamespace(coordinator=SimpleNamespace(network_names={"n1": "One", "n2": "Two"}))
    assert JourneyEntity.leg_dict(entity, leg)["network"] == "One, Two"
    assert JourneyEntity.leg_dict(entity, first)["network"] == "One"
    assert JourneyEntity.line_ids([engine.Journey((leg,))]) == ["n1|L1", "n2|L2"]


# ── Real time ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _connection_world(tmp_path: Path) -> engine.Network:
    return build(
        tmp_path,
        "n1",
        {
            "t1": ("L1", "DAILY", "Bbb", [("A", "08:10"), ("B", "08:20")]),
            "t2": ("L2", "DAILY", "Ccc", [("B", "08:22"), ("C", "08:40")]),
            "t3": ("L2", "DAILY", "Ccc", [("B", "08:32"), ("C", "08:50")]),
        },
    )


def test_a_delay_that_breaks_the_change_changes_the_journey(tmp_path) -> None:
    net = _connection_world(tmp_path)
    on_time = go([net], at("n1:A"), at("n1:C"), count=1)
    assert [leg[3:] for leg in on_time[0]] == [("08:10", "08:20"), ("08:22", "08:40")]
    # Three minutes late at B: the 08:22 is gone, the 08:32 is the one.
    updates = {"n1": {"t1": update("t1", late(2, 180))}}
    [journey] = engine.plan([net], updates, at("n1:A"), at("n1:C"), NOW, count=1)
    assert [leg[3:] for leg in shape(journey)] == [("08:10", "08:23"), ("08:32", "08:50")]
    first = journey.legs[0]
    assert first.realtime is True
    assert first.scheduled == datetime(2026, 3, 10, 8, 10, tzinfo=TOKYO)
    assert first.delay == 0
    assert journey.legs[1].realtime is False


def test_a_late_departure_is_told(tmp_path) -> None:
    net = _connection_world(tmp_path)
    updates = {"n1": {"t1": update("t1", late(1, 120), late(2, 120))}}
    [journey] = engine.plan([net], updates, at("n1:A"), at("n1:B"), NOW, count=1)
    assert (f"{journey.departure:%H:%M}", journey.legs[0].delay) == ("08:12", 2)


def test_a_cancelled_train_is_not_taken(tmp_path) -> None:
    net = _connection_world(tmp_path)
    updates = {"n1": {"t2": update("t2", relationship=3)}}
    [journey] = engine.plan([net], updates, at("n1:A"), at("n1:C"), NOW, count=1)
    assert [leg[3:] for leg in shape(journey)] == [("08:10", "08:20"), ("08:32", "08:50")]


def test_a_skipped_stop_is_passed_not_served(tmp_path) -> None:
    net = build(
        tmp_path,
        "n1",
        {"t1": ("L1", "DAILY", "Ccc", [("A", "08:10"), ("B", "08:20"), ("C", "08:30")])},
    )
    skipped = {"n1": {"t1": update("t1", StopTimeUpdate(stop_sequence=2, relationship=STOP_SKIPPED))}}
    assert go([net], at("n1:A"), at("n1:B"), updates=skipped) == []
    # The train still goes on to C, as one leg.
    assert go([net], at("n1:A"), at("n1:C"), updates=skipped) == [[("L1", AAA, CCC, "08:10", "08:30")]]


def test_an_update_of_another_day_is_ignored(tmp_path) -> None:
    net = _connection_world(tmp_path)
    other = update("t1", late(2, 600))
    other.start_date = "20260311"
    [journey] = engine.plan([net], {"n1": {"t1": other}}, at("n1:A"), at("n1:C"), NOW, count=1)
    assert [leg[3:] for leg in shape(journey)] == [("08:10", "08:20"), ("08:22", "08:40")]


def test_an_update_with_no_date_belongs_to_the_run_nearest_to_now(tmp_path) -> None:
    net = _connection_world(tmp_path)
    undated = update("t1", late(2, 180))
    undated.start_date = None
    [journey] = engine.plan([net], {"n1": {"t1": undated}}, at("n1:A"), at("n1:C"), NOW, count=1)
    assert journey.legs[1].departure.strftime("%H:%M") == "08:32"


def test_the_undominated_filter() -> None:
    def journey(depart: int, arrive: int, trains: int) -> engine.Journey:
        base = datetime(2026, 3, 10, 8, 0, tzinfo=TOKYO)
        legs = [
            engine.Leg(
                kind=engine.KIND_TRAIN,
                origin="a",
                destination="b",
                departure=base + timedelta(minutes=depart),
                arrival=base + timedelta(minutes=arrive),
            )
        ] * trains
        return engine.Journey(tuple(legs))

    early, later, fewer = journey(0, 30, 2), journey(5, 30, 2), journey(10, 40, 1)
    # `later` leaves later and arrives as soon with as many changes: `early` is beaten. `fewer` is not beaten.
    assert engine._undominated([early, later, fewer]) == [later, fewer]


def test_the_walk_table_is_found_with_a_grid() -> None:
    """Pairs of points within a radius, each once, a point with no place left out."""
    a, b, c, far = (LAT, LON), (LAT + 0.0027, LON), (LAT + 0.0045, LON), (LAT + 1, LON + 1)
    pairs = {(x, y): round(d) for x, y, d in engine._near([a, b, None, c, far], 800)}
    assert pairs == {(0, 1): 300, (0, 3): 500, (1, 3): 200}
    assert {(x, y) for x, y, _ in engine._near([a, b, None, c, far], 400)} == {(0, 1), (1, 3)}
    assert list(engine._near([None], 800)) == []
