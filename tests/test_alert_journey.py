"""The alert sources of a journey: united with the network's, and the watch window."""

from __future__ import annotations

from datetime import timedelta

from homeassistant.util import dt as dt_util

from custom_components.public_transport.alerts.hub import get_hub

from . import gtfs_data as data
from .test_alert_sources import INFO, answer, calls, clock, item, later  # noqa: F401
from .test_journey_entry import clear_cache, entity_id, journey_entry, mock_world, setup  # noqa: F401


def sensor_alerts(hass, entry) -> list[dict]:
    return hass.states.get(entity_id(hass, entry, "sensor", "next_journey")).attributes["alerts"]


# ── A journey reads the sources it ticked ────────────────────────────────────────────────────────────────────────
async def test_a_journey_unites_the_network_alerts_and_those_of_ekispert(hass, aioclient_mock) -> None:
    alerts = data.feed(data.alert("a1", "Works", route_id="Mita"))
    mock_world(aioclient_mock, alerts=alerts)
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote")))
    entry = journey_entry(alert_sources=["network", "ekispert"], ekispert_key="KEY-1", ekispert_lines=["65"])
    await setup(hass, entry)
    disruption = hass.states.get(entity_id(hass, entry, "binary_sensor", "disruption"))
    assert disruption.state == "on"
    assert sorted((a["source"], a["title"]) for a in disruption.attributes["alerts"]) == [
        ("Ekispert", "Yamanote: 遅延"),
        ("Toei Subway", "Works"),
    ]
    assert len(calls(aioclient_mock, INFO)) == 1


async def test_a_journey_with_the_default_has_the_network_alerts_only(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock, alerts=data.feed(data.alert("a1", "Works", route_id="Mita")))
    entry = journey_entry()
    await setup(hass, entry)
    assert [a["title"] for a in sensor_alerts(hass, entry)] == ["Works"]
    assert not get_hub(hass) or not get_hub(hass)._regs


async def test_none_gives_a_journey_no_alert(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock, alerts=data.feed(data.alert("a1", "Works", route_id="Mita")))
    entry = journey_entry(alert_sources=[])
    await setup(hass, entry)
    assert hass.states.get(entity_id(hass, entry, "binary_sensor", "disruption")).state == "off"
    assert sensor_alerts(hass, entry) == []


# ── The watch ────────────────────────────────────────────────────────────────────────────────────────────────────
def window_around_now(*, starts_in: float, lasts: float) -> dict:
    local = dt_util.now()
    return {
        "enabled": True,
        "days": list("1234567"),
        "start": (local + timedelta(minutes=starts_in)).strftime("%H:%M"),
        "end": (local + timedelta(minutes=starts_in + lasts)).strftime("%H:%M"),
    }


async def test_outside_the_watch_nothing_is_asked_and_one_check_comes_at_the_opening(hass, aioclient_mock) -> None:
    mock_world(aioclient_mock)
    aioclient_mock.get(INFO, json=answer(item("65", "Yamanote")))
    entry = journey_entry(
        alert_sources=["ekispert"],
        ekispert_key="KEY-1",
        ekispert_lines=["65"],
        watch=window_around_now(starts_in=60, lasts=120),
    )
    await setup(hass, entry)
    assert calls(aioclient_mock, INFO) == []
    await later(hass, 30)
    assert calls(aioclient_mock, INFO) == []
    # The window opens: a check at once, though the interval has not gone by since the start.
    await later(hass, 31)
    assert len(calls(aioclient_mock, INFO)) == 1
    assert [a["title"] for a in sensor_alerts(hass, entry)] == ["Yamanote: 遅延"]
    await later(hass, 10)
    assert len(calls(aioclient_mock, INFO)) == 1
    # Then every interval, and nothing once it closes: the alerts stay, marked stale.
    await later(hass, 21)
    assert len(calls(aioclient_mock, INFO)) == 2
    await later(hass, 120)
    assert len(calls(aioclient_mock, INFO)) == 2
    assert [a["stale"] for a in sensor_alerts(hass, entry)] == [True]
