"""A journey as a config entry: the flow, the coordinator, the sensors, the options, the service, the diagnostics."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timedelta
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CoreState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed

from custom_components.public_transport import journeys
from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.diagnostics import async_get_config_entry_diagnostics
from custom_components.public_transport.providers import PRIVATE, PROVIDERS, GtfsProvider, ProviderError
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.gtfs_jp import NETWORKS as GTFS_JP_NETWORKS
from custom_components.public_transport.providers.odpt import CREDIT, NETWORKS, TOEI_CREDIT
from custom_components.public_transport.sensor import JourneySensor

from . import gtfs_data as data
from .journey_data import ZONE, zip_bytes

TOEI, METRO = NETWORKS[0], NETWORKS[1]
KEY = "test-key"
LAT, LON = 35.0, 139.0


def t(minutes: float) -> str:
    """A time of the day `minutes` from now in the network's time zone."""
    return data.gtfs_time(minutes, ZONE)


def toei_zip() -> bytes:
    stops = {"A": ("Alpha", LAT, LON), "B": ("Bravo", LAT + 0.05, LON), "C": ("Charlie", LAT + 0.1, LON)}
    trips = {
        "m1": ("Mita", "DAILY", "Charlie", [("A", t(10)), ("B", t(20)), ("C", t(30))]),
        "m2": ("Mita", "DAILY", "Charlie", [("A", t(40)), ("C", t(60))]),
        "m3": ("Mita", "DAILY", "Alpha", [("C", t(40)), ("A", t(60))]),
    }
    return zip_bytes(stops, trips)


def metro_zip() -> bytes:
    # Charlie of the metro, 100 m from Charlie of Toei: the same station.
    stops = {"C2": ("Charlie", LAT + 0.1009, LON), "D": ("Delta", LAT + 0.15, LON)}
    trips = {
        "g1": ("Ginza", "DAILY", "Delta", [("C2", t(40)), ("D", t(55))]),
        "g2": ("Ginza", "DAILY", "Delta", [("C2", t(70)), ("D", t(85))]),
        "g3": ("Ginza", "DAILY", "Charlie", [("D", t(10)), ("C2", t(25))]),
    }
    return zip_bytes(stops, trips)


def mock_world(
    aioclient_mock, *, rt: bytes | int | None = None, alerts: bytes | None = None, metro_alerts: bytes | None = None
) -> None:
    """Both companies' addresses; the real time of Toei as given (or the HTTP status that answers instead)."""
    aioclient_mock.get(TOEI.gtfs_url, content=toei_zip(), headers={"ETag": '"v1"'})
    if isinstance(rt, int):
        aioclient_mock.get(TOEI.realtime_urls[0], status=rt)
    else:
        aioclient_mock.get(TOEI.realtime_urls[0], content=rt if rt is not None else data.feed())
    aioclient_mock.get(TOEI.alerts_urls[0], content=alerts if alerts is not None else data.feed())
    aioclient_mock.get(METRO.gtfs_url, content=metro_zip(), headers={"ETag": '"v1"'})
    aioclient_mock.get(METRO.alerts_urls[0], content=metro_alerts if metro_alerts is not None else data.feed())


@pytest.fixture(autouse=True)
def clear_cache(hass, tmp_path):
    """Each test reads into its own folder, and starts without any timetable kept in memory."""
    hass.config.config_dir = str(tmp_path)
    for cache in (gtfs_module._STATIC, gtfs_module._LOCKS, journeys._NETWORKS, journeys._WALKS):
        cache.clear()
    yield
    for cache in (gtfs_module._STATIC, gtfs_module._LOCKS, journeys._NETWORKS, journeys._WALKS):
        cache.clear()


def requested(aioclient_mock, url: str) -> list:
    return [call for call in aioclient_mock.mock_calls if str(call[1]).startswith(url)]


# ── The flow ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def _finish(hass, result):
    while result["type"] in (FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE):
        await hass.async_block_till_done(wait_background_tasks=True)
        result = await hass.config_entries.flow.async_configure(result["flow_id"])
    return result


async def _step(hass, result, user_input=None):
    return await _finish(hass, await hass.config_entries.flow.async_configure(result["flow_id"], user_input))


async def _companies(hass, *, key: str | None = KEY):
    """The flow up to the choice of the companies of a journey."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": "odpt", **({"api_key": key} if key else {})})
    assert (result["type"], result["step_id"], result["menu_options"]) == (
        FlowResultType.MENU,
        "scope",
        ["station", "journey", "network_entry"],
    )
    return await _step(hass, result, {"next_step_id": "journey"})


async def _stations(hass, result, origin: str, destination: str):
    """From the companies chosen to the arrival's choice: a search and a pick of each station."""
    for query in (origin, destination):
        assert result["step_id"] in ("origin_search", "destination_search")
        result = await _step(hass, result, {"query": query})
        options = result["data_schema"].schema["station"].config["options"]
        result = await _step(hass, result, {"station": options[0]["value"]})
    return result


async def test_only_the_japanese_providers_allow_journeys() -> None:
    # A private provider, present on some installations only, is not counted.
    assert [p.id for p in PROVIDERS.values() if p.journeys and p not in PRIVATE] == [
        "odpt",
        "gtfs-jp",
        "seibu",
        "open-subway",
        "jreast",
        "osaka-metro",
        "kobe-subway",
    ]
    assert all(issubclass(p, GtfsProvider) for p in PROVIDERS.values() if p.journeys)


async def test_flow_creates_a_journey_over_two_companies(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    result = await _companies(hass)
    assert result["step_id"] == "journey"
    options = result["data_schema"].schema["companies"].config["options"]
    # Every operator of the providers, with the mark of the ones that need a key (none of GTFS-JP does).
    # (A private provider, present on some installations only, is not counted.)
    private = {f"{p.id}:{n.id}" for p in PRIVATE for n in p.networks}
    assert [o["value"] for o in options if o["value"] not in private] == (
        [f"odpt:{n.id}" for n in NETWORKS]
        + [f"gtfs-jp:{n.id}" for n in GTFS_JP_NETWORKS]
        + [
            "seibu:seibu",
            "open-subway:fukuoka",
            "open-subway:nagoya",
            "jreast:jreast",
            "osaka-metro:osaka-metro",
            "kobe-subway:kobe-subway",
        ]
    )
    assert options[0]["label"] == "Toei Subway — Tokyo"
    assert options[1]["label"] == "Tokyo Metro — Tokyo (API key)"

    result = await _step(hass, result, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
    assert result["step_id"] == "origin_search"
    # Both timetables, the key sent to the server that asks for it only.
    assert len(requested(aioclient_mock, TOEI.gtfs_url)) == len(requested(aioclient_mock, METRO.gtfs_url)) == 1
    assert requested(aioclient_mock, METRO.gtfs_url)[0][1].query["acl:consumerKey"] == KEY
    assert not requested(aioclient_mock, TOEI.gtfs_url)[0][1].query

    # No match, then the departure.
    result = await _step(hass, result, {"query": "nowhere"})
    assert (result["step_id"], result["errors"]) == ("origin_search", {"query": "no_stop_found"})
    result = await _step(hass, result, {"query": "ALPHA"})
    assert result["step_id"] == "origin"
    options = result["data_schema"].schema["station"].config["options"]
    assert [o["label"] for o in options] == ["Alpha · Toei Subway · Mita"]
    result = await _step(hass, result, {"station": options[0]["value"]})
    assert result["step_id"] == "destination_search"
    assert result["description_placeholders"] == {"origin": "Alpha"}

    # The stops of the same name close together are one station, whatever their company.
    result = await _step(hass, result, {"query": "charlie"})
    options = result["data_schema"].schema["station"].config["options"]
    assert [o["label"] for o in options] == ["Charlie · Toei Subway, Tokyo Metro · Ginza, Mita"]
    result = await _step(hass, result, {"station": options[0]["value"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Alpha → Charlie"
    assert result["data"]["kind"] == "journey"
    assert result["data"]["origin"] == {"name": "Alpha", "stops": [["odpt:toei", "A"]]}
    assert result["data"]["destination"] == {
        "name": "Charlie",
        "stops": [["odpt:toei", "C"], ["odpt:tokyo-metro", "C2"]],
    }
    assert result["data"]["api_key"] == KEY
    assert [(c["provider"], c["network"]["id"]) for c in result["data"]["companies"]] == [
        ("odpt", "toei"),
        ("odpt", "tokyo-metro"),
    ]
    # No `provider` and no `network` of its own: it is no stop of a network.
    assert "provider" not in result["data"]
    assert "network" not in result["data"]
    assert result["result"].unique_id.startswith("journey_")


async def test_a_company_that_needs_a_key(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    result = await _companies(hass, key=None)
    result = await _step(hass, result, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
    assert (result["step_id"], result["errors"]) == ("user", {"api_key": "api_key_required"})
    assert aioclient_mock.call_count == 0
    # With the key typed again: back to the companies, not to the menu.
    result = await _step(hass, result, {"provider": "odpt", "api_key": KEY})
    assert result["step_id"] == "journey"
    assert result["data_schema"]({})["companies"] == ["odpt:toei", "odpt:tokyo-metro"]
    result = await _step(hass, result, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
    assert result["step_id"] == "origin_search"
    # Toei alone needs none.
    result = await _companies(hass, key=None)
    result = await _step(hass, result, {"companies": ["odpt:toei"]})
    assert result["step_id"] == "origin_search"


async def test_no_company_chosen(hass) -> None:
    result = await _companies(hass)
    result = await _step(hass, result, {"companies": []})
    assert (result["step_id"], result["errors"]) == ("journey", {"companies": "no_company_selected"})


async def test_a_key_refused_goes_back_to_the_first_step(hass, aioclient_mock) -> None:
    aioclient_mock.get(TOEI.gtfs_url, content=toei_zip())
    aioclient_mock.get(METRO.gtfs_url, status=403)
    result = await _companies(hass)
    result = await _step(hass, result, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
    assert (result["type"], result["step_id"], result["errors"]) == (
        FlowResultType.FORM,
        "user",
        {"base": "invalid_auth"},
    )
    # The key typed again, the companies are asked again.
    result = await _step(hass, result, {"provider": "odpt", "api_key": KEY})
    assert result["step_id"] == "journey"


async def test_a_download_that_fails(hass, aioclient_mock) -> None:
    aioclient_mock.get(TOEI.gtfs_url, status=500)
    result = await _companies(hass)
    result = await _step(hass, result, {"companies": ["odpt:toei"]})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "cannot_connect")


async def test_the_stations_to_choose(hass, aioclient_mock) -> None:
    """The arrival is not the departure, a journey exists in the day ahead, and a journey is added once."""
    mock_world(aioclient_mock)
    result = await _companies(hass)
    result = await _step(hass, result, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
    result = await _stations(hass, result, "alpha", "alpha")
    assert (result["step_id"], result["errors"]) == ("destination", {"base": "same_station"})
    # Nothing goes from Delta to Bravo.
    flow = await _companies(hass)
    flow = await _step(hass, flow, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
    flow = await _stations(hass, flow, "delta", "bravo")
    assert (flow["step_id"], flow["errors"]) == ("destination", {"base": "no_journey"})


async def test_a_journey_is_added_once_and_the_way_back_is_another(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entries = []
    for origin, destination in (("alpha", "delta"), ("delta", "alpha"), ("alpha", "delta")):
        result = await _companies(hass)
        result = await _step(hass, result, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
        result = await _stations(hass, result, origin, destination)
        if result["type"] is FlowResultType.CREATE_ENTRY:
            entries.append(result["result"])
    # The third is the first again: refused.
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "journey_configured"
    assert [e.title for e in entries] == ["Alpha → Delta", "Delta → Alpha"]
    assert len({e.unique_id for e in entries}) == 2
    # The same stations over other companies are another journey.
    result = await _companies(hass)
    result = await _step(hass, result, {"companies": ["odpt:toei"]})
    result = await _stations(hass, result, "alpha", "charlie")
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_the_stop_flow_is_unchanged_for_another_provider(hass) -> None:
    """A provider that does not allow journeys goes on as before: no menu."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"provider": "star"})
    assert (result["type"], result["step_id"]) == (FlowResultType.MENU, "kind")


# ── The entry ─────────────────────────────────────────────────────────────────────────────────────────────────────
def journey_entry(origin=("odpt:toei", "A"), destination=("odpt:tokyo-metro", "D"), **options) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alpha → Delta",
        unique_id=f"journey_{origin[1]}_{destination[1]}",
        data={
            "kind": "journey",
            "companies": [
                {"provider": "odpt", "network": TOEI.as_dict()},
                {"provider": "odpt", "network": METRO.as_dict()},
            ],
            "origin": {"name": "Alpha", "stops": [list(origin)]},
            "destination": {"name": "Delta", "stops": [list(destination)]},
            "api_key": KEY,
        },
        options=options,
    )
    return entry


async def setup(hass, entry) -> None:
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, "http", {})
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)


def entity_id(hass, entry, domain: str, key: str) -> str:
    found = er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")
    assert found is not None, key
    return found


def minutes_from_now(iso: str) -> float:
    return (datetime.fromisoformat(iso) - dt_util.now()).total_seconds() / 60


async def test_the_sensors_of_a_journey(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    attributes = state.attributes
    assert state.attributes["device_class"] == "timestamp"
    # One of the two journeys that take the first Mita train then the Ginza one: leaves in ten minutes.
    assert minutes_from_now(state.state) == pytest.approx(10, abs=0.1)
    assert attributes["config_entry_id"] == entry.entry_id
    assert (attributes["origin"], attributes["destination"], attributes["stop_name"]) == (
        "Alpha",
        "Delta",
        "Alpha → Delta",
    )
    assert attributes["networks"] == ["Toei Subway", "Tokyo Metro"]
    assert attributes["network"] == "Toei Subway, Tokyo Metro"
    assert (attributes["provider"], attributes["mode"], attributes["stale"], attributes["last_error"]) == (
        "odpt",
        "metro",
        False,
        None,
    )
    assert attributes["attribution"] == f"{TOEI_CREDIT} | {CREDIT}"
    # What the card reads: the same departure as a stop's, the destination being the arrival station.
    first = attributes["departures"][0]
    assert set(first) == {
        "line_id",
        "mode",
        "line",
        "train_number",
        "color",
        "text_color",
        "destination",
        "direction",
        "departure",
        "scheduled",
        "delay",
        "realtime",
    }
    assert (first["line"], first["destination"], first["realtime"], first["delay"]) == ("Mita", "Delta", False, None)
    assert datetime.fromisoformat(first["departure"]) == datetime.fromisoformat(state.state)
    assert [line["name"] for line in attributes["lines"]] == ["Mita", "Ginza"]
    # The legs: a Mita train, the walk between the two Charlie stops, a Ginza train.
    journey = attributes["journeys"][0]
    assert [leg["type"] for leg in journey["legs"]] == ["train", "walk", "train"]
    assert [(leg["line"], leg["network"]) for leg in journey["legs"][::2]] == [
        ("Mita", "Toei Subway"),
        ("Ginza", "Tokyo Metro"),
    ]
    assert [(leg["origin"], leg["destination"]) for leg in journey["legs"]] == [
        ("Alpha", "Charlie"),
        ("Charlie", "Charlie"),
        ("Charlie", "Delta"),
    ]
    assert journey["legs"][0]["direction"] == "Charlie"
    assert (journey["changes"], journey["duration"], journey["realtime"]) == (1, 45, False)
    assert minutes_from_now(journey["arrival"]) == pytest.approx(55, abs=0.1)
    # The arrival and the traffic alert sensors.
    arrival = hass.states.get(entity_id(hass, entry, "sensor", "journey_arrival"))
    assert datetime.fromisoformat(arrival.state) == datetime.fromisoformat(journey["arrival"])
    assert (arrival.attributes["changes"], arrival.attributes["duration"]) == (1, 45)
    assert hass.states.get(entity_id(hass, entry, "binary_sensor", "disruption")).state == "off"
    # Out of the recorder: the lists.
    assert {"departures", "journeys", "alerts", "lines"} <= JourneySensor._unrecorded_attributes
    # A device of its own.
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
    assert (device.name, device.manufacturer, device.model) == ("Alpha → Delta", "Toei Subway, Tokyo Metro", "Journey")


async def test_real_time_moves_a_journey_and_can_break_the_change(hass, aioclient_mock) -> None:
    update = data.trip_update("e1", "m1", delay=120, start_date=data.service_date(0, ZONE))
    mock_world(aioclient_mock, rt=data.feed(update))
    entry = journey_entry()
    await setup(hass, entry)
    attributes = hass.states.get(entity_id(hass, entry, "sensor", "next_journey")).attributes
    first = attributes["departures"][0]
    assert (first["realtime"], first["delay"]) == (True, 2)
    assert minutes_from_now(first["departure"]) == pytest.approx(12, abs=0.1)
    assert minutes_from_now(first["scheduled"]) == pytest.approx(10, abs=0.1)
    assert attributes["journeys"][0]["realtime"] is True
    # Ten minutes late: Charlie at 40, and the Ginza of 40 is gone; the next one is taken, from the later Mita.
    late = data.trip_update("e1", "m1", delay=600, start_date=data.service_date(0, ZONE))
    aioclient_mock.clear_requests()
    mock_world(aioclient_mock, rt=data.feed(late))
    await entry.runtime_data.async_refresh()
    journey = hass.states.get(entity_id(hass, entry, "sensor", "next_journey")).attributes["journeys"][0]
    assert minutes_from_now(journey["legs"][-1]["arrival"]) == pytest.approx(85, abs=0.1)
    assert journey["legs"][-1]["line"] == "Ginza"
    assert minutes_from_now(journey["legs"][0]["departure"]) == pytest.approx(40, abs=0.1)


async def test_a_cancelled_train(hass, aioclient_mock) -> None:
    cancelled = data.trip_update("e1", "m1", relationship=3, start_date=data.service_date(0, ZONE))
    mock_world(aioclient_mock, rt=data.feed(cancelled))
    entry = journey_entry()
    await setup(hass, entry)
    # The first Mita train is not running: the next one, and the Ginza of the hour after.
    journey = hass.states.get(entity_id(hass, entry, "sensor", "next_journey")).attributes["journeys"][0]
    assert minutes_from_now(journey["legs"][0]["departure"]) == pytest.approx(40, abs=0.1)
    assert minutes_from_now(journey["legs"][-1]["arrival"]) == pytest.approx(85, abs=0.1)


async def test_a_company_whose_real_time_fails_gives_its_timetable(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock, rt=500)
    entry = journey_entry()
    await setup(hass, entry)
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert state.state != "unavailable"
    assert state.attributes["stale"] is False
    assert state.attributes["departures"][0]["realtime"] is False


async def test_alerts_of_the_lines_ridden(hass, aioclient_mock) -> None:
    alerts = data.feed(data.alert("a1", "Works", route_id="Mita"), data.alert("a2", "Elsewhere", route_id="Other"))
    mock_world(aioclient_mock, alerts=alerts)
    entry = journey_entry()
    await setup(hass, entry)
    disruption = hass.states.get(entity_id(hass, entry, "binary_sensor", "disruption"))
    assert disruption.state == "on"
    assert [(a["title"], a["lines"]) for a in disruption.attributes["alerts"]] == [("Works", ["Mita"])]
    assert disruption.attributes["alerts"][0]["id"] == "odpt:toei|a1"
    sensor = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert [a["title"] for a in sensor.attributes["alerts"]] == ["Works"]


async def test_alerts_of_the_networks_and_lines_ridden_only(hass, aioclient_mock) -> None:
    """A network-wide alert counts when the journeys ride that network; with no journey, no alert counts."""
    toei = data.feed(data.alert("w1", "Whole Toei"))
    metro = data.feed(data.alert("w2", "Whole Metro"))
    mock_world(aioclient_mock, alerts=toei, metro_alerts=metro)
    both = journey_entry()
    # Alpha to Charlie: Toei alone.
    toei_only = journey_entry(destination=("odpt:toei", "C"))
    toei_only.add_to_hass(hass)
    nothing = journey_entry(origin=("odpt:tokyo-metro", "D"), destination=("odpt:toei", "B"))
    nothing.add_to_hass(hass)
    await setup(hass, both)
    titles = {}
    for name, entry in (("both", both), ("toei", toei_only), ("none", nothing)):
        sensor = hass.states.get(entity_id(hass, entry, "binary_sensor", "disruption"))
        titles[name] = (sensor.state, [a["title"] for a in sensor.attributes["alerts"]])
    assert titles == {
        "both": ("on", ["Whole Toei", "Whole Metro"]),
        "toei": ("on", ["Whole Toei"]),
        "none": ("off", []),
    }


async def test_a_failure_keeps_the_journeys_then_recovers(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry()
    await setup(hass, entry)
    identifier = entity_id(hass, entry, "sensor", "next_journey")
    with patch.object(GtfsProvider, "timetable", side_effect=ProviderError("The timetable is down")):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
        await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(identifier)
    assert state.state != "unavailable"
    assert state.attributes["stale"] is True
    assert "timetable is down" in state.attributes["last_error"]
    assert len(state.attributes["journeys"]) >= 1
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=130))
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get(identifier).attributes["stale"] is False


async def test_a_first_load_that_fails_then_recovers(hass, aioclient_mock) -> None:
    aioclient_mock.get(TOEI.gtfs_url, status=500)
    aioclient_mock.get(METRO.gtfs_url, status=500)
    entry = journey_entry()
    await setup(hass, entry)
    # Set up all the same (the network may be back soon): the entities wait.
    assert entry.state is ConfigEntryState.LOADED
    identifier = entity_id(hass, entry, "sensor", "next_journey")
    assert hass.states.get(identifier).state == "unavailable"
    aioclient_mock.clear_requests()
    mock_world(aioclient_mock)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(identifier).state != "unavailable"


async def test_the_refresh_action(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry()
    await setup(hass, entry)
    before = len(requested(aioclient_mock, TOEI.realtime_urls[0]))
    await hass.services.async_call(DOMAIN, "refresh", {"config_entry_id": entry.entry_id}, blocking=True)
    assert len(requested(aioclient_mock, TOEI.realtime_urls[0])) == before + 1
    # Without an entry: every one, the journey included.
    await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
    assert len(requested(aioclient_mock, TOEI.realtime_urls[0])) == before + 2
    with (
        patch.object(GtfsProvider, "timetable", side_effect=ProviderError("down")),
        pytest.raises(HomeAssistantError) as err,
    ):
        await hass.services.async_call(DOMAIN, "refresh", {"config_entry_id": entry.entry_id}, blocking=True)
    assert err.value.translation_key == "refresh_failed"


async def test_unload_and_reload(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry()
    await setup(hass, entry)
    coordinator = entry.runtime_data
    assert hass.data.get(DOMAIN, {}) == {}
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert coordinator._unsub_refresh is None
    assert hass.states.get(entity_id(hass, entry, "sensor", "next_journey")).state == "unavailable"
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data is not coordinator
    assert hass.states.get(entity_id(hass, entry, "sensor", "next_journey")).state != "unavailable"
    # The timetables were downloaded once, whatever the reload.
    assert len(requested(aioclient_mock, TOEI.gtfs_url)) == 1


async def test_an_unload_while_the_first_load_runs(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    blocked = asyncio.Event()

    async def wait(self, *, refresh=False):
        await blocked.wait()

    entry = journey_entry()
    entry.add_to_hass(hass)
    assert await async_setup_component(hass, "http", {})
    with patch.object(GtfsProvider, "timetable", wait):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        # Set up without waiting for the timetables, which are still being read.
        assert entry.state is ConfigEntryState.LOADED
        coordinator = entry.runtime_data
        assert coordinator.data is None
        assert not coordinator._fill.done()
        assert await hass.config_entries.async_unload(entry.entry_id)
        await asyncio.sleep(0)
    assert coordinator._fill.cancelled()


async def test_a_pause_stops_the_updates(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry(pause={"days": list("1234567")})
    await setup(hass, entry)
    assert aioclient_mock.call_count == 0
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert state.state == "unknown"
    assert state.attributes["journeys"] == []


async def test_stops_and_a_journey_side_by_side(hass, aioclient_mock) -> None:
    """A stop of Toei and a journey over Toei: two entries, one timetable, the stop's entities as before."""
    mock_world(aioclient_mock)
    stop = MockConfigEntry(
        domain=DOMAIN,
        title="Toei Subway Alpha",
        unique_id="odpt:toei_metro:A",
        data={
            "provider": "odpt",
            "network": TOEI.as_dict(),
            "stop_id": "A",
            "stop_name": "Alpha",
            "stop_city": None,
            "mode": "metro",
            "line_names": {"Mita": "Mita"},
        },
        options={"lines": ["Mita"]},
    )
    stop.add_to_hass(hass)
    journey = journey_entry()
    journey.add_to_hass(hass)
    assert await async_setup_component(hass, "http", {})
    await hass.config_entries.async_setup(stop.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert journey.state is ConfigEntryState.LOADED
    assert set(hass.data[DOMAIN]) == {"odpt:toei"}
    assert stop.runtime_data is hass.data[DOMAIN]["odpt:toei"]
    assert journey.runtime_data is not stop.runtime_data
    state = hass.states.get("sensor.toei_subway_alpha_next_departure")
    assert {d["line"] for d in state.attributes["departures"]} == {"Mita"}
    assert len(state.attributes["departures"]) >= 2
    assert state.attributes["stop_name"] == "Alpha"
    assert len(requested(aioclient_mock, TOEI.gtfs_url)) == 1
    # Unloading the journey leaves the stop's coordinator; unloading the stop leaves the journey.
    assert await hass.config_entries.async_unload(journey.entry_id)
    assert set(hass.data[DOMAIN]) == {"odpt:toei"}
    assert await hass.config_entries.async_unload(stop.entry_id)
    assert hass.data[DOMAIN] == {}


async def test_a_journey_never_holds_back_the_stops_of_the_start(hass, aioclient_mock) -> None:
    """While Home Assistant starts, a stop fetches once its own network's stops joined: a journey is not one."""
    mock_world(aioclient_mock)
    hass.set_state(CoreState.starting)
    stop = MockConfigEntry(
        domain=DOMAIN,
        title="Toei Subway Alpha",
        unique_id="odpt:toei_metro:A",
        data={
            "provider": "odpt",
            "network": TOEI.as_dict(),
            "stop_id": "A",
            "stop_name": "Alpha",
            "stop_city": None,
            "mode": "metro",
            "line_names": {},
        },
        options={"lines": ["Mita"]},
    )
    stop.add_to_hass(hass)
    journey_entry().add_to_hass(hass)
    assert await async_setup_component(hass, "http", {})
    await hass.config_entries.async_setup(stop.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert stop.runtime_data.data is not None


async def test_options_of_a_journey(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry()
    await setup(hass, entry)
    assert entry.runtime_data.limit == 5
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "journey")
    assert {str(k) for k in result["data_schema"].schema} == {
        "scan_interval",
        "max_departures",
        "api_key",
        "alert_sources",
        "pause",
    }
    # A pause with half a time range is refused.
    refused = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scan_interval": 90, "max_departures": 2, "api_key": "new-key", "pause": {"start": "22:00:00"}},
    )
    assert refused["errors"] == {"base": "invalid_pause"}
    done = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 90, "max_departures": 2, "api_key": "  new-key "}
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options == {
        "scan_interval": 90,
        "max_departures": 2,
        "api_key": "new-key",
        "alert_sources": ["network"],
    }
    coordinator = entry.runtime_data
    assert (coordinator.limit, coordinator.update_interval) == (2, timedelta(seconds=90))
    assert {provider.api_key for provider in coordinator.providers} == {"new-key"}
    # Two journeys kept at most; and an emptied key removes it.
    assert len(hass.states.get(entity_id(hass, entry, "sensor", "next_journey")).attributes["departures"]) <= 2
    result = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 60, "max_departures": 5, "api_key": ""}
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert {provider.api_key for provider in entry.runtime_data.providers} == {None}


async def test_the_key_is_kept_out_of_diagnostics_and_logs(hass, aioclient_mock, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    mock_world(aioclient_mock)
    entry = journey_entry()
    # A first load that fails with a message quoting an address with the key.
    failure = ProviderError(f"Cannot download https://x.example/?acl:consumerKey={KEY}")
    with patch.object(GtfsProvider, "timetable", side_effect=failure):
        await setup(hass, entry)
    # Then one that fails once the journeys are there.
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    with patch.object(GtfsProvider, "timetable", side_effect=failure):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
        await hass.async_block_till_done(wait_background_tasks=True)
    state = hass.states.get(entity_id(hass, entry, "sensor", "next_journey"))
    assert state.attributes["last_error"] == "Cannot download https://x.example/?acl:consumerKey=***"
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert KEY not in json.dumps(diagnostics, default=str)
    assert diagnostics["entry"]["data"]["api_key"] == "**REDACTED**"
    journey = diagnostics["journey"]
    assert journey["networks"] == ["odpt:toei", "odpt:tokyo-metro"]
    assert journey["api_key_set"] is True
    assert "***" in journey["last_error"]
    assert [leg["type"] for leg in journey["journeys"][0]["legs"]] == ["train", "walk", "train"]
    assert "network" not in diagnostics
    # Nothing logged holds the key, the failures' own messages and tracebacks included.
    assert KEY not in caplog.text
    assert KEY not in json.dumps(dict(state.attributes), default=str)


async def test_unloading_lets_go_of_the_networks_nobody_uses(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    first, second = journey_entry(), journey_entry(destination=("odpt:toei", "C"))
    second.add_to_hass(hass)
    await setup(hass, first)
    assert set(journeys._NETWORKS) == {"odpt:toei", "odpt:tokyo-metro"}
    # The other entry still rides Toei and the metro.
    assert await hass.config_entries.async_unload(first.entry_id)
    assert set(journeys._NETWORKS) == {"odpt:toei", "odpt:tokyo-metro"}
    assert await hass.config_entries.async_unload(second.entry_id)
    assert journeys._NETWORKS == {}
    assert journeys._WALKS == {}
