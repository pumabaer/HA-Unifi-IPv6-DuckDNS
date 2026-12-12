"""Button: read the gateway now and push to DuckDNS even if unchanged."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import UdmIpv6ConfigEntry
from .entity import UdmIpv6Entity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: UdmIpv6ConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([ForceUpdateButton(entry.runtime_data, "force_update")])


class ForceUpdateButton(UdmIpv6Entity, ButtonEntity):
    """Force a DuckDNS update."""

    @property
    def available(self) -> bool:
        return True

    async def async_press(self) -> None:
        self.coordinator.request_forced_push()
        await self.coordinator.async_request_refresh()
