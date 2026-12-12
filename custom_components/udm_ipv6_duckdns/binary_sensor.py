"""Problem sensor: on when an address can't be read or DuckDNS refuses."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UdmIpv6ConfigEntry
from .entity import UdmIpv6Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: UdmIpv6ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([ProblemSensor(entry.runtime_data, "problem")])


class ProblemSensor(UdmIpv6Entity, BinarySensorEntity):
    """Stays available when reading fails, so the failure itself is visible."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def available(self) -> bool:
        return True

    @property
    def is_on(self) -> bool:
        if not self.coordinator.last_update_success:
            return True
        data = self.coordinator.data
        return data.read_error is not None or data.duckdns_ok is False

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        if not self.coordinator.last_update_success:
            err = self.coordinator.last_exception
            return {"error": str(err) if err else "gateway not readable"}
        data = self.coordinator.data
        errors = [e for e in (data.read_error, data.duckdns_error) if e]
        return {"error": "; ".join(errors) or None}
