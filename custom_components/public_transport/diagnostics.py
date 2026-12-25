"""Diagnostics: the entry, the network coordinator state and the departures of the stop (the API key redacted); of a
journey, its networks and the journeys found; of a whole network, each company's timetable and pages read."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

from . import entry_api_key, entry_stop, is_journey_entry, is_mobility_entry, is_network_entry
from .alerts.config import AlertConfig
from .alerts.hub import get_hub
from .const import CONF_MOBILITY, SECRET_KEYS
from .coordinator import JourneyCoordinator, NetworkGroup, PublicTransportConfigEntry
from .journeys import Journey
from .providers import Departure

TO_REDACT = {CONF_API_KEY, *SECRET_KEYS}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: PublicTransportConfigEntry) -> dict[str, Any]:
    entry_data = async_redact_data({"data": dict(entry.data), "options": dict(entry.options)}, TO_REDACT)
    if is_journey_entry(entry):
        return {
            "entry": entry_data,
            "journey": _journey(entry, entry.runtime_data),
            "alert_sources": await _alert_sources(hass, entry),
        }
    if is_network_entry(entry):
        return {"entry": entry_data, "network_entry": _network_entry(entry, entry.runtime_data)}
    coordinator = entry.runtime_data
    stop = None if is_mobility_entry(entry) else entry_stop(entry)
    return {
        "entry": entry_data,
        "alert_sources": await _alert_sources(hass, entry),
        "network": {
            "provider": coordinator.provider.id,
            "network_key": coordinator.provider.key,
            "api_key_set": coordinator.provider.api_key is not None,
            "update_interval": str(coordinator.update_interval),
            "last_update_success": coordinator.last_update_success,
            "last_error": str(coordinator.last_error) if coordinator.last_error else None,
            "sources": coordinator.provider.sources(),
            "stops": sorted(s.key for s in coordinator.stops.values()),
            "lines": len(coordinator.lines),
            "alerts": [a.as_dict() for a in coordinator.alerts],
        },
        "departures": [_departure(d) for d in coordinator.departures_for(stop)] if stop else [],
        "stations": [m.as_dict() for m in coordinator.mobility_for(list(entry.options.get(CONF_MOBILITY, [])))],
    }


async def _alert_sources(hass: HomeAssistant, entry: PublicTransportConfigEntry) -> dict[str, Any]:
    """The sources an entry ticked, and how each was read: when, the error, the number of alerts. Never a key, an
    address or the text of a notification."""
    config = AlertConfig.from_options(entry.options)
    hub = get_hub(hass)
    return {
        "sources": list(config.sources),
        "interval_minutes": config.interval,
        "watch": dict(config.watch),
        "status": hub.status_for(entry.entry_id) if hub else {},
    }


def _network_entry(entry: PublicTransportConfigEntry, group: NetworkGroup) -> dict[str, Any]:
    """Each company of a whole network: its timetable in memory and, read page by page, the pages read."""
    companies = []
    for coordinator in group.coordinators:
        static = getattr(coordinator.provider, "_static", None)
        progress = coordinator.pages_progress()
        companies.append(
            {
                "provider": coordinator.provider.id,
                "network_key": coordinator.provider.key,
                "stations": coordinator.stations(),
                "lines": len(static.lines) if static is not None else None,
                "whole_network": bool(getattr(coordinator.provider, "whole_network", False)),
                "pages_read": progress[0] if progress else None,
                "pages_total": progress[1] if progress else None,
                "timetable_source": getattr(coordinator.provider, "timetable_source", None),
                "fallback": getattr(coordinator.provider, "fallback_details", None) or None,
                "update_interval": str(coordinator.update_interval),
                "last_update_success": coordinator.last_update_success,
                "last_error": str(coordinator.last_error) if coordinator.last_error else None,
                "sources": coordinator.provider.sources(),
            }
        )
    return {"api_key_set": entry_api_key(entry) is not None, "companies": companies}


def _journey(entry: PublicTransportConfigEntry, coordinator: JourneyCoordinator) -> dict[str, Any]:
    return {
        "networks": sorted(coordinator.network_names),
        "api_key_set": entry_api_key(entry) is not None,
        "update_interval": str(coordinator.update_interval),
        "last_update_success": coordinator.last_update_success,
        "last_error": str(coordinator.last_error) if coordinator.last_error else None,
        "sources": {p.key: info for p in coordinator.providers if (info := p.sources())},
        "lines": len(coordinator.lines),
        "alerts": [a.as_dict() for a in coordinator.alerts],
        "journeys": [_journey_summary(j) for j in coordinator.journeys_now()],
    }


def _journey_summary(journey: Journey) -> dict[str, Any]:
    return {
        "departure": journey.departure.isoformat(),
        "arrival": journey.arrival.isoformat(),
        "changes": journey.changes,
        "legs": [
            {
                "type": leg.kind,
                "line": leg.line.short_name if leg.line else None,
                "network": leg.network or None,
                "origin": leg.origin,
                "destination": leg.destination,
                "departure": leg.departure.isoformat(),
                "arrival": leg.arrival.isoformat(),
                "realtime": leg.realtime,
            }
            for leg in journey.legs
        ],
    }


def _departure(d: Departure) -> dict[str, Any]:
    return {
        "line_id": d.line_id,
        "line": d.line,
        "destination": d.destination,
        "departure": d.departure.isoformat(),
        "scheduled": d.scheduled.isoformat() if d.scheduled else None,
        "realtime": d.realtime,
    }
