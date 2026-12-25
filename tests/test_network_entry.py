"""A whole network as a config entry: the flow, the shared coordinators, the sensors, the map, the options, the
service, the diagnostics."""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CoreState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.public_transport import journeys, network_map
from custom_components.public_transport.const import DOMAIN
from custom_components.public_transport.coordinator import NetworkCoordinator, NetworkGroup
from custom_components.public_transport.diagnostics import async_get_config_entry_diagnostics
from custom_components.public_transport.providers import ProviderError, station_pages
from custom_components.public_transport.providers import gtfs as gtfs_module
from custom_components.public_transport.providers.odpt import NETWORKS
from custom_components.public_transport.providers.seibu import LINES, NETWORK, STATIONS
from custom_components.public_transport.providers.station_pages import LineMap, StationPagesProvider

from .seibu_pages import Site, mock_site, trains
from .test_journey_entry import KEY, _step, mock_world, requested, setup
from .test_network_map import ask, start

TOEI, METRO = NETWORKS[0], NETWORKS[1]
COMPANIES = [
    {"provider": "odpt", "network": TOEI.as_dict()},
    {"provider": "odpt", "network": METRO.as_dict()},
]
SEIBU = [{"provider": "seibu", "network": NETWORK.as_dict()}]


@pytest.fixture(autouse=True)
def fresh(hass, tmp_path, monkeypatch):
    """Each test reads into its own folder, with no delay between two requests, and nothing kept in memory."""
    hass.config.config_dir = str(tmp_path)
    monkeypatch.setattr(StationPagesProvider, "request_interval", 0.0)
    caches = (
        gtfs_module._STATIC,
        gtfs_module._LOCKS,
        journeys._NETWORKS,
        journeys._WALKS,
        network_map._LINES,
        network_map._NETWORKS,
        station_pages._STORES,
        station_pages._SITES,
        station_pages._FAILED,
    )
    for cache in caches:
        cache.clear()
    yield
    for cache in caches:
        cache.clear()


def network_entry(companies=COMPANIES, **options) -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        title="Toei Subway + Tokyo Metro",
        unique_id=f"network_{len(companies)}_{len(options)}",
        data={"kind": "network", "companies": companies, "api_key": KEY},
        options=options,
    )


def toei_stop() -> MockConfigEntry:
    return MockConfigEntry(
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


def sensors_of(hass, entry) -> dict[str, str]:
    """The entity id of the sensor of each company, by network key."""
    registry = er.async_get(hass)
    found = {}
    for key in ("odpt:toei", "odpt:tokyo-metro", "seibu:seibu"):
        entity = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{key}_network")
        if entity:
            found[key] = entity
    return found


# ── The flow ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def _scope(hass, provider: str = "odpt", **fields):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await _step(hass, result, {"provider": provider, **fields})
    assert (result["type"], result["step_id"]) == (FlowResultType.MENU, "scope")
    assert result["menu_options"] == ["station", "journey", "network_entry"]
    return await _step(hass, result, {"next_step_id": "network_entry"})


async def test_flow_creates_a_network_entry_over_two_companies(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    result = await _scope(hass, api_key=KEY)
    assert result["step_id"] == "network_entry"
    # A provider with many operators ticks none of them.
    assert result["data_schema"]({})["companies"] == []
    result = await _step(hass, result, {"companies": []})
    assert (result["step_id"], result["errors"]) == ("network_entry", {"companies": "no_company_selected"})
    result = await _step(hass, result, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Toei Subway + Tokyo Metro"
    assert result["data"]["kind"] == "network"
    assert [(c["provider"], c["network"]["id"]) for c in result["data"]["companies"]] == [
        ("odpt", "toei"),
        ("odpt", "tokyo-metro"),
    ]
    assert result["data"]["api_key"] == KEY
    # No `provider` and no `network` of its own: it is no stop of a network.
    assert "provider" not in result["data"] and "network" not in result["data"]
    assert result["result"].unique_id.startswith("network_")
    # Both timetables were downloaded, the key sent to the server that asks for it only.
    assert len(requested(aioclient_mock, TOEI.gtfs_url)) == len(requested(aioclient_mock, METRO.gtfs_url)) == 1
    assert requested(aioclient_mock, METRO.gtfs_url)[0][1].query["acl:consumerKey"] == KEY
    assert not requested(aioclient_mock, TOEI.gtfs_url)[0][1].query


async def test_flow_creates_a_network_entry_over_one_company_and_adds_it_once(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    result = await _scope(hass, api_key=KEY)
    result = await _step(hass, result, {"companies": ["odpt:toei"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Network Toei Subway"
    assert [c["network"]["id"] for c in result["data"]["companies"]] == ["toei"]
    unique_id = result["result"].unique_id
    # The same company again, even typed with another key: refused before anything is downloaded.
    aioclient_mock.mock_calls.clear()
    result = await _scope(hass, api_key=KEY)
    result = await _step(hass, result, {"companies": ["odpt:toei"]})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "network_configured")
    assert aioclient_mock.call_count == 0
    # Another set of companies is another entry, whatever the order they are ticked in.
    result = await _scope(hass, api_key=KEY)
    result = await _step(hass, result, {"companies": ["odpt:tokyo-metro", "odpt:toei"]})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id != unique_id
    result = await _scope(hass, api_key=KEY)
    result = await _step(hass, result, {"companies": ["odpt:toei", "odpt:tokyo-metro"]})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "network_configured")


async def test_a_company_that_needs_a_key_and_a_download_that_fails(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    result = await _scope(hass)
    result = await _step(hass, result, {"companies": ["odpt:tokyo-metro"]})
    assert (result["step_id"], result["errors"]) == ("user", {"api_key": "api_key_required"})
    assert aioclient_mock.call_count == 0
    # With the key typed again: back to the companies, not to the menu.
    result = await _step(hass, result, {"provider": "odpt", "api_key": KEY})
    assert result["step_id"] == "network_entry"
    assert result["data_schema"]({})["companies"] == ["odpt:tokyo-metro"]
    # A download that fails.
    aioclient_mock.clear_requests()
    aioclient_mock.get(METRO.gtfs_url, status=500)
    result = await _step(hass, result, {"companies": ["odpt:tokyo-metro"]})
    assert (result["type"], result["reason"]) == (FlowResultType.ABORT, "cannot_connect")


async def test_a_provider_with_one_network_has_it_ticked(hass) -> None:
    result = await _scope(hass, "seibu")
    assert result["step_id"] == "network_entry"
    assert result["data_schema"]({})["companies"] == ["seibu:seibu"]


# ── The entry ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_the_timetables_are_loaded_with_no_stop_and_each_company_has_a_sensor(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = network_entry()
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED
    # One shared coordinator for each company, in hass.data under the key a stop of the company would use.
    assert set(hass.data[DOMAIN]) == {"odpt:toei", "odpt:tokyo-metro"}
    group = entry.runtime_data
    assert isinstance(group, NetworkGroup)
    assert group.coordinators == [hass.data[DOMAIN]["odpt:toei"], hass.data[DOMAIN]["odpt:tokyo-metro"]]
    assert [p.key for p in group.providers] == ["odpt:toei", "odpt:tokyo-metro"]
    # No stop is followed, and the timetable is there all the same (both zips read once).
    assert all(not c.stops and c.entries == {entry.entry_id} for c in group.coordinators)
    assert all(provider._static is not None for provider in group.providers)
    assert len(requested(aioclient_mock, TOEI.gtfs_url)) == len(requested(aioclient_mock, METRO.gtfs_url)) == 1
    # One sensor for each company, the count of its stations; and no binary sensor.
    entities = sensors_of(hass, entry)
    assert set(entities) == {"odpt:toei", "odpt:tokyo-metro"}
    toei = hass.states.get(entities["odpt:toei"])
    metro = hass.states.get(entities["odpt:tokyo-metro"])
    assert (toei.state, metro.state) == ("3", "2")
    assert toei.name == "Toei Subway Stations"
    assert toei.attributes["config_entry_id"] == entry.entry_id
    assert (toei.attributes["network"], toei.attributes["lines"], toei.attributes["whole_network"]) == (
        "Toei Subway",
        1,
        False,
    )
    # Not read page by page: no pages to count.
    assert "pages_read" not in toei.attributes and "pages_total" not in toei.attributes
    assert not [e for e in er.async_get(hass).entities.values() if e.platform == DOMAIN and e.domain != "sensor"]
    assert len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)) == 2
    # A device for each company.
    devices = dr.async_get(hass)
    for key, name in (("odpt:toei", "Toei Subway"), ("odpt:tokyo-metro", "Tokyo Metro")):
        device = devices.async_get_device_by_identifier((DOMAIN, f"{entry.entry_id}_{key}"), entry.entry_id)
        assert (device.name, device.manufacturer, device.model) == (name, name, "Network")


async def test_a_company_that_cannot_be_read_waits_and_recovers(hass, aioclient_mock) -> None:
    aioclient_mock.get(TOEI.gtfs_url, status=500)
    entry = network_entry([COMPANIES[0]])
    await setup(hass, entry)
    # Set up all the same (the network may be back soon): the sensor waits.
    assert entry.state is ConfigEntryState.LOADED
    [identifier] = sensors_of(hass, entry).values()
    assert hass.states.get(identifier).state == "unavailable"
    aioclient_mock.clear_requests()
    mock_world(aioclient_mock)
    await entry.runtime_data.coordinators[0].async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(identifier).state == "3"


async def test_a_company_that_is_not_gtfs_is_not_ready(hass) -> None:
    entry = network_entry([{"provider": "star", "network": None}])
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert hass.data.get(DOMAIN, {}) == {}


async def test_a_stop_and_a_network_of_the_same_company_share_one_coordinator(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    stop, network = toei_stop(), network_entry()
    stop.add_to_hass(hass)
    # Setting the integration up sets both entries up.
    await setup(hass, network)
    assert stop.state is ConfigEntryState.LOADED
    shared = hass.data[DOMAIN]["odpt:toei"]
    assert stop.runtime_data is shared and network.runtime_data.coordinators[0] is shared
    assert shared.entries == {stop.entry_id, network.entry_id}
    assert len(requested(aioclient_mock, TOEI.gtfs_url)) == 1
    # The stop's departures, as before.
    state = hass.states.get("sensor.toei_subway_alpha_next_departure")
    assert {d["line"] for d in state.attributes["departures"]} == {"Mita"}
    # Unloading the network entry leaves the stop working, with its coordinator.
    assert await hass.config_entries.async_unload(network.entry_id)
    assert hass.data[DOMAIN]["odpt:toei"] is shared and shared.entries == {stop.entry_id}
    assert set(hass.data[DOMAIN]) == {"odpt:toei"}
    assert hass.states.get("sensor.toei_subway_alpha_next_departure").state != "unavailable"
    # The metro, which no other entry uses, is gone with it; the last entry drops the last coordinator.
    assert await hass.config_entries.async_unload(stop.entry_id)
    assert hass.data[DOMAIN] == {}


async def test_unloading_the_last_entry_drops_every_coordinator(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = network_entry()
    await setup(hass, entry)
    coordinators = list(entry.runtime_data.coordinators)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    assert hass.data[DOMAIN] == {}
    assert all(c._unsub_refresh is None and not c.entries for c in coordinators)
    # Loaded again: the timetables are not downloaded again.
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert set(hass.data[DOMAIN]) == {"odpt:toei", "odpt:tokyo-metro"}
    assert len(requested(aioclient_mock, TOEI.gtfs_url)) == 1


async def test_two_network_entries_share_a_company(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    both, toei = network_entry(), network_entry([COMPANIES[0]], scan_interval=300)
    toei.add_to_hass(hass)
    await setup(hass, both)
    assert set(hass.data[DOMAIN]) == {"odpt:toei", "odpt:tokyo-metro"}
    assert hass.data[DOMAIN]["odpt:toei"].entries == {both.entry_id, toei.entry_id}
    assert await hass.config_entries.async_unload(both.entry_id)
    assert set(hass.data[DOMAIN]) == {"odpt:toei"}
    assert await hass.config_entries.async_unload(toei.entry_id)
    assert hass.data[DOMAIN] == {}


async def test_the_key_of_the_network_is_shared_between_the_entries(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    typed = network_entry()
    plain = MockConfigEntry(
        domain=DOMAIN,
        title="Tokyo Metro",
        unique_id="network_keyless",
        data={"kind": "network", "companies": [COMPANIES[1]]},
    )
    plain.add_to_hass(hass)
    await setup(hass, typed)
    # The entry that typed no key uses the one of the other entry of the network.
    assert hass.data[DOMAIN]["odpt:tokyo-metro"].provider.api_key == KEY
    assert await hass.config_entries.async_unload(typed.entry_id)
    assert await hass.config_entries.async_unload(plain.entry_id)


async def test_a_pause_stops_the_updates(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = network_entry(pause={"days": list("1234567")})
    await setup(hass, entry)
    # Paused: nothing is read.
    assert aioclient_mock.call_count == 0
    assert all(provider._static is None for provider in entry.runtime_data.providers)
    assert {hass.states.get(e).state for e in sensors_of(hass, entry).values()} == {"unavailable"}


async def test_an_entry_starting_with_home_assistant_waits_for_the_stops_of_its_network(hass, aioclient_mock) -> None:
    """During the start, a stop fetches once the other entries of its network joined, a network entry being one."""
    mock_world(aioclient_mock)
    hass.set_state(CoreState.starting)
    stop, network = toei_stop(), network_entry([COMPANIES[0]])
    stop.add_to_hass(hass)
    network.add_to_hass(hass)
    assert await async_setup_component(hass, "http", {})
    await hass.config_entries.async_setup(stop.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert stop.state is network.state is ConfigEntryState.LOADED
    # One coordinator, one reading of the timetable, whatever the order the two joined in.
    assert stop.runtime_data is network.runtime_data.coordinators[0]
    assert stop.runtime_data.data is not None
    assert len(requested(aioclient_mock, TOEI.gtfs_url)) == 1


async def test_the_refresh_action_refreshes_each_company(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = network_entry()
    await setup(hass, entry)
    refreshed: list[str] = []
    real = NetworkCoordinator.async_refresh

    async def count(self, *args, **kwargs):
        refreshed.append(self.provider.key)
        return await real(self, *args, **kwargs)

    with patch.object(NetworkCoordinator, "async_refresh", count):
        await hass.services.async_call(DOMAIN, "refresh", {"config_entry_id": entry.entry_id}, blocking=True)
        assert refreshed == ["odpt:toei", "odpt:tokyo-metro"]
        # Without an entry: every coordinator, once.
        refreshed.clear()
        await hass.services.async_call(DOMAIN, "refresh", {}, blocking=True)
        assert refreshed == ["odpt:toei", "odpt:tokyo-metro"]


async def test_a_company_that_fails_makes_the_refresh_fail(hass, aioclient_mock) -> None:
    from homeassistant.exceptions import HomeAssistantError

    mock_world(aioclient_mock)
    entry = network_entry([COMPANIES[0]])
    await setup(hass, entry)
    with (
        patch.object(gtfs_module.GtfsProvider, "timetable", side_effect=ProviderError("down")),
        pytest.raises(HomeAssistantError) as err,
    ):
        await hass.services.async_call(DOMAIN, "refresh", {"config_entry_id": entry.entry_id}, blocking=True)
    assert err.value.translation_key == "refresh_failed"


# ── The map ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_the_map_gives_every_line_of_every_company(hass, hass_ws_client, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = network_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    aioclient_mock.mock_calls.clear()
    # By the id of the entry, and by the entity of a sensor (either company's): the same map.
    by_entry = (await ask(client, entry_id=entry.entry_id))["result"]
    assert by_entry["available"]
    assert {line["name"] for line in by_entry["lines"]} == {"Mita", "Ginza"}
    assert [n["name"] for n in by_entry["networks"]] == ["Toei Subway", "Tokyo Metro"]
    assert {s["name"] for s in by_entry["stations"]} >= {"Alpha", "Charlie", "Delta"}
    entities = sensors_of(hass, entry)
    for entity in entities.values():
        hass.data.pop(network_map.DATA_CACHE, None)
        by_entity = (await ask(client, entity_id=entity))["result"]
        assert {line["name"] for line in by_entity["lines"]} <= {"Mita", "Ginza"}
    hass.data.pop(network_map.DATA_CACHE, None)
    both = (await ask(client, entity_id=list(entities.values())))["result"]
    assert {line["name"] for line in both["lines"]} == {"Mita", "Ginza"}
    # The editor is given the lines of both companies too.
    await client.send_json_auto_id({"type": "public_transport/network_lines", "entry_id": entry.entry_id})
    lines = (await client.receive_json())["result"]["lines"]
    assert {line["id"] for line in lines} == {"odpt:toei|Mita", "odpt:tokyo-metro|Ginza"}
    # The map asked the networks for nothing.
    assert aioclient_mock.call_count == 0


async def test_the_map_keeps_the_networks_of_a_network_entry(hass, hass_ws_client, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = network_entry()
    await start(hass, entry)
    client = await hass_ws_client(hass)
    assert (await ask(client, entry_id=entry.entry_id))["result"]["available"]
    assert set(network_map._NETWORKS) == {"odpt:toei", "odpt:tokyo-metro"}
    # Followed by the entry: kept. Unloaded: let go.
    network_map._forget_unused(hass)
    assert set(network_map._NETWORKS) == {"odpt:toei", "odpt:tokyo-metro"}
    assert await hass.config_entries.async_unload(entry.entry_id)
    network_map._forget_unused(hass)
    assert not network_map._NETWORKS and not network_map._LINES


async def test_a_network_entry_not_loaded_yet_is_not_ready(hass, hass_ws_client, aioclient_mock) -> None:
    aioclient_mock.get(TOEI.gtfs_url, status=500)
    entry = network_entry([COMPANIES[0]])
    await start(hass, entry)
    client = await hass_ws_client(hass)
    assert (await ask(client, entry_id=entry.entry_id))["result"] == {"available": False, "reason": "not_ready"}


def test_the_map_holds_the_networks_of_the_seven_companies_of_japan() -> None:
    assert network_map.MAX_NETWORKS == 8


# ── A company read page by page ──────────────────────────────────────────────────────────────────────────────────
async def test_the_whole_network_of_a_company_read_by_pages_is_read_on(hass, aioclient_mock, monkeypatch) -> None:
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 10)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    entry = network_entry(SEIBU)
    await setup(hass, entry)
    [coordinator] = entry.runtime_data.coordinators
    provider = coordinator.provider
    # On by default; nothing is followed, and the pages are read all the same, a batch at each reading.
    assert provider.whole_network is True and not coordinator.stops
    [identifier] = sensors_of(hass, entry).values()
    first = hass.states.get(identifier).attributes
    total = len(LineMap(LINES).pages_of(s.id for s in STATIONS))
    assert first["whole_network"] is True
    assert 0 < first["pages_read"] <= 20 and first["pages_total"] == total
    assert hass.states.get(identifier).state == str(len(STATIONS))
    for _ in range(total // 10 + 1):
        await coordinator.async_refresh()
        # The count is made once a minute: forget the last one.
        coordinator._progress = None
    assert provider._static is not None
    assert coordinator.pages_progress() == (total, total)
    assert aioclient_mock.call_count == total
    # Nothing is left: no more request.
    await coordinator.async_refresh()
    assert aioclient_mock.call_count == total


async def test_the_count_of_pages_is_made_once_a_minute(hass, aioclient_mock, monkeypatch) -> None:
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 10)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    entry = network_entry(SEIBU)
    await setup(hass, entry)
    [coordinator] = entry.runtime_data.coordinators
    told = coordinator.pages_progress()
    with patch.object(StationPagesProvider, "_network_pages", side_effect=AssertionError("counted again")):
        assert coordinator.pages_progress() == told


async def test_the_option_whole_network_of_a_network_entry(hass, aioclient_mock, monkeypatch) -> None:
    monkeypatch.setattr(station_pages, "NETWORK_PAGES_PER_SYNC", 10)
    mock_site(aioclient_mock, Site().add(*trains(10)))
    entry = network_entry(SEIBU)
    await setup(hass, entry)
    provider = entry.runtime_data.coordinators[0].provider
    assert provider.whole_network is True
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["step_id"] == "network_entry"
    assert {str(k) for k in result["data_schema"].schema} == {"scan_interval", "api_key", "whole_network", "pause"}
    assert next(k for k in result["data_schema"].schema if k == "whole_network").default() is True
    done = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 90, "api_key": "", "whole_network": False}
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options["whole_network"] is False
    assert entry.runtime_data.coordinators[0].provider.whole_network is False
    # A stop of the company asking for it is enough for the whole network to be read.
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass.data[DOMAIN] == {}


async def test_a_network_entry_alone_has_no_followed_station_and_the_pages_still_have_an_order(
    hass, aioclient_mock, monkeypatch
) -> None:
    # Cost from no station at all: no crash, and every station is as far (the order is the pages').
    where = LineMap(LINES)
    assert where.reach(set()) == {}
    mock_site(aioclient_mock, Site().add(*trains(10)))
    entry = network_entry(SEIBU)
    await setup(hass, entry)
    provider = entry.runtime_data.coordinators[0].provider
    assert not provider._followed
    provider.follow([])
    todo = provider._network_todo(provider._store(), station_pages._wall())
    assert todo == sorted(todo, key=lambda page: (provider._rank(page), 1 << 20, page))
    assert len(todo) + 10 <= len(where.pages_of(s.id for s in STATIONS))


# ── The options, the diagnostics ────────────────────────────────────────────────────────────────────────────────
async def test_options_of_a_network_entry(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = network_entry()
    await setup(hass, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "network_entry")
    # No lines, and no alert source; the companies are not read from pages: no whole network field.
    assert {str(k) for k in result["data_schema"].schema} == {"scan_interval", "api_key", "pause"}
    refused = await hass.config_entries.options.async_configure(
        result["flow_id"], {"scan_interval": 90, "api_key": "x", "pause": {"start": "22:00:00"}}
    )
    assert refused["errors"] == {"base": "invalid_pause"}
    done = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"scan_interval": 90, "api_key": "  new-key ", "pause": {"start": "01:00:00", "end": "02:00:00"}},
    )
    assert done["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options == {
        "pause": {"start": "01:00:00", "end": "02:00:00"},
        "scan_interval": 90,
        "api_key": "new-key",
    }
    for coordinator in entry.runtime_data.coordinators:
        assert coordinator.update_interval.total_seconds() == 90
        assert coordinator.provider.api_key == "new-key"


async def test_diagnostics_of_a_network_entry(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = network_entry()
    await setup(hass, entry)
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert KEY not in json.dumps(diagnostics, default=str)
    assert diagnostics["entry"]["data"]["api_key"] == "**REDACTED**"
    assert diagnostics["entry"]["data"]["kind"] == "network"
    details = diagnostics["network_entry"]
    assert details["api_key_set"] is True
    toei, metro = details["companies"]
    assert (toei["network_key"], toei["stations"], toei["lines"]) == ("odpt:toei", 3, 1)
    assert (metro["network_key"], metro["stations"], metro["lines"]) == ("odpt:tokyo-metro", 2, 1)
    assert toei["pages_read"] is None and toei["pages_total"] is None
    assert toei["last_update_success"] is True and toei["whole_network"] is False
    assert "network" not in diagnostics and "departures" not in diagnostics


async def test_existing_entries_are_unchanged(hass, aioclient_mock) -> None:
    """A stop alone: its own coordinator in `runtime_data`, no group, its sensors as before."""
    mock_world(aioclient_mock)
    stop = toei_stop()
    await setup(hass, stop)
    assert isinstance(stop.runtime_data, NetworkCoordinator)
    assert hass.states.get("sensor.toei_subway_alpha_next_departure").state != "unavailable"
    assert hass.states.get("binary_sensor.toei_subway_alpha_traffic_alert") is not None
