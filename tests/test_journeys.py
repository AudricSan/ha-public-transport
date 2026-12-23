"""The journey engine alone: connections, changes, walks, several networks, real time, the stations."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from custom_components.public_transport import journeys as engine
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
