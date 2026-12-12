"""Polls the gateway and keeps DuckDNS up to date."""

from __future__ import annotations

from dataclasses import dataclass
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
    async_resolve_ipv4,
    async_update_duckdns,
)
from .const import (
    CONF_DOMAINS,
    CONF_DUCKDNS_TOKEN,
    CONF_FORCE_HOURS,
    CONF_RECORDS,
    CONF_SCAN_INTERVAL_MIN,
    CONF_TARGET,
    DEFAULT_FORCE_HOURS,
    DEFAULT_RECORDS,
    DEFAULT_SCAN_INTERVAL_MIN,
    DEFAULT_TARGET,
    DOMAIN,
    RECORDS_IPV4,
    RECORDS_IPV6,
)

_LOGGER = logging.getLogger(__name__)

type UdmIpv6ConfigEntry = ConfigEntry[UdmIpv6Coordinator]


@dataclass
class UdmIpv6Data:
    """What the entities show."""

    ipv6: str | None = None
    last_check: datetime | None = None
    duckdns_ipv4: str | None = None
    duckdns_ipv6: str | None = None
    duckdns_last_update: datetime | None = None
    duckdns_ok: bool | None = None
    duckdns_error: str | None = None


class UdmIpv6Coordinator(DataUpdateCoordinator[UdmIpv6Data]):
    """Reads the WAN IPv6 via SSH and updates DuckDNS.

    What is sent depends on the "records" option:
    - both: IPv6 from the gateway, IPv4 auto-detected by DuckDNS
    - ipv4: only IPv4 (auto-detected by DuckDNS), AAAA record untouched, no SSH
    - ipv6: only IPv6; the current A record is sent back unchanged
    """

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
        self._force_next = True  # push once after start
        self._state = UdmIpv6Data()

    @property
    def records(self) -> str:
        return self.config_entry.options.get(CONF_RECORDS, DEFAULT_RECORDS)

    @property
    def _force_interval(self) -> timedelta | None:
        hours = self.config_entry.options.get(CONF_FORCE_HOURS, DEFAULT_FORCE_HOURS)
        return timedelta(hours=hours) if hours else None

    def request_forced_push(self) -> None:
        """Make the next refresh contact DuckDNS even if nothing changed."""
        self._force_next = True

    async def _async_read_ipv6(self) -> str:
        data = self.config_entry.data
        try:
            return await async_get_wan_ipv6(
                data[CONF_HOST],
                data[CONF_PORT],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                self.config_entry.options.get(CONF_TARGET, DEFAULT_TARGET),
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

    async def _async_update_data(self) -> UdmIpv6Data:
        data = self.config_entry.data
        state = self._state
        now = dt_util.utcnow()
        records = self.records

        ipv6: str | None = None
        if records != RECORDS_IPV4:
            ipv6 = await self._async_read_ipv6()
            if state.ipv6 and state.ipv6 != ipv6:
                _LOGGER.info("WAN IPv6 changed from %s to %s", state.ipv6, ipv6)
        state.ipv6 = ipv6
        state.last_check = now

        if records == RECORDS_IPV6:
            # Only the AAAA record: contact DuckDNS when the address changed.
            due = self._force_next or ipv6 != self._pushed_ipv6
        else:
            # The public IPv4 is only known to DuckDNS (auto-detection), so a
            # change can only be noticed by asking every time.
            due = True
        if (
            not due
            and self._force_interval
            and state.duckdns_last_update
            and now - state.duckdns_last_update >= self._force_interval
        ):
            due = True

        if due:
            ipv4_keep = None
            if records == RECORDS_IPV6:
                first = data[CONF_DOMAINS].split(",")[0]
                ipv4_keep = await async_resolve_ipv4(f"{first}.duckdns.org")
                if ipv4_keep is None:
                    _LOGGER.debug(
                        "No A record found for %s.duckdns.org; DuckDNS may fill one in",
                        first,
                    )
            try:
                result = await async_update_duckdns(
                    self._session,
                    data[CONF_DOMAINS],
                    data[CONF_DUCKDNS_TOKEN],
                    ipv6=ipv6,
                    ipv4=ipv4_keep,
                )
            except DuckDnsError as err:
                _LOGGER.warning("DuckDNS update failed: %s", err)
                state.duckdns_ok = False
                state.duckdns_error = str(err)
            else:
                if result.changed:
                    _LOGGER.info(
                        "DuckDNS updated: IPv4 %s, IPv6 %s", result.ipv4, result.ipv6
                    )
                self._pushed_ipv6 = ipv6
                self._force_next = False
                state.duckdns_ok = True
                state.duckdns_error = None
                state.duckdns_ipv4 = result.ipv4
                state.duckdns_ipv6 = result.ipv6
                state.duckdns_last_update = now

        return state
