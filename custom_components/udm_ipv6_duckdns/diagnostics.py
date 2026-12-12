"""Diagnostics download, with secrets removed."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .const import CONF_DUCKDNS_TOKEN
from .coordinator import UdmIpv6ConfigEntry

TO_REDACT = {CONF_PASSWORD, CONF_DUCKDNS_TOKEN}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: UdmIpv6ConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    return {
        "data": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "last_update_success": coordinator.last_update_success,
        "state": asdict(coordinator.data) if coordinator.data else None,
    }
