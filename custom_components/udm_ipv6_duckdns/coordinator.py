"""Polls the gateway and pushes changes to DuckDNS."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    CannotConnect,
    DuckDnsError,
    InvalidAuth,
    NoIPv6,
    async_get_wan_ipv6,
    async_update_duckdns,
)
from .const import (
    CONF_DOMAINS,
    CONF_DUCKDNS_TOKEN,
    CONF_FORCE_HOURS,
    CONF_SCAN_INTERVAL_MIN,
    CONF_TARGET,
    DEFAULT_FORCE_HOURS,
    DEFAULT_SCAN_INTERVAL_MIN,
    DEFAULT_TARGET,
    DOMAIN,
)

_LOGGER = logging.getLogger(__name__)

type UdmIpv6ConfigEntry = ConfigEntry[UdmIpv6Coordinator]


@dataclass
class UdmIpv6Data:
    """What the entities show."""

    ipv6: str | None = None
    last_check: datetime | None = None
    duckdns_last_update: datetime | None = None
    duckdns_ok: bool | None = None
    duckdns_error: str | None = None
    errors: list[str] = field(default_factory=list)


class UdmIpv6Coordinator(DataUpdateCoordinator[UdmIpv6Data]):
    """Reads the WAN IPv6 via SSH and updates DuckDNS when it changes."""

    config_entry: UdmIpv6ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: UdmIpv6ConfigEntry) -> None:
        minutes = entry.options.get(CONF_SCAN_INTERVAL_MIN, DEFAULT_SCAN_INTERVAL_MIN)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=minutes),
        )
        self._session = async_get_clientsession(hass)
        self._pushed_ipv6: str | None = None
        self._force_next = True  # push once after start, like the old automation
        self._state = UdmIpv6Data()

    @property
    def _force_interval(self) -> timedelta | None:
        hours = self.config_entry.options.get(CONF_FORCE_HOURS, DEFAULT_FORCE_HOURS)
        return timedelta(hours=hours) if hours else None

    def request_forced_push(self) -> None:
        """Make the next refresh send the address to DuckDNS even if unchanged."""
        self._force_next = True

    async def _async_update_data(self) -> UdmIpv6Data:
        data = self.config_entry.data
        options = self.config_entry.options
        now = dt_util.utcnow()

        try:
            ipv6 = await async_get_wan_ipv6(
                data[CONF_HOST],
                data[CONF_PORT],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                options.get(CONF_TARGET, DEFAULT_TARGET),
            )
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except (CannotConnect, NoIPv6) as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="read_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        state = self._state
        if state.ipv6 and state.ipv6 != ipv6:
            _LOGGER.info("WAN IPv6 changed from %s to %s", state.ipv6, ipv6)
        state.ipv6 = ipv6
        state.last_check = now

        due = self._force_next or ipv6 != self._pushed_ipv6
        if (
            not due
            and self._force_interval
            and state.duckdns_last_update
            and now - state.duckdns_last_update >= self._force_interval
        ):
            due = True

        if due:
            try:
                await async_update_duckdns(
                    self._session, data[CONF_DOMAINS], data[CONF_DUCKDNS_TOKEN], ipv6
                )
            except DuckDnsError as err:
                _LOGGER.warning("DuckDNS update failed: %s", err)
                state.duckdns_ok = False
                state.duckdns_error = str(err)
                # Try again on the next poll.
            else:
                _LOGGER.debug("DuckDNS AAAA set to %s", ipv6)
                self._pushed_ipv6 = ipv6
                self._force_next = False
                state.duckdns_ok = True
                state.duckdns_error = None
                state.duckdns_last_update = now

        return state
