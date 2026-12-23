"""The options of an entry's alert sources: the choice is always shown, then one step for each source ticked."""

from __future__ import annotations

import json

from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType

from custom_components.public_transport.alerts import ekispert
from custom_components.public_transport.alerts.hub import get_hub
from custom_components.public_transport.diagnostics import async_get_config_entry_diagnostics

from .test_alert_sources import INFO, answer, calls, clock, item, make_entry, setup  # noqa: F401
from .test_journey_entry import clear_cache, journey_entry, mock_world  # noqa: F401
from .test_journey_entry import setup as setup_journey

LINES = ekispert.LINES_URL
BASE = {"lines": ["0004", "0011"], "scan_interval": 60, "max_departures": 4}


async def configure(hass, flow, values):
    return await hass.config_entries.options.async_configure(flow["flow_id"], values)


def sources_field(result) -> object:
    return next(k for k in result["data_schema"].schema if str(k) == "alert_sources")


async def test_the_choice_is_shown_with_the_network_for_an_entry_that_never_made_it(hass, aioclient_mock) -> None:
    entry = make_entry(hass)
    await setup(hass, aioclient_mock, entry)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    field = sources_field(result)
    assert field.default() == ["network"]
    assert result["data_schema"].schema[field].config["options"] == [
        "network",
        "ekispert",
        "navitime",
        "phone",
    ]
    assert result["data_schema"].schema[field].config["translation_key"] == "alert_sources"
    # The sections come after: the pause is still the last field.
    assert [str(k) for k in result["data_schema"].schema][-1] == "pause"


async def test_none_is_a_choice_and_the_settings_of_the_sources_left_are_kept(hass, aioclient_mock) -> None:
    entry = make_entry(
        hass, alert_sources=["ekispert"], ekispert_key="K1", ekispert_lines=["65"], navitime_host="h.example.jp"
    )
    aioclient_mock.get(INFO, json=answer())
    await setup(hass, aioclient_mock, entry)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    assert sources_field(flow).default() == ["ekispert"]
    result = await configure(hass, flow, {**BASE, "alert_sources": []})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["alert_sources"] == []
    # Not asked for any more, but what was typed is there if the source is ticked again.
    assert entry.options["ekispert_key"] == "K1"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert hass.states.get("binary_sensor.star_republique_traffic_alert").state == "off"
    assert get_hub(hass)._regs == {}


async def test_ekispert_and_the_phone_steps(hass, aioclient_mock) -> None:
    entry = make_entry(hass)
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote")))
    aioclient_mock.get(
        LINES, json={"ResultSet": {"Line": [{"code": "65", "Name": "Yamanote"}, {"code": "7", "Name": "B"}]}}
    )
    await setup(hass, aioclient_mock, entry)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await configure(hass, flow, {**BASE, "alert_sources": ["network", "ekispert", "phone"]})
    # No key yet: no call, and the lines may be typed.
    assert (result["type"], result["step_id"]) == (FlowResultType.FORM, "alert_ekispert")
    assert calls(aioclient_mock, LINES) == []
    result = await configure(hass, flow, {"ekispert_key": "", "ekispert_lines": []})
    assert result["errors"] == {"ekispert_key": "ekispert_key_required"}
    # A key typed: the lines of the service are listed (one call), and one is still required.
    result = await configure(hass, flow, {"ekispert_key": "KEY-A", "ekispert_lines": []})
    assert result["errors"] == {"ekispert_lines": "ekispert_lines_required"}
    assert len(calls(aioclient_mock, LINES)) == 1
    assert calls(aioclient_mock, LINES)[0][1].query == {"key": "KEY-A", "serviceInformationProvider": "rescuenow"}
    field = next(k for k in result["data_schema"].schema if str(k) == "ekispert_lines")
    assert [o["value"] for o in result["data_schema"].schema[field].config["options"]] == ["65", "7"]
    result = await configure(hass, flow, {"ekispert_key": "KEY-A", "ekispert_lines": ["65", "99:100"]})
    assert result["step_id"] == "alert_phone"
    result = await configure(
        hass, flow, {"phone_entity": "sensor.phone", "phone_apps": [], "phone_words": "C4", "phone_duration": 120}
    )
    assert result["errors"] == {"base": "phone_invalid"}
    result = await configure(
        hass,
        flow,
        {
            "phone_entity": "sensor.phone",
            "phone_apps": ["jp.app"],
            "phone_words": "C4 = C4, 遅延",
            "phone_duration": 60,
        },
    )
    # The key sources ask when: the interval.
    assert result["step_id"] == "alert_schedule"
    assert {str(k) for k in result["data_schema"].schema} == {"alert_interval"}
    result = await configure(hass, flow, {"alert_interval": 45})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {
        **BASE,
        "mobility": [],
        "mobility_names": {},
        "api_key": "",
        "alert_sources": ["network", "ekispert", "phone"],
        "ekispert_key": "KEY-A",
        "ekispert_lines": ["65", "99:100"],
        "phone_entity": "sensor.phone",
        "phone_apps": ["jp.app"],
        "phone_words": "C4 = C4, 遅延",
        "phone_duration": 60,
        "alert_interval": 45,
    }
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert len(calls(aioclient_mock, INFO)) == 1
    assert calls(aioclient_mock, INFO)[0][1].query["operationLineCode"] == "100:65:99"
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert diagnostics["entry"]["options"]["ekispert_key"] == "**REDACTED**"
    assert "KEY-A" not in json.dumps(diagnostics, default=str)
    assert diagnostics["alert_sources"]["interval_minutes"] == 45


async def test_ekispert_without_the_alert_function_in_the_contract(hass, aioclient_mock) -> None:
    entry = make_entry(hass, alert_sources=["ekispert"], ekispert_key="KEY-A", ekispert_lines=["65"])
    aioclient_mock.get(INFO, status=403)
    aioclient_mock.get(LINES, status=403)
    await setup(hass, aioclient_mock, entry)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await configure(hass, flow, {**BASE, "alert_sources": ["ekispert"]})
    assert (result["step_id"], result["errors"]) == ("alert_ekispert", {"base": "ekispert_forbidden"})
    # The saved lines are still offered, to type them again.
    field = next(k for k in result["data_schema"].schema if str(k) == "ekispert_lines")
    assert [o["value"] for o in result["data_schema"].schema[field].config["options"]] == ["65"]
    aioclient_mock.clear_requests()
    aioclient_mock.get(LINES, status=500)
    result = await configure(hass, flow, {"ekispert_key": "KEY-A", "ekispert_lines": []})
    assert result["errors"]["base"] == "ekispert_unavailable"


async def test_navitime_step(hass, aioclient_mock) -> None:
    entry = make_entry(hass)
    await setup(hass, aioclient_mock, entry)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    result = await configure(hass, flow, {**BASE, "alert_sources": ["navitime"]})
    assert result["step_id"] == "alert_navitime"
    for bad in ("https://h.example.jp", "h.example.jp/x", "localhost"):
        result = await configure(
            hass, flow, {"navitime_host": bad, "navitime_cid": "cid", "navitime_links": ["00000769.1"]}
        )
        assert result["errors"] == {"base": "navitime_invalid"}
    result = await configure(
        hass, flow, {"navitime_host": "Api.Example.JP", "navitime_cid": "cid-1", "navitime_links": ["00000769.1"]}
    )
    assert result["step_id"] == "alert_schedule"
    result = await configure(hass, flow, {"alert_interval": 30})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert (entry.options["navitime_host"], entry.options["navitime_cid"]) == ("api.example.jp", "cid-1")


# ── A journey ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_a_journey_has_a_watch_that_must_be_whole(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    entry = journey_entry()
    await setup_journey(hass, entry)
    flow = await hass.config_entries.options.async_init(entry.entry_id)
    field = sources_field(flow)
    assert flow["data_schema"].schema[field].config["options"] == ["network", "ekispert", "navitime", "phone"]
    result = await configure(hass, flow, {"scan_interval": 60, "max_departures": 5, "alert_sources": ["navitime"]})
    assert result["step_id"] == "alert_navitime"
    result = await configure(
        hass, flow, {"navitime_host": "api.example.jp", "navitime_cid": "cid", "navitime_links": ["00000769.1"]}
    )
    assert result["step_id"] == "alert_schedule"
    assert {str(k) for k in result["data_schema"].schema} == {"alert_interval", "watch"}
    for watch in ({"start": "07:00:00"}, {"start": "07:00:00", "end": "07:00:00"}):
        result = await configure(hass, flow, {"alert_interval": 30, "watch": {"enabled": True, **watch}})
        assert result["errors"] == {"base": "invalid_watch"}
    result = await configure(
        hass,
        flow,
        {"alert_interval": 30, "watch": {"enabled": True, "days": ["1", "2"], "start": "23:00:00", "end": "01:00:00"}},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options["alert_sources"] == ["navitime"]
    assert entry.options["watch"] == {"enabled": True, "days": ["1", "2"], "start": "23:00:00", "end": "01:00:00"}
