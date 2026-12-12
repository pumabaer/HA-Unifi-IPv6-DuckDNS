"""UniFi IPv6 → DuckDNS.

Reads the public IPv6 address of a UniFi gateway (UDM, UDM Pro/Max, UXG,
UCG, ...) over SSH and keeps a DuckDNS AAAA record up to date.
"""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .coordinator import UdmIpv6ConfigEntry, UdmIpv6Coordinator

PLATFORMS: list[Platform] = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: UdmIpv6ConfigEntry) -> bool:
    """Set up from a config entry."""
    coordinator = UdmIpv6Coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_on_options))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: UdmIpv6ConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_on_options(hass: HomeAssistant, entry: UdmIpv6ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
