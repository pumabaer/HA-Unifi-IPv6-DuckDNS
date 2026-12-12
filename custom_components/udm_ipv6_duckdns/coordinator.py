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
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    CannotConnect,
    DuckDnsError,
    InvalidAuth,
    async_read_sources,
    async_resolve_ipv4,
    async_update_duckdns,
    get_sources,
    iface_of,
    needs_ssh,
)
from .const import (
    CONF_DOMAINS,
    CONF_DUCKDNS_TOKEN,
    CONF_FORCE_HOURS,
    CONF_SCAN_INTERVAL_MIN,
    CONF_SETTLE_SECONDS,
    CONF_TARGET,
    DEFAULT_FORCE_HOURS,
    DEFAULT_SCAN_INTERVAL_MIN,
    DEFAULT_SETTLE_SECONDS,
    DEFAULT_TARGET,
    DOMAIN,
    SRC_AUTO,
)

_LOGGER = logging.getLogger(__name__)

type UdmIpv6ConfigEntry = ConfigEntry[UdmIpv6Coordinator]


@dataclass
class UdmIpv6Data:
    """What the entities show."""

    ipv4: str | None = None
    ipv6: str | None = None
    last_check: datetime | None = None
    read_error: str | None = None
    duckdns_ipv4: str | None = None
    duckdns_ipv6: str | None = None
    duckdns_last_update: datetime | None = None
    duckdns_ok: bool | None = None
    duckdns_error: str | None = None


class UdmIpv6Coordinator(DataUpdateCoordinator[UdmIpv6Data]):
    """Reads the WAN addresses via SSH and updates DuckDNS.

    One source per address family (options ipv4_source / ipv6_source):
    - IPv4: off (A record unchanged) / auto (DuckDNS detects it) /
      iface:<name> (public IPv4 of that WAN interface)
    - IPv6: off (AAAA unchanged) / active (WAN in use) / iface:<name>
    A changed address is only sent after it was read twice, `settle` s apart.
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
        self._pushed: dict[str, str | None] = {"ipv4": None, "ipv6": None}
        self._candidate: dict[str, tuple[str, datetime] | None] = {
            "ipv4": None,
            "ipv6": None,
        }
        self._force_next = True  # push once after start
        self._state = UdmIpv6Data()
        self._recheck_unsub = None
        self.ipv4_source, self.ipv6_source = get_sources(entry.options)

    @property
    def _force_interval(self) -> timedelta | None:
        hours = self.config_entry.options.get(CONF_FORCE_HOURS, DEFAULT_FORCE_HOURS)
        return timedelta(hours=hours) if hours else None

    def request_forced_push(self) -> None:
        """Make the next refresh contact DuckDNS even if nothing changed."""
        self._force_next = True

    async def async_shutdown(self) -> None:
        if self._recheck_unsub:
            self._recheck_unsub()
            self._recheck_unsub = None
        await super().async_shutdown()

    def _schedule_recheck(self, seconds: int) -> None:
        if self._recheck_unsub:
            self._recheck_unsub()

        async def _recheck(_now: datetime) -> None:
            self._recheck_unsub = None
            await self.async_refresh()

        self._recheck_unsub = async_call_later(self.hass, seconds + 1, _recheck)

    def _confirm(self, family: str, value: str | None, now: datetime) -> str | None:
        """Return the address once it has been read twice, `settle` s apart.

        A new address is not sent at once: SSH is asked again after the
        settle time, and only an address that is still the same is sent.
        Right after a WAN switch or prefix change the gateway can briefly
        report the old address.
        """
        if value is None:
            self._candidate[family] = None
            return None
        settle = int(
            self.config_entry.options.get(CONF_SETTLE_SECONDS, DEFAULT_SETTLE_SECONDS)
        )
        if not settle or value == self._pushed[family]:
            self._candidate[family] = None
            return value
        candidate = self._candidate[family]
        if candidate and candidate[0] == value:
            waited = now - candidate[1]
            if waited >= timedelta(seconds=settle):
                self._candidate[family] = None
                return value
            self._schedule_recheck(max(1, settle - int(waited.total_seconds())))
            return None
        _LOGGER.info(
            "WAN %s now %s, reading again in %s s before sending it to DuckDNS",
            "IPv4" if family == "ipv4" else "IPv6",
            value,
            settle,
        )
        self._candidate[family] = (value, now)
        self._schedule_recheck(settle)
        return None

    async def _async_read(self) -> tuple[str | None, str | None, str | None]:
        data = self.config_entry.data
        try:
            ipv4, ipv6, errors = await async_read_sources(
                data[CONF_HOST],
                data[CONF_PORT],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                self.ipv4_source,
                self.ipv6_source,
                self.config_entry.options.get(CONF_TARGET, DEFAULT_TARGET),
            )
        except InvalidAuth as err:
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from err
        except CannotConnect as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="read_failed",
                translation_placeholders={"error": str(err)},
            ) from err
        error = "; ".join(str(e) for e in errors) or None
        if error:
            _LOGGER.warning("Gateway address not usable: %s", error)
        return ipv4, ipv6, error

    async def _async_update_data(self) -> UdmIpv6Data:
        data = self.config_entry.data
        state = self._state
        now = dt_util.utcnow()

        ipv4 = ipv6 = None
        state.read_error = None
        if needs_ssh(self.ipv4_source, self.ipv6_source):
            ipv4, ipv6, state.read_error = await self._async_read()
        for family, old, new in (("ipv4", state.ipv4, ipv4), ("ipv6", state.ipv6, ipv6)):
            if old and new and old != new:
                _LOGGER.info("WAN %s changed from %s to %s", family, old, new)
        state.ipv4, state.ipv6 = ipv4, ipv6
        state.last_check = now
        confirmed4 = self._confirm("ipv4", ipv4, now)
        confirmed6 = self._confirm("ipv6", ipv6, now)

        if self.ipv4_source == SRC_AUTO:
            # The public IPv4 is only known to DuckDNS (auto-detection), so a
            # change can only be noticed by asking every time. Addresses not
            # confirmed yet are left out, so their record stays as it is.
            due = True
        else:
            sendable = {"ipv4": confirmed4, "ipv6": confirmed6}
            due = any(v is not None for v in sendable.values()) and (
                self._force_next
                or any(
                    v is not None and v != self._pushed[k] for k, v in sendable.items()
                )
                or (
                    self._force_interval is not None
                    and state.duckdns_last_update is not None
                    and now - state.duckdns_last_update >= self._force_interval
                )
            )

        if due:
            send4 = confirmed4
            if send4 is None and self.ipv4_source != SRC_AUTO:
                # Without ip= DuckDNS may fill in the IPv4 the request comes
                # from (Home Assistant's), so send the current A record back.
                first = data[CONF_DOMAINS].split(",")[0]
                send4 = await async_resolve_ipv4(f"{first}.duckdns.org")
                if send4 is None:
                    _LOGGER.debug(
                        "No A record found for %s.duckdns.org; DuckDNS may fill one in",
                        first,
                    )
            try:
                result = await async_update_duckdns(
                    self._session,
                    data[CONF_DOMAINS],
                    data[CONF_DUCKDNS_TOKEN],
                    ipv6=confirmed6,
                    ipv4=send4,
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
                if confirmed4 is not None:
                    self._pushed["ipv4"] = confirmed4
                if confirmed6 is not None:
                    self._pushed["ipv6"] = confirmed6
                self._force_next = False
                state.duckdns_ok = True
                state.duckdns_error = None
                state.duckdns_ipv4 = result.ipv4
                state.duckdns_ipv6 = result.ipv6
                state.duckdns_last_update = now

        return state

    @property
    def ipv4_iface(self) -> str | None:
        return iface_of(self.ipv4_source)
