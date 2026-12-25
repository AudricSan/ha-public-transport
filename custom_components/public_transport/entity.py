"""Base entities: one service device per followed stop (or per entry of bike-share stations and park-and-rides), and
one per journey, and one per company of a whole network."""

from __future__ import annotations

from collections.abc import Callable, Collection
from dataclasses import replace
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .alerts.config import AlertConfig
from .alerts.hub import get_hub, signal
from .const import CONF_LINES, CONF_MAX_DEPARTURES, DEFAULT_MAX_JOURNEYS, DOMAIN
from .coordinator import JourneyCoordinator, NetworkCoordinator, PublicTransportConfigEntry
from .journeys import Journey, Leg
from .providers import Alert, Departure, Line, Stop
from .providers.base import by_level


def alert_records(alerts: list[Alert], name: Callable[[str], str], followed: Collection[str]) -> list[dict[str, Any]]:
    """Alerts for the attributes, each with the names of the followed lines it concerns."""
    return [{**alert.as_dict(), "lines": [name(lid) for lid in alert.line_ids if lid in followed]} for alert in alerts]


class AlertSources:
    """What the entities of an entry share to show its alerts: the sources it ticked (an entry made before the choice
    existed has the network's, as it always had), and the update when a source of the hub changes."""

    entry: PublicTransportConfigEntry
    hass: HomeAssistant

    @property
    def alert_config(self) -> AlertConfig:
        return AlertConfig.from_options(self.entry.options)

    def extra_alerts(self) -> list[Alert]:
        """The alerts of the other sources (each carries its source's name and whether it is stale)."""
        hub = get_hub(self.hass)
        return hub.alerts_for(self.entry.entry_id) if hub else []

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, signal(self.entry.entry_id), self.async_write_ha_state)
        )


class PublicTransportEntity(AlertSources, CoordinatorEntity[NetworkCoordinator]):
    """An entity of a followed stop, attached to the stop's device."""

    _attr_has_entity_name = True

    def __init__(self, entry: PublicTransportConfigEntry, stop: Stop | None, key: str) -> None:
        super().__init__(entry.runtime_data)
        provider = entry.runtime_data.provider
        self.entry = entry
        self.stop = stop
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_attribution = provider.attribution
        if stop is None:
            # Stations alone: « STAR bikes and park-and-rides », named in the user's language.
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, entry.entry_id)},
                translation_key="mobility",
                translation_placeholders={"network": provider.network_name},
                manufacturer=provider.network_name,
                entry_type=DeviceEntryType.SERVICE,
                configuration_url=provider.url,
            )
            return
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"{provider.network_name} {stop.name}",
            manufacturer=provider.network_name,
            model=stop.mode.capitalize(),
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=provider.url,
        )

    @property
    def available(self) -> bool:
        # Unavailable until the first departures of the network are fetched (in the background, after setup).
        return super().available and self.coordinator.data is not None

    @property
    def line_ids(self) -> list[str]:
        return list(self.entry.options.get(CONF_LINES, []))

    def line(self, line_id: str, fallback: str | None = None) -> Line:
        names: dict[str, str] = self.entry.data.get("line_names", {})
        return self.coordinator.lines.get(line_id) or Line(
            id=line_id, short_name=fallback or names.get(line_id, line_id)
        )

    def departure_dict(self, departure: Departure) -> dict[str, Any]:
        line = self.line(departure.line_id, departure.line)
        return {
            "line_id": departure.line_id,
            "mode": line.mode or self.stop.mode,
            "line": line.short_name,
            "train_number": departure.train_number,
            "color": line.color,
            "text_color": line.text_color,
            "destination": departure.destination,
            "direction": departure.direction,
            "departure": departure.departure.isoformat(),
            "scheduled": departure.scheduled.isoformat() if departure.scheduled else None,
            "delay": departure.delay,
            "realtime": departure.realtime,
        }

    def visible_alerts(self, line_ids: list[str], *, lines_only: bool = False) -> list[Alert]:
        """The alerts of the sources the entry ticked, the gravest first. The network's are those of the lines (and the
        network-wide ones, capped); the others belong to the entry, `lines_only` keeping those of the lines."""
        found: list[Alert] = []
        if self.alert_config.network:
            name = self.coordinator.provider.network_name
            found = [replace(a, source=a.source or name) for a in self.coordinator.alerts_for(line_ids)]
        extra = self.extra_alerts()
        if lines_only:
            extra = [a for a in extra if set(a.line_ids) & set(line_ids)]
        return by_level(found + extra)

    def alert_dicts(self, alerts: list[Alert]) -> list[dict[str, Any]]:
        return alert_records(alerts, lambda lid: self.line(lid).short_name, self.line_ids)


class NetworkEntity(CoordinatorEntity[NetworkCoordinator]):
    """An entity of one company of a whole network entry, on a device of that company (a company has its own
    coordinator, the one a stop of that company uses, so the entry's `runtime_data` is the group of them)."""

    _attr_has_entity_name = True

    def __init__(self, entry: PublicTransportConfigEntry, coordinator: NetworkCoordinator, key: str) -> None:
        super().__init__(coordinator)
        provider = coordinator.provider
        self.entry = entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{provider.key}_{key}"
        self._attr_attribution = provider.attribution
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}_{provider.key}")},
            name=provider.network_name,
            manufacturer=provider.network_name,
            model="Network",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=provider.url,
        )


class JourneyEntity(AlertSources, CoordinatorEntity[JourneyCoordinator]):
    """An entity of a journey, attached to the journey's device."""

    _attr_has_entity_name = True

    def __init__(self, entry: PublicTransportConfigEntry, key: str) -> None:
        super().__init__(entry.runtime_data)
        coordinator = entry.runtime_data
        self.entry = entry
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_attribution = coordinator.attribution
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=coordinator.title,
            manufacturer=", ".join(coordinator.network_names.values()),
            model="Journey",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=coordinator.providers[0].url,
        )

    @property
    def available(self) -> bool:
        # Unavailable until the first journeys are found (in the background, after setup).
        return super().available and self.coordinator.data is not None

    @property
    def journeys(self) -> list[Journey]:
        """The journeys still to come, as many as the entry keeps."""
        limit = int(self.entry.options.get(CONF_MAX_DEPARTURES, DEFAULT_MAX_JOURNEYS))
        return self.coordinator.journeys_now()[:limit]

    @staticmethod
    def line_ids(journeys: list[Journey]) -> list[str]:
        """The lines the journeys ride, each once."""
        return list(dict.fromkeys(part.line_id for journey in journeys for leg in journey.trains for part in leg.parts))

    def visible_alerts(self, line_ids: list[str]) -> list[Alert]:
        """The alerts of the sources the journey ticked: the network's on the lines it rides, and the others."""
        found: list[Alert] = []
        if self.alert_config.network:
            names = self.coordinator.network_names
            found = [
                replace(a, source=a.source or names.get(a.id.partition("|")[0], ""))
                for a in self.coordinator.alerts_for(line_ids)
            ]
        return by_level(found + self.extra_alerts())

    def alert_dicts(self, journeys: list[Journey]) -> list[dict[str, Any]]:
        """The alerts on the lines the journeys ride."""
        lines = self.coordinator.lines
        ids = self.line_ids(journeys)
        return alert_records(
            self.visible_alerts(ids),
            lambda lid: lines[lid].short_name if lid in lines else lid.partition("|")[2],
            ids,
        )

    def departure_dict(self, journey: Journey) -> dict[str, Any]:
        """A journey as a departure of a stop (what the card lists): the first train, towards the arrival station."""
        first = journey.trains[0]
        line = first.line
        shift = journey.departure - first.departure
        return {
            "line_id": first.line_id,
            "mode": (line.mode if line else None) or "train",
            "line": line.short_name if line else first.line_id.partition("|")[2],
            "train_number": first.train_number,
            "color": line.color if line else None,
            "text_color": line.text_color if line else None,
            "destination": self.coordinator.destination.name,
            "direction": None,
            "departure": journey.departure.isoformat(),
            "scheduled": (first.scheduled + shift).isoformat() if first.scheduled else None,
            "delay": first.delay,
            "realtime": first.realtime,
        }

    def journey_dict(self, journey: Journey) -> dict[str, Any]:
        return {
            "departure": journey.departure.isoformat(),
            "arrival": journey.arrival.isoformat(),
            "duration": journey.minutes,
            "changes": journey.changes,
            "realtime": any(leg.realtime for leg in journey.trains),
            "legs": [self.leg_dict(leg) for leg in journey.legs],
        }

    def leg_dict(self, leg: Leg) -> dict[str, Any]:
        line = leg.line
        return {
            "type": leg.kind,
            "line_id": leg.line_id or None,
            "line": (line.short_name if line else leg.line_id.partition("|")[2]) or None,
            "color": line.color if line else None,
            "text_color": line.text_color if line else None,
            # A train that goes on on the rails of another company lists them all.
            "network": ", ".join(
                dict.fromkeys(
                    name for part in leg.parts if (name := self.coordinator.network_names.get(part.network)) is not None
                )
            )
            or None,
            "direction": leg.direction or None,
            "train_number": leg.train_number,
            "origin": leg.origin,
            "departure": leg.departure.isoformat(),
            "destination": leg.destination,
            "arrival": leg.arrival.isoformat(),
            "scheduled": leg.scheduled.isoformat() if leg.scheduled else None,
            "delay": leg.delay,
            "realtime": leg.realtime,
        }
