"""Config flow: gateway login, DuckDNS domain and token, address sources."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    FAMILY_V4,
    FAMILY_V6,
    CannotConnect,
    DuckDnsError,
    IfAddr,
    InvalidAuth,
    async_read_gateway,
    async_read_sources,
    async_resolve_ipv4,
    async_update_duckdns,
    get_sources,
    iface_of,
    normalize_domains,
    wan_candidates,
)
from .const import (
    CONF_DOMAINS,
    CONF_DUCKDNS_TOKEN,
    CONF_FORCE_HOURS,
    CONF_IPV4_SOURCE,
    CONF_IPV6_SOURCE,
    CONF_SCAN_INTERVAL_MIN,
    CONF_SETTLE_SECONDS,
    CONF_TARGET,
    DEFAULT_FORCE_HOURS,
    DEFAULT_IPV4_SOURCE,
    DEFAULT_IPV6_SOURCE,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL_MIN,
    DEFAULT_SETTLE_SECONDS,
    DEFAULT_TARGET,
    DEFAULT_USERNAME,
    DOMAIN,
    IFACE_PREFIX,
    SRC_ACTIVE,
    SRC_AUTO,
    SRC_OFF,
)

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))

Interfaces = dict[str, dict[str, list[IfAddr]]]


def _user_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): str,
            vol.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): vol.All(
                vol.Coerce(int), vol.Range(min=1, max=65535)
            ),
            vol.Required(
                CONF_USERNAME, default=defaults.get(CONF_USERNAME, DEFAULT_USERNAME)
            ): str,
            vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR,
            vol.Required(CONF_DOMAINS, default=defaults.get(CONF_DOMAINS, "")): str,
            vol.Required(CONF_DUCKDNS_TOKEN): PASSWORD_SELECTOR,
        }
    )


def _source_selector(
    key: str, fixed: list[str], interfaces: Interfaces, family: str, current: str
) -> SelectSelector:
    """Fixed choices plus the WAN interfaces the gateway reported.

    The fixed choices are translated (selector.<key>.options), interfaces are
    shown as "eth8 – 2a02:…". A configured interface that has no address at
    the moment stays selectable.
    """
    options = [SelectOptionDict(value=v, label=v) for v in fixed]
    for name, addr in wan_candidates(interfaces, family).items():
        label = f"{name} – {addr.address}"
        if not addr.public:
            label += " (privat/CGNAT)"
        options.append(SelectOptionDict(value=IFACE_PREFIX + name, label=label))
    if iface_of(current) and current not in {o["value"] for o in options}:
        options.append(
            SelectOptionDict(value=current, label=f"{iface_of(current)} – ?")
        )
    return SelectSelector(
        SelectSelectorConfig(
            options=options, translation_key=key, mode=SelectSelectorMode.DROPDOWN
        )
    )


def _sources_fields(interfaces: Interfaces, v4: str, v6: str) -> dict:
    return {
        vol.Required(CONF_IPV4_SOURCE, default=v4): _source_selector(
            CONF_IPV4_SOURCE, [SRC_AUTO, SRC_OFF], interfaces, FAMILY_V4, v4
        ),
        vol.Required(CONF_IPV6_SOURCE, default=v6): _source_selector(
            CONF_IPV6_SOURCE, [SRC_ACTIVE, SRC_OFF], interfaces, FAMILY_V6, v6
        ),
    }


async def _list_interfaces(data: Mapping[str, Any]) -> Interfaces:
    reading = await async_read_gateway(
        data[CONF_HOST],
        data[CONF_PORT],
        data[CONF_USERNAME],
        data[CONF_PASSWORD],
        route_target=None,
        addresses=True,
    )
    return reading.interfaces


async def _read_checked(
    data: Mapping[str, Any], v4: str, v6: str, target: str
) -> tuple[str | None, str | None, dict[str, str]]:
    """Read the chosen addresses; every chosen source must deliver one."""
    if v4 == SRC_OFF and v6 == SRC_OFF:
        return None, None, {"base": "nothing_selected"}
    try:
        ipv4, ipv6, problems = await async_read_sources(
            data[CONF_HOST],
            data[CONF_PORT],
            data[CONF_USERNAME],
            data[CONF_PASSWORD],
            v4,
            v6,
            target,
        )
    except InvalidAuth:
        return None, None, {"base": "invalid_auth"}
    except CannotConnect:
        return None, None, {"base": "cannot_connect"}
    except Exception:
        _LOGGER.exception("Unexpected error while reading the gateway")
        return None, None, {"base": "unknown"}
    if problems:
        return None, None, {"base": problems[0].key}
    return ipv4, ipv6, {}


async def _validate(
    hass: HomeAssistant, data: Mapping[str, Any], v4: str, v6: str
) -> dict[str, str]:
    """Read the chosen addresses and update DuckDNS once."""
    ipv4, ipv6, errors = await _read_checked(data, v4, v6, DEFAULT_TARGET)
    if errors:
        return errors
    if v4 == SRC_OFF:
        first = data[CONF_DOMAINS].split(",")[0]
        ipv4 = await async_resolve_ipv4(f"{first}.duckdns.org")
    try:
        await async_update_duckdns(
            async_get_clientsession(hass),
            data[CONF_DOMAINS],
            data[CONF_DUCKDNS_TOKEN],
            ipv6=ipv6,
            ipv4=ipv4,
        )
    except DuckDnsError:
        return {"base": "duckdns_failed"}
    return {}


class UdmIpv6ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the integration."""

    VERSION = 1

    def __init__(self) -> None:
        self._data: dict[str, Any] = {}
        self._interfaces: Interfaces = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Gateway login and DuckDNS; the gateway is asked for its WANs."""
        errors: dict[str, str] = {}
        if user_input is not None:
            user_input[CONF_DOMAINS] = normalize_domains(user_input[CONF_DOMAINS])
            if not user_input[CONF_DOMAINS]:
                errors[CONF_DOMAINS] = "no_domain"
            else:
                await self.async_set_unique_id(
                    f"{user_input[CONF_HOST]}|{user_input[CONF_DOMAINS]}"
                )
                self._abort_if_unique_id_configured()
                try:
                    self._interfaces = await _list_interfaces(user_input)
                except InvalidAuth:
                    errors["base"] = "invalid_auth"
                except CannotConnect:
                    errors["base"] = "cannot_connect"
                except Exception:
                    _LOGGER.exception("Unexpected error while reading the gateway")
                    errors["base"] = "unknown"
                else:
                    self._data = user_input
                    return await self.async_step_sources()
        # Refill the form after an error, but never echo the secrets back.
        keep = {
            k: v
            for k, v in (user_input or {}).items()
            if k not in (CONF_PASSWORD, CONF_DUCKDNS_TOKEN)
        }
        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(keep),
            errors=errors,
        )

    async def async_step_sources(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Which address goes to DuckDNS, from which WAN."""
        errors: dict[str, str] = {}
        v4 = DEFAULT_IPV4_SOURCE
        v6 = DEFAULT_IPV6_SOURCE
        if user_input is not None:
            v4 = user_input[CONF_IPV4_SOURCE]
            v6 = user_input[CONF_IPV6_SOURCE]
            errors = await _validate(self.hass, self._data, v4, v6)
            if not errors:
                first = self._data[CONF_DOMAINS].split(",")[0]
                return self.async_create_entry(
                    title=f"{first}.duckdns.org",
                    data=self._data,
                    options={CONF_IPV4_SOURCE: v4, CONF_IPV6_SOURCE: v6},
                )
        return self.async_show_form(
            step_id="sources",
            data_schema=vol.Schema(_sources_fields(self._interfaces, v4, v6)),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, CONF_PASSWORD: user_input[CONF_PASSWORD]}
            errors = await _validate(self.hass, data, *get_sources(entry.options))
            if not errors:
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD_SELECTOR}),
            description_placeholders={"host": entry.data[CONF_HOST]},
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change gateway login, DuckDNS domain(s) or token afterwards.

        Password and token may be left empty to keep the stored ones.
        """
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            if not user_input.get(CONF_PASSWORD):
                data[CONF_PASSWORD] = entry.data[CONF_PASSWORD]
            if not user_input.get(CONF_DUCKDNS_TOKEN):
                data[CONF_DUCKDNS_TOKEN] = entry.data[CONF_DUCKDNS_TOKEN]
            data[CONF_DOMAINS] = normalize_domains(data[CONF_DOMAINS])

            if not data[CONF_DOMAINS]:
                errors[CONF_DOMAINS] = "no_domain"
            else:
                new_unique_id = f"{data[CONF_HOST]}|{data[CONF_DOMAINS]}"
                if new_unique_id != entry.unique_id:
                    await self.async_set_unique_id(new_unique_id)
                    self._abort_if_unique_id_configured()
                errors = await _validate(self.hass, data, *get_sources(entry.options))
                if not errors:
                    first = data[CONF_DOMAINS].split(",")[0]
                    return self.async_update_reload_and_abort(
                        entry,
                        unique_id=new_unique_id,
                        title=f"{first}.duckdns.org",
                        data=data,
                    )

        current = {**entry.data, **(user_input or {})}
        schema = vol.Schema(
            {
                vol.Required(CONF_HOST, default=current[CONF_HOST]): str,
                vol.Required(CONF_PORT, default=current[CONF_PORT]): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)
                ),
                vol.Required(CONF_USERNAME, default=current[CONF_USERNAME]): str,
                vol.Optional(CONF_PASSWORD): PASSWORD_SELECTOR,
                vol.Required(CONF_DOMAINS, default=current[CONF_DOMAINS]): str,
                vol.Optional(CONF_DUCKDNS_TOKEN): PASSWORD_SELECTOR,
            }
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> UdmIpv6OptionsFlow:
        return UdmIpv6OptionsFlow()


class UdmIpv6OptionsFlow(OptionsFlowWithReload):
    """Address sources, polling interval, settle time, forced refresh.

    Changed options reload the entry (OptionsFlowWithReload), so there is no
    update listener.
    """

    def __init__(self) -> None:
        self._interfaces: Interfaces | None = None

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self.config_entry
        opts = entry.options
        errors: dict[str, str] = {}
        if self._interfaces is None:
            # The WAN list comes from the gateway. If it can't be reached the
            # form still opens, with the fixed choices and the current one.
            try:
                self._interfaces = await _list_interfaces(entry.data)
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Could not list the gateway interfaces: %s", err)
                self._interfaces = {}

        if user_input is not None:
            v4 = user_input[CONF_IPV4_SOURCE]
            v6 = user_input[CONF_IPV6_SOURCE]
            if (v4, v6) != get_sources(opts) or (v4 == SRC_OFF and v6 == SRC_OFF):
                _, _, errors = await _read_checked(
                    entry.data, v4, v6, user_input[CONF_TARGET]
                )
            if not errors:
                # Replaces all options; the old "records" key is dropped.
                return self.async_create_entry(data=user_input)
            opts = user_input

        v4, v6 = get_sources(opts)
        schema = vol.Schema(
            {
                **_sources_fields(self._interfaces, v4, v6),
                vol.Required(
                    CONF_SCAN_INTERVAL_MIN,
                    default=opts.get(CONF_SCAN_INTERVAL_MIN, DEFAULT_SCAN_INTERVAL_MIN),
                ): NumberSelector(
                    NumberSelectorConfig(min=1, max=1440, step=1, mode=NumberSelectorMode.BOX,
                                         unit_of_measurement="min")
                ),
                vol.Required(
                    CONF_SETTLE_SECONDS,
                    default=opts.get(CONF_SETTLE_SECONDS, DEFAULT_SETTLE_SECONDS),
                ): NumberSelector(
                    NumberSelectorConfig(min=0, max=600, step=5, mode=NumberSelectorMode.BOX,
                                         unit_of_measurement="s")
                ),
                vol.Required(
                    CONF_FORCE_HOURS,
                    default=opts.get(CONF_FORCE_HOURS, DEFAULT_FORCE_HOURS),
                ): NumberSelector(
                    NumberSelectorConfig(min=0, max=168, step=1, mode=NumberSelectorMode.BOX,
                                         unit_of_measurement="h")
                ),
                vol.Required(
                    CONF_TARGET, default=opts.get(CONF_TARGET, DEFAULT_TARGET)
                ): str,
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema, errors=errors)
