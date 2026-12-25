"""The network map: the trains of the timetable around now, placed along their lines, and the command that serves it.

Every timetable is invented (a few stations on a meridian, trips written call by call)."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.public_transport import journeys, network_map
from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.coordinator import NetworkCoordinator
from custom_components.public_transport.providers import ProviderError, Stop, create_provider, seibu, station_pages
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.gtfs_rt import TRIP_CANCELED
from custom_components.public_transport.providers.station_pages import Page, StationPagesProvider
from custom_components.public_transport.providers.world import WorldGtfsProvider

from . import gtfs_data as data
from .seibu_pages import Site, mock_site, trains
from .test_journey_entry import journey_entry, mock_world
from .test_journeys import NOW, STOPS, TOKYO, build, late, update
from .test_seibu import BY_NAME, KEY_OF, NETWORK

TRAIN = ("Mita", "DAILY", "Cc")


@pytest.fixture(autouse=True)
def clear_caches(hass, tmp_path):
    """Each test reads into its own folder and starts with nothing kept in memory."""
    hass.config.config_dir = str(tmp_path)
    caches = (
        gtfs_module._STATIC,
        gtfs_module._LOCKS,
        journeys._NETWORKS,
        journeys._WALKS,
        network_map._LINES,
        network_map._NETWORKS,
    )
    for cache in caches:
        cache.clear()
    yield
    for cache in caches:
        cache.clear()


def at(hours: int, minutes: int, seconds: int = 0, *, day: int = 10) -> datetime:
    return datetime(2026, 3, day, hours, minutes, seconds, tzinfo=TOKYO)


def draw(tmp_path: Path, trips: dict, now: datetime = NOW, *, updates=None, routes=None, **kwargs) -> dict:
    """The map of a network written as trips (see `tests.test_journeys.build`), at a time."""
    network = build(tmp_path, "net", trips, **kwargs)
    return network_map._network_map(network, updates or {}, routes, now)


def calls_of(train: dict) -> list[tuple[str, datetime, datetime]]:
    """A train's calls as (station name, arrival, departure) in Tokyo time."""
    name = {f"net|{k}": v[0] for k, v in STOPS.items()}
    return [
        (name[c[0]], datetime.fromtimestamp(c[1], TOKYO), datetime.fromtimestamp(c[2], TOKYO)) for c in train["calls"]
    ]


A, B, C = (STOPS[k][0] for k in "ABC")
LINE = {"t1": (*TRAIN, [("A", "08:05"), ("B", "08:10/08:11"), ("C", "08:20")])}


# ── Where a train is: before, during and after its calls ──────────────────────────────────────────────────────────
def test_a_train_leaving_within_the_window_is_given_from_its_first_call(tmp_path) -> None:
    result = draw(tmp_path, LINE, at(8, 0))
    [train] = result["trains"]
    assert [c[0] for c in calls_of(train)] == [A, B, C]
    assert (train["destination"], train["delay"], train["realtime"], train["line"]) == ("Cc", None, False, "net|Mita")
    assert train["id"] == "net|t1|20260310"
    assert [line["id"] for line in result["lines"]] == ["net|Mita"]
    assert result["lines"][0]["paths"] == [["net|A", "net|B", "net|C"]]
    assert {s["name"] for s in result["stations"]} == {A, B, C}


def test_a_train_on_its_way_starts_from_the_call_it_left(tmp_path) -> None:
    [train] = draw(tmp_path, LINE, at(8, 12))["trains"]
    assert [(n, f"{d:%H:%M}") for n, _, d in calls_of(train)] == [(B, "08:11"), (C, "08:20")]
    # At the platform of B, between its arrival and its departure: from the call before.
    [train] = draw(tmp_path, LINE, at(8, 10, 30))["trains"]
    assert [n for n, _, _ in calls_of(train)] == [A, B, C]


def test_a_train_not_yet_in_the_window_or_already_arrived_is_left_out(tmp_path) -> None:
    assert draw(tmp_path, LINE, at(7, 40))["trains"] == []
    assert draw(tmp_path, LINE, at(8, 21))["trains"] == []
    assert len(draw(tmp_path, LINE, at(7, 50))["trains"]) == 1


def test_the_window_ends_with_the_first_call_reached(tmp_path) -> None:
    trips = {"t1": (*TRAIN, [("A", "08:00"), ("B", "08:10"), ("C", "08:20"), ("D", "08:30")])}
    [train] = draw(tmp_path, trips, at(8, 0))["trains"]
    assert [n for n, _, _ in calls_of(train)] == [A, B, C]


# ── The service day, the time zone, the hours past midnight ───────────────────────────────────────────────────────
NIGHT = {"n1": ("Mita", "DAILY", "Cc", [("A", "23:50"), ("B", "24:05"), ("C", "24:20")])}


def test_a_train_after_midnight_belongs_to_the_service_day_before(tmp_path) -> None:
    [train] = draw(tmp_path, NIGHT, at(0, 10, day=11))["trains"]
    assert train["id"] == "net|n1|20260310"
    assert [(n, f"{a:%d %H:%M}") for n, a, _ in calls_of(train)] == [(B, "11 00:05"), (C, "11 00:20")]
    [train] = draw(tmp_path, NIGHT, at(23, 45))["trains"]
    assert [f"{d:%d %H:%M}" for _, _, d in calls_of(train)] == ["10 23:50", "11 00:05"]


def test_a_service_that_does_not_run_the_day_before_has_no_train_after_midnight(tmp_path) -> None:
    trips = {"n1": ("Mita", "WEEKDAY", "Cc", [("A", "23:50"), ("B", "24:05"), ("C", "24:20")])}
    # Saturday 00:10 follows a Friday (it ran); Sunday 00:10 follows a Saturday (it did not).
    assert len(draw(tmp_path, trips, at(0, 10, day=14))["trains"]) == 1
    assert draw(tmp_path, trips, at(0, 10, day=15))["trains"] == []


def test_the_trains_are_in_absolute_time_whatever_the_zone_of_the_clock(tmp_path) -> None:
    local = draw(tmp_path, LINE, at(8, 0))["trains"]
    assert draw(tmp_path, LINE, at(8, 0).astimezone(UTC))["trains"] == local
    # 08:05 in Tokyo is 23:05 the day before in UTC.
    assert local[0]["calls"][0][1] == int(datetime(2026, 3, 9, 23, 5, tzinfo=UTC).timestamp())


# ── Real time ─────────────────────────────────────────────────────────────────────────────────────────────────────
def test_a_delay_moves_the_calls_and_is_told(tmp_path) -> None:
    updates = {"t1": update("t1", late(2, 300))}
    [train] = draw(tmp_path, LINE, at(8, 12), updates=updates)["trains"]
    assert (train["delay"], train["realtime"]) == (5, True)
    assert [(n, f"{a:%H:%M}", f"{d:%H:%M}") for n, a, d in calls_of(train)] == [
        (A, "08:05", "08:05"),
        (B, "08:15", "08:16"),
        (C, "08:25", "08:25"),
    ]


def test_a_cancelled_train_is_not_shown(tmp_path) -> None:
    updates = {"t1": update("t1", relationship=TRIP_CANCELED)}
    assert draw(tmp_path, LINE, at(8, 0), updates=updates)["trains"] == []


def test_a_train_that_real_time_makes_late_stays_in_the_window_past_its_time(tmp_path) -> None:
    # Timetable arrival 08:20, five minutes late: still on its way at 08:22.
    updates = {"t1": update("t1", late(2, 300))}
    assert len(draw(tmp_path, LINE, at(8, 22), updates=updates)["trains"]) == 1
    assert draw(tmp_path, LINE, at(8, 22))["trains"] == []


# ── Stations along the line, trains that cannot be placed ─────────────────────────────────────────────────────────
def test_an_express_goes_along_the_stations_of_its_line(tmp_path) -> None:
    trips = {**LINE, "x1": ("Mita", "DAILY", "Cc", [("A", "08:30"), ("C", "08:40")])}
    [train] = [t for t in draw(tmp_path, trips, at(8, 28))["trains"] if t["id"].startswith("net|x1")]
    # B is passed half way (the stations are as far apart), with no stop.
    assert [(n, f"{a:%H:%M}", f"{d:%H:%M}") for n, a, d in calls_of(train)] == [
        (A, "08:30", "08:30"),
        (B, "08:35", "08:35"),
        (C, "08:40", "08:40"),
    ]


def test_a_train_between_stations_the_line_does_not_join_is_counted_not_drawn(tmp_path) -> None:
    trips = {**LINE, "x1": ("Mita", "DAILY", "Dd", [("B", "08:02"), ("D", "08:12")])}
    result = draw(tmp_path, trips, at(8, 0))
    assert [t["id"] for t in result["trains"]] == ["net|t1|20260310"]
    assert result["unplaced"] == 1


def test_a_train_known_at_one_station_has_no_position(tmp_path) -> None:
    trips = {**LINE, "s1": ("Mita", "DAILY", "Cc", [("B", "08:07")]), "s2": ("Mita", "DAILY", "Cc", [("B", "09:30")])}
    result = draw(tmp_path, trips, at(8, 0))
    assert [t["id"] for t in result["trains"]] == ["net|t1|20260310"]
    # Counted only when it is within the window.
    assert result["unplaced"] == 1


def test_a_map_trip_with_no_time_gives_the_stations_and_never_a_train(tmp_path) -> None:
    trips = {"map": ("Seibu", "NOCALENDAR", "Cc", [("A", ""), ("B", ""), ("C", "")])}
    result = draw(tmp_path, trips, at(8, 0))
    assert result["trains"] == [] and result["unplaced"] == 0
    assert result["lines"][0]["paths"] == [["net|A", "net|B", "net|C"]]
    assert [s["id"] for s in result["stations"]] == ["net|A", "net|B", "net|C"]


def test_a_train_of_a_page_network_is_placed_along_the_map_trip(tmp_path) -> None:
    trips = {
        "map": ("Seibu", "NOCALENDAR", "Cc", [("A", ""), ("B", ""), ("C", ""), ("D", "")]),
        "t1": ("Seibu", "DAILY", "Dd", [("A", "08:02"), ("D", "08:11")]),
    }
    [train] = draw(tmp_path, trips, at(8, 0))["trains"]
    assert [n for n, _, _ in calls_of(train)] == [A, B, C, STOPS["D"][0]]
    assert [f"{d:%H:%M:%S}" for _, _, d in calls_of(train)] == ["08:02:00", "08:05:00", "08:08:00", "08:11:00"]


def test_a_loop_is_closed_by_its_last_stretch_not_by_the_whole_way_back() -> None:
    loop = [["A", "B", "C", "D", "A"]]
    assert network_map._between(loop, "D", "A") == []
    assert network_map._between(loop, "A", "D") == []
    assert network_map._between(loop, "A", "C") == ["B"]


def test_a_branch_is_a_track_of_its_own(tmp_path) -> None:
    trips = {
        "t1": ("Mita", "DAILY", "Dd", [("A", "08:01"), ("B", "08:05"), ("C", "08:09"), ("D", "08:13")]),
        "t2": ("Mita", "DAILY", "Ff", [("B", "08:03"), ("E", "08:07"), ("F", "08:11")]),
    }
    result = draw(tmp_path, trips, at(8, 0))
    assert result["lines"][0]["paths"] == [["net|A", "net|B", "net|C", "net|D"], ["net|B", "net|E", "net|F"]]
    assert result["unplaced"] == 0 and len(result["trains"]) == 2


def test_the_shape_of_a_line_is_given_when_the_file_has_one(tmp_path) -> None:
    network = build(tmp_path, "net", LINE)
    with zipfile.ZipFile(network.static.path) as archive:
        files = {name: archive.read(name).decode() for name in archive.namelist()}
    files["trips.txt"] = "route_id,service_id,trip_id,trip_headsign,direction_id,shape_id\nMita,DAILY,t1,Cc,0,S1\n"
    files["shapes.txt"] = "shape_id,shape_pt_lat,shape_pt_lon,shape_pt_sequence\n" + "\n".join(
        f"S1,{35 + i * 0.01},139.0,{i}" for i in (3, 1, 2, 0)
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    network.static.path.write_bytes(buffer.getvalue())
    result = network_map._network_map(network, {}, None, at(8, 0))
    assert result["lines"][0]["shape"] == [(35.0, 139.0), (35.01, 139.0), (35.02, 139.0), (35.03, 139.0)]
    # No shape file: none given.
    assert draw(tmp_path, LINE, at(8, 0), routes={"Mita"})["lines"][0]["shape"] is None


def test_the_answer_is_bounded_and_says_so(tmp_path, monkeypatch) -> None:
    trips = {f"t{k}": ("Mita", "DAILY", "Cc", [("A", f"08:0{k}"), ("C", f"08:1{k}")]) for k in range(5)}
    trips["m"] = ("Mita", "NOCALENDAR", "Cc", [("A", ""), ("B", ""), ("C", "")])
    monkeypatch.setattr(network_map, "MAX_LINES", 1)
    result = draw(tmp_path, {**trips, "o": ("Other", "DAILY", "Cc", [("A", "08:01"), ("B", "08:09")])}, at(8, 0))
    assert [line["id"] for line in result["lines"]] == ["net|Mita"]
    assert result["lines_hidden"] == 1


# ── The second name of a station ──────────────────────────────────────────────────────────────────────────────────
def test_the_second_name_is_in_the_other_script(tmp_path) -> None:
    second = network_map._second_name
    assert second("Kasuga", ["かすが", "春日"]) == "春日"
    assert second("Kasuga", ["かすが"]) == "かすが"
    assert second("春日", ["かすが", "Kasuga"]) == "Kasuga"
    # None in the other script: a number is no name.
    assert second("Kasuga", ["Kasuga Sta."]) is None
    assert second("春日", ["かすが", "12"]) is None
    network = build(tmp_path, "net", LINE)
    network.static.aliases["A"] = ["春日"]
    stations = network_map._network_map(network, {}, None, at(8, 0))["stations"]
    assert [s["second"] for s in stations] == ["春日", None, None]


# ── The times of a train ──────────────────────────────────────────────────────────────────────────────────────────
def train_times(tmp_path: Path, trips: dict, train: str, now: datetime, updates=None) -> list[tuple[str, str]]:
    found = network_map._train_times(build(tmp_path, "net", trips), updates or {}, train, now)
    assert all(c["station"].startswith("net|") for c in found)
    return [(c["name"], f"{datetime.fromtimestamp(c['time'], TOKYO):%H:%M}") for c in found]


def test_a_train_gives_its_calls_to_the_terminus_beyond_the_window(tmp_path) -> None:
    trips = {"t1": (*TRAIN, [("A", "08:05"), ("B", "08:10/08:11"), ("C", "08:50")])}
    assert train_times(tmp_path, trips, "t1|20260310", at(8, 0)) == [(A, "08:05"), (B, "08:10"), (C, "08:50")]
    # At the platform of B it is still there; once left, only the terminus is ahead; then nothing.
    assert train_times(tmp_path, trips, "t1|20260310", at(8, 10, 30)) == [(B, "08:10"), (C, "08:50")]
    assert train_times(tmp_path, trips, "t1|20260310", at(8, 12)) == [(C, "08:50")]
    assert train_times(tmp_path, trips, "t1|20260310", at(8, 51)) == []


def test_a_late_train_gives_the_times_corrected_and_a_cancelled_one_none(tmp_path) -> None:
    late_one = {"t1": update("t1", late(2, 300))}
    assert train_times(tmp_path, LINE, "t1|20260310", at(8, 12), late_one) == [(B, "08:15"), (C, "08:25")]
    cancelled = {"t1": update("t1", relationship=TRIP_CANCELED)}
    assert train_times(tmp_path, LINE, "t1|20260310", at(8, 0), cancelled) == []


def test_a_train_is_the_one_of_its_service_day(tmp_path) -> None:
    now = at(0, 10, day=11)
    assert train_times(tmp_path, NIGHT, "n1|20260310", now) == [(C, "00:20")]
    assert train_times(tmp_path, NIGHT, "n1|20260311", now) == [(A, "23:50"), (B, "00:05"), (C, "00:20")]
    assert train_times(tmp_path, NIGHT, "n1|20260301", now) == []
    assert train_times(tmp_path, NIGHT, "other|20260310", now) == []


# ── The next trains of a station ──────────────────────────────────────────────────────────────────────────────────
def station_times(tmp_path: Path, trips: dict, stops: set[str], now: datetime, updates=None) -> list[dict]:
    return network_map._station_times(build(tmp_path, "net", trips), updates or {}, stops, now)


def clock(departures: list[dict]) -> list[str]:
    return [f"{datetime.fromtimestamp(d['time'], TOKYO):%d %H:%M}" for d in departures]


def test_a_station_gives_its_next_departures_in_order(tmp_path) -> None:
    trips = {
        **LINE,
        "t2": ("Other", "DAILY", "Aa", [("C", "08:00"), ("B", "08:07"), ("A", "08:15")]),
        "gone": (*TRAIN, [("A", "07:50"), ("B", "07:55"), ("C", "08:02")]),
    }
    found = station_times(tmp_path, trips, {"B"}, at(8, 0))
    # Those of today, then those of tomorrow before the same hour.
    assert clock(found) == ["10 08:07", "10 08:11", "11 07:55"]
    assert [(d["line"], d["line_id"], d["destination"]) for d in found[:2]] == [
        ("Other", "net|Other", "Aa"),
        ("Mita", "net|Mita", "Cc"),
    ]
    assert (found[0]["delay"], found[0]["realtime"]) == (None, False)
    # The trains that end at C are no departures; an unknown stop has none.
    assert [d["line"] for d in station_times(tmp_path, trips, {"C"}, at(7, 0))] == ["Other"]
    assert station_times(tmp_path, trips, {"nowhere"}, at(8, 0)) == []


def test_the_departures_of_a_station_follow_the_real_time(tmp_path) -> None:
    found = station_times(tmp_path, LINE, {"B"}, at(8, 12), {"t1": update("t1", late(2, 300))})
    assert clock(found)[0] == "10 08:16"
    assert (found[0]["delay"], found[0]["realtime"]) == (5, True)
    # Cancelled today, and tomorrow's is beyond a day.
    cancelled = {"t1": update("t1", relationship=TRIP_CANCELED)}
    assert station_times(tmp_path, LINE, {"B"}, at(8, 0), cancelled) == []


def test_a_station_after_midnight_has_the_trains_of_the_day_before(tmp_path) -> None:
    assert clock(station_times(tmp_path, NIGHT, {"B"}, at(0, 1, day=11)))[0] == "11 00:05"


def test_a_train_known_at_one_station_is_a_departure_there(tmp_path) -> None:
    trips = {**LINE, "s1": ("Mita", "DAILY", "Cc", [("B", "08:07")])}
    assert clock(station_times(tmp_path, trips, {"B"}, at(8, 0))) == ["10 08:07", "10 08:11"]
    # It is no departure of the stations around.
    assert clock(station_times(tmp_path, trips, {"A"}, at(8, 0))) == ["10 08:05"]


def test_the_departures_of_a_station_are_bounded(tmp_path) -> None:
    trips = {f"t{k}": (*TRAIN, [("A", f"08:{k:02}"), ("B", f"09:{k:02}")]) for k in range(1, 30)}
    found = station_times(tmp_path, trips, {"A"}, at(8, 0))
    assert clock(found) == [f"10 08:{k:02}" for k in range(1, network_map.MAX_DEPARTURES + 1)]


# ── The command ───────────────────────────────────────────────────────────────────────────────────────────────────
def gtfs_entry(provider: str = "gtfs") -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Réseau Test Gare",
        unique_id=f"{provider}:reseau-test_tram:G1",
        data={
            "provider": provider,
            "stop_id": "G1",
            "stop_name": "Gare",
            "mode": "tram",
            "network": data.NETWORK,
            "line_names": {"R1": "T1"},
        },
        options={"lines": ["R1"]},
    )


async def start(hass, entry) -> None:
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, "websocket_api", {})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED


def mock_gtfs(aioclient_mock) -> None:
    aioclient_mock.get(data.GTFS_URL, content=data.gtfs_zip(), headers={"ETag": '"v1"'})
    aioclient_mock.get(data.RT_URL, content=data.realtime())
    aioclient_mock.get(data.ALERTS_URL, content=data.feed())


async def ask(client, **message) -> dict:
    await client.send_json_auto_id({"type": "public_transport/network_map", **message})
    return await client.receive_json()


async def test_the_map_of_a_stop(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    aioclient_mock.mock_calls.clear()
    reply = await ask(client, entry_id=entry.entry_id)
    assert reply["success"]
    result = reply["result"]
    assert result["available"] and result["realtime"] and result["window"] == 900
    assert [(line["name"], line["color"], line["mode"]) for line in result["lines"]] == [("T1", "#e2001a", "tram")]
    assert [s["name"] for s in result["stations"]] == ["Gare", "Terminus"]
    [train] = result["trains"]
    assert train["line"] == "gtfs:reseau-test|R1" and train["destination"] == "Terminus"
    assert abs(result["now"] - dt_util.now().timestamp()) < 30
    # Real time (two minutes late at the first stop) is applied.
    assert (train["delay"], train["realtime"]) == (2, True)
    assert result["networks"] == [{"id": "gtfs:reseau-test", "name": "Réseau Test"}]
    # The whole network: the bus line too.
    everything = (await ask(client, entry_id=entry.entry_id, scope="network"))["result"]
    assert {line["name"] for line in everything["lines"]} == {"T1", "12"}
    # The delays are those the entities read: the map asked the network for nothing.
    assert aioclient_mock.call_count == 0


async def test_delays_too_old_or_lost_are_not_shown_as_real_time(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    provider = entry.runtime_data.provider
    read, updates = provider._last_updates
    provider._last_updates = (read - gtfs_module.UPDATES_KEPT, updates)
    result = (await ask(client, entry_id=entry.entry_id))["result"]
    assert result["realtime"] is False and [t["delay"] for t in result["trains"]] == [None]
    # A feed that fails takes them away at once.
    provider._last_updates = (read, updates)
    assert provider.recent_trip_updates() == updates
    aioclient_mock.clear_requests()
    aioclient_mock.get(data.RT_URL, status=500)
    with pytest.raises(ProviderError):
        await provider.trip_updates()
    assert provider.recent_trip_updates() is None


async def test_the_entity_of_a_stop_finds_its_entry(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    [sensor] = [
        e for e in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id) if e.domain == "sensor"
    ][:1]
    assert (await ask(client, entity_id=sensor.entity_id))["result"]["available"]
    assert (await ask(client, entity_id="sensor.nobody"))["error"]["code"] == "not_found"
    assert (await ask(client, entry_id="nobody"))["error"]["code"] == "not_found"
    assert (await ask(client))["error"]["code"] == "not_found"
    assert (await ask(client, entry_id=entry.entry_id, scope="world"))["error"]["code"] == "invalid_format"


async def test_screens_asking_together_share_one_computation(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    with patch.object(network_map, "_network_map", wraps=network_map._network_map) as built:
        first = await ask(client, entry_id=entry.entry_id)
        second = await ask(client, entry_id=entry.entry_id)
        other = await ask(client, entry_id=entry.entry_id, scope="network")
    assert first["result"] == second["result"] and other["result"] != first["result"]
    assert built.call_count == 2
    # Not for ever: a minute later it is computed again.
    with (
        patch.object(network_map, "_network_map", wraps=network_map._network_map) as built,
        patch.object(network_map.time, "monotonic", return_value=network_map.time.monotonic() + 60),
    ):
        await ask(client, entry_id=entry.entry_id)
    assert built.call_count == 1


async def test_nothing_is_loaded_nor_read_by_the_map(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    entry.runtime_data.provider._static = None
    aioclient_mock.mock_calls.clear()
    reply = await ask(client, entry_id=entry.entry_id)
    assert reply["result"] == {"available": False, "reason": "not_ready"}
    assert aioclient_mock.call_count == 0


def sensor_of(hass, entry) -> str:
    entries = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    return next(e.entity_id for e in entries if e.domain == "sensor")


def bus_entry() -> MockConfigEntry:
    """The bus of the same network, at the platform next to the tram's."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Réseau Test Gare bus",
        unique_id="gtfs:reseau-test_bus:G2",
        data={
            "provider": "gtfs",
            "stop_id": "G2",
            "stop_name": "Gare",
            "mode": "bus",
            "network": data.NETWORK,
            "line_names": {"R2": "12"},
        },
        options={"lines": ["R2"]},
    )


async def test_several_stops_share_a_map(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    mock_world(aioclient_mock)
    tram, bus, journey = gtfs_entry(), bus_entry(), journey_entry()
    for entry in (tram, bus, journey):
        if entry.state is ConfigEntryState.NOT_LOADED:
            await start(hass, entry)
    client = await hass_ws_client(hass)
    one, two, three = (sensor_of(hass, e) for e in (tram, bus, journey))
    # Two stops of a network: the lines of both, the network once. One that is gone does not matter.
    result = (await ask(client, entity_id=[one, two, "sensor.gone"]))["result"]
    assert {line["name"] for line in result["lines"]} == {"T1", "12"}
    assert len(result["networks"]) == 1
    # Several networks on one map.
    result = (await ask(client, entity_id=[one, three]))["result"]
    assert [n["name"] for n in result["networks"]] == ["Réseau Test", "Toei Subway", "Tokyo Metro"]
    assert {line["name"] for line in result["lines"]} == {"T1", "Mita", "Ginza"}
    assert (await ask(client, entity_id=["sensor.gone"]))["error"]["code"] == "not_found"


async def test_the_lines_chosen_are_the_only_ones_drawn(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)

    async def names(**message) -> set[str]:
        result = (await ask(client, entry_id=entry.entry_id, **message))["result"]
        return {line["name"] for line in result["lines"]}

    # A line the stop does not follow may be chosen; each choice has its own answer, though asked at once.
    assert await names(lines=["gtfs:reseau-test|R2"]) == {"12"}
    assert await names(lines=["gtfs:reseau-test|R1", "gtfs:reseau-test|R2"]) == {"T1", "12"}
    # None of them exists: the lines of the scope.
    assert await names(lines=["gtfs:reseau-test|gone", "gtfs:other|R2"]) == {"T1"}
    assert await names() == {"T1"}


async def test_the_editor_is_given_the_lines_of_the_networks(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": network_map.COMMAND_LINES, "entity_id": [sensor_of(hass, entry)]})
    lines = (await client.receive_json())["result"]["lines"]
    assert [(line["id"], line["name"], line["network"]) for line in lines] == [
        ("gtfs:reseau-test|R2", "12", "Réseau Test"),
        ("gtfs:reseau-test|R1", "T1", "Réseau Test"),
    ]
    await client.send_json_auto_id({"type": network_map.COMMAND_LINES, "entity_id": "sensor.gone"})
    assert (await client.receive_json())["result"] == {"lines": []}


async def test_the_times_of_a_train_and_of_a_station(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    aioclient_mock.mock_calls.clear()

    async def times(**message) -> dict:
        await client.send_json_auto_id({"type": network_map.COMMAND_TIMES, **message})
        return await client.receive_json()

    [train] = (await ask(client, entry_id=entry.entry_id))["result"]["trains"]
    result = (await times(entry_id=entry.entry_id, train=train["id"]))["result"]
    assert result["time_zone"] == data.ZONE and "departures" not in result
    assert [c["name"] for c in result["calls"]] == ["Gare", "Terminus"]
    assert result["calls"][-1]["time"] == train["calls"][-1][1]
    # Both platforms of the station: the tram and the bus.
    ids = ["gtfs:reseau-test|G1", "gtfs:reseau-test|G2", "gtfs:other|G1"]
    result = (await times(entity_id=sensor_of(hass, entry), stations=ids))["result"]
    assert "calls" not in result
    assert {d["line"] for d in result["departures"]} == {"T1", "12"}
    assert [d["time"] for d in result["departures"]] == sorted(d["time"] for d in result["departures"])
    assert (await times(entry_id=entry.entry_id, train="gtfs:other|t1|20260310"))["result"]["calls"] == []
    # What cannot be asked.
    assert (await times(entry_id="nobody", train=train["id"]))["error"]["code"] == "not_found"
    for wrong in ({"train": "a|b|c", "stations": ids}, {"stations": []}, {"stations": ["a|b"] * 51}):
        assert (await times(entry_id=entry.entry_id, **wrong))["error"]["code"] == "invalid_format"
    # Read from memory, as the map is.
    assert aioclient_mock.call_count == 0


async def test_a_network_without_a_local_timetable_is_not_available(hass, hass_ws_client) -> None:
    assert await async_setup_component(hass, DOMAIN, {})
    entry = MockConfigEntry(domain=DOMAIN, data={"provider": "star", "stop_id": "1", "stop_name": "S", "mode": "bus"})
    entry.add_to_hass(hass)
    entry.mock_state(hass, ConfigEntryState.LOADED)
    coordinator = NetworkCoordinator(hass, create_provider("star", None))
    coordinator.add_stop(entry.entry_id, Stop(id="1", name="S", mode="bus"), 60)
    entry.runtime_data = coordinator
    client = await hass_ws_client(hass)
    assert (await ask(client, entry_id=entry.entry_id))["result"] == {"available": False, "reason": "no_timetable"}
    # Not loaded, or only bike stations: told as well.
    entry.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    assert (await ask(client, entry_id=entry.entry_id))["result"]["reason"] == "not_ready"
    bikes = MockConfigEntry(domain=DOMAIN, data={"provider": "star", "kind": "mobility"})
    bikes.add_to_hass(hass)
    bikes.mock_state(hass, ConfigEntryState.LOADED)
    assert (await ask(client, entry_id=bikes.entry_id))["result"]["reason"] == "no_stop"


async def test_a_network_too_big_for_the_map_is_not_read(hass, hass_ws_client, aioclient_mock, monkeypatch) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    monkeypatch.setattr(network_map, "MAX_TRIPS", 2)
    client = await hass_ws_client(hass)
    assert (await ask(client, entry_id=entry.entry_id))["result"] == {"available": False, "reason": "too_large"}


async def test_the_map_of_a_journey_is_that_of_the_lines_it_rides(hass, hass_ws_client, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    result = (await ask(client, entry_id=entry.entry_id))["result"]
    assert result["available"]
    assert {line["name"] for line in result["lines"]} == {"Mita", "Ginza"}
    assert [n["name"] for n in result["networks"]] == ["Toei Subway", "Tokyo Metro"]
    # Every id belongs to its network.
    assert all(s["id"].startswith(("odpt:toei|", "odpt:tokyo-metro|")) for s in result["stations"])


async def test_a_map_asks_for_no_page_of_a_company_site(
    hass, hass_ws_client, aioclient_mock, tmp_path, monkeypatch
) -> None:
    monkeypatch.setattr(StationPagesProvider, "request_interval", 0.0)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Shakujii-kōen → Tokorozawa",
        unique_id="journey_seibu",
        data={
            "kind": "journey",
            "companies": [{"provider": "seibu", "network": NETWORK.as_dict()}],
            "origin": {"name": "Shakujii-kōen", "stops": [[KEY_OF, BY_NAME["石神井公園"].id]]},
            "destination": {"name": "Tokorozawa", "stops": [[KEY_OF, BY_NAME["所沢"].id]]},
            "api_key": "test-key",
        },
    )
    await start(hass, entry)
    client = await hass_ws_client(hass)
    # The journey has read the pages it needs: make one more page needed, which nothing has read. A map that loaded the
    # timetable the usual way (`timetable()`, which reads what is missing) would ask the site for it.
    [provider] = entry.runtime_data.providers
    store = provider._store()
    read = store.usable(station_pages._wall())
    unread = next(
        Page(stop.code, digit)
        for line in seibu.LINES
        for stop in line.stops
        for digit in (stop.up, stop.down)
        if digit and Page(stop.code, digit) not in read
    )
    provider._journey_pages = provider._journey_pages | {unread}
    assert unread in provider._unread(store, station_pages._wall())
    aioclient_mock.mock_calls.clear()
    result = (await ask(client, entry_id=entry.entry_id))["result"]
    assert result["available"] and result["realtime"] is False
    assert [line["name"] for line in result["lines"]] == ["Ikebukuro Line"]
    # The trains read are there, along the line's map; the stations the pages did not give are only passed.
    assert result["trains"] and result["unplaced"] == 0
    assert aioclient_mock.call_count == 0
    assert unread in provider._unread(store, station_pages._wall())
    # Pages not read yet (the timetable is not in memory): "not ready", still no request.
    for provider in entry.runtime_data.providers:
        provider._static = None
    hass.data.pop(network_map.DATA_CACHE)
    assert (await ask(client, entry_id=entry.entry_id))["result"] == {"available": False, "reason": "not_ready"}
    assert aioclient_mock.call_count == 0


async def test_the_map_keeps_no_network_nobody_follows(hass, hass_ws_client, aioclient_mock) -> None:
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    assert (await ask(client, entry_id=entry.entry_id))["result"]["available"]
    # Built for the map alone: not in the journeys' cache, which only a journey entry's unloading empties.
    assert list(network_map._NETWORKS) == ["gtfs:reseau-test"] and not journeys._NETWORKS
    assert [key[0] for key in network_map._LINES] == ["gtfs:reseau-test"]
    # Still followed: kept. Unloaded: let go, with its lines.
    network_map._forget_unused(hass)
    assert list(network_map._NETWORKS) == ["gtfs:reseau-test"]
    assert await hass.config_entries.async_unload(entry.entry_id)
    network_map._forget_unused(hass)
    assert not network_map._NETWORKS and not network_map._LINES


async def test_the_map_of_a_journey_uses_the_network_the_journey_built(hass, hass_ws_client, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry()
    await start(hass, entry)
    held = dict(journeys._NETWORKS)
    assert held
    client = await hass_ws_client(hass)
    assert (await ask(client, entry_id=entry.entry_id))["result"]["available"]
    assert not network_map._NETWORKS and held == journeys._NETWORKS


async def test_a_provider_can_raise_the_map_limit(hass, hass_ws_client, aioclient_mock, monkeypatch) -> None:
    """The world provider reads a bigger timetable than the map's own limit, up to its own (50 000 trips)."""
    mock_gtfs(aioclient_mock)
    entry = gtfs_entry("world_gtfs")
    await start(hass, entry)
    client = await hass_ws_client(hass)
    monkeypatch.setattr(WorldGtfsProvider, "map_trips", 2)
    assert (await ask(client, entry_id=entry.entry_id))["result"] == {"available": False, "reason": "too_large"}
    # Its own limit is the one that counts, not the map's.
    hass.data.pop(network_map.DATA_CACHE)
    monkeypatch.setattr(WorldGtfsProvider, "map_trips", 50_000)
    monkeypatch.setattr(network_map, "MAX_TRIPS", 2)
    assert (await ask(client, entry_id=entry.entry_id))["result"]["available"]
