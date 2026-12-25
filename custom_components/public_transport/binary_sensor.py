"""Binary sensor: a traffic alert concerns a followed line of the stop, or a line a journey rides."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import entry_stop, is_journey_entry, is_mobility_entry, is_network_entry
from .coordinator import PublicTransportConfigEntry
from .entity import JourneyEntity, PublicTransportEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: PublicTransportConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    if is_journey_entry(entry):
        async_add_entities([JourneyDisruptionSensor(entry, "disruption")])
    # An entry of stations alone has no line, and one of a whole network no stop to tell the alerts of: no alert.
    elif not is_mobility_entry(entry) and not is_network_entry(entry):
        async_add_entities([DisruptionSensor(entry, entry_stop(entry), "disruption")])


class DisruptionSensor(PublicTransportEntity, BinarySensorEntity):
    """On while the network announces a traffic alert on one of the followed lines."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _unrecorded_attributes = frozenset({"alerts"})

    @property
    def is_on(self) -> bool:
        return bool(self.visible_alerts(self.line_ids))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        alerts = self.visible_alerts(self.line_ids)
        return {"level": max((a.level for a in alerts), default=0), "alerts": self.alert_dicts(alerts)}


class JourneyDisruptionSensor(JourneyEntity, BinarySensorEntity):
    """On while the network announces a traffic alert on a line the coming journeys ride."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _unrecorded_attributes = frozenset({"alerts"})

    @property
    def is_on(self) -> bool:
        return bool(self.visible_alerts(self.line_ids(self.journeys)))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        found = self.journeys
        alerts = self.visible_alerts(self.line_ids(found))
        return {"level": max((a.level for a in alerts), default=0), "alerts": self.alert_dicts(found)}
