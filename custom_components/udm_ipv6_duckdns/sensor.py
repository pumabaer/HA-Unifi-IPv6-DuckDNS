"""Sensors: WAN IPv6 and time of the last DuckDNS update."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import RECORDS_IPV4
from .coordinator import UdmIpv6ConfigEntry
from .entity import UdmIpv6Entity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: UdmIpv6ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        DuckDnsLastUpdateSensor(coordinator, "duckdns_last_update"),
        DuckDnsIpv4Sensor(coordinator, "duckdns_ipv4"),
    ]
    if coordinator.records != RECORDS_IPV4:
        entities.insert(0, WanIpv6Sensor(coordinator, "wan_ipv6"))
    async_add_entities(entities)


class WanIpv6Sensor(UdmIpv6Entity, SensorEntity):
    """Current global IPv6 address of the gateway."""

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.ipv6

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        last = self.coordinator.data.last_check
        return {"last_check": last.isoformat() if last else None}


class DuckDnsLastUpdateSensor(UdmIpv6Entity, SensorEntity):
    """When DuckDNS last accepted an update."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> datetime | None:
        return self.coordinator.data.duckdns_last_update


class DuckDnsIpv4Sensor(UdmIpv6Entity, SensorEntity):
    """IPv4 address DuckDNS has for the domain (its last answer)."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self) -> str | None:
        return self.coordinator.data.duckdns_ipv4
