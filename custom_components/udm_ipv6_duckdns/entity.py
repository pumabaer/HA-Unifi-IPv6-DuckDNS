"""Shared entity base."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DOMAINS, DOMAIN
from .coordinator import UdmIpv6Coordinator


class UdmIpv6Entity(CoordinatorEntity[UdmIpv6Coordinator]):
    """Base entity, all entities belong to one service device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: UdmIpv6Coordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        first_domain = entry.data[CONF_DOMAINS].split(",")[0]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"IPv6 DuckDNS ({first_domain}.duckdns.org)",
            manufacturer="UniFi / DuckDNS",
            model="WAN IPv6 → DuckDNS",
            entry_type=DeviceEntryType.SERVICE,
        )
