"""Config flow: gateway login, DuckDNS domain and token, options."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    CannotConnect,
    DuckDnsError,
    InvalidAuth,
    NoIPv6,
    async_get_wan_ipv6,
    async_resolve_ipv4,
    async_update_duckdns,
    normalize_domains,
)
from .const import (
    CONF_DOMAINS,
    CONF_DUCKDNS_TOKEN,
    CONF_FORCE_HOURS,
    CONF_RECORDS,
    CONF_SCAN_INTERVAL_MIN,
    CONF_SETTLE_SECONDS,
    CONF_TARGET,
    DEFAULT_FORCE_HOURS,
    DEFAULT_PORT,
    DEFAULT_RECORDS,
    DEFAULT_SCAN_INTERVAL_MIN,
    DEFAULT_SETTLE_SECONDS,
    DEFAULT_TARGET,
    DEFAULT_USERNAME,
    DOMAIN,
    RECORDS_IPV4,
    RECORDS_IPV6,
    RECORDS_OPTIONS,
)

_LOGGER = logging.getLogger(__name__)

PASSWORD_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
RECORDS_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=RECORDS_OPTIONS,
        translation_key=CONF_RECORDS,
        mode=SelectSelectorMode.LIST,
    )
)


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
            vol.Required(
                CONF_RECORDS, default=defaults.get(CONF_RECORDS, DEFAULT_RECORDS)
            ): RECORDS_SELECTOR,
        }
    )


async def _validate(
    hass, data: dict[str, Any], records: str
) -> tuple[str | None, dict[str, str]]:
    """Read the address (if needed) and update DuckDNS once."""
    errors: dict[str, str] = {}
    ipv6: str | None = None
    if records != RECORDS_IPV4:
        try:
            ipv6 = await async_get_wan_ipv6(
                data[CONF_HOST], data[CONF_PORT], data[CONF_USERNAME],
                data[CONF_PASSWORD], DEFAULT_TARGET,
            )
        except InvalidAuth:
            errors["base"] = "invalid_auth"
        except CannotConnect:
            errors["base"] = "cannot_connect"
        except NoIPv6:
            errors["base"] = "no_ipv6"
        except Exception:
            _LOGGER.exception("Unexpected error while reading the gateway")
            errors["base"] = "unknown"
        if errors:
            return None, errors

    ipv4_keep = None
    if records == RECORDS_IPV6:
        first = data[CONF_DOMAINS].split(",")[0]
        ipv4_keep = await async_resolve_ipv4(f"{first}.duckdns.org")
    try:
        await async_update_duckdns(
            async_get_clientsession(hass),
            data[CONF_DOMAINS],
            data[CONF_DUCKDNS_TOKEN],
            ipv6=ipv6,
            ipv4=ipv4_keep,
        )
    except DuckDnsError:
        errors["base"] = "duckdns_failed"
    return ipv6, errors


class UdmIpv6ConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up the integration."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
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
                records = user_input[CONF_RECORDS]
                _, errors = await _validate(self.hass, user_input, records)
                if not errors:
                    first = user_input[CONF_DOMAINS].split(",")[0]
                    data = {k: v for k, v in user_input.items() if k != CONF_RECORDS}
                    return self.async_create_entry(
                        title=f"{first}.duckdns.org",
                        data=data,
                        options={CONF_RECORDS: records},
                    )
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
            records = entry.options.get(CONF_RECORDS, DEFAULT_RECORDS)
            _, errors = await _validate(self.hass, data, records)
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
                records = entry.options.get(CONF_RECORDS, DEFAULT_RECORDS)
                _, errors = await _validate(self.hass, data, records)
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
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return UdmIpv6OptionsFlow()


class UdmIpv6OptionsFlow(OptionsFlow):
    """Polling interval, lookup target, forced refresh."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_RECORDS, default=opts.get(CONF_RECORDS, DEFAULT_RECORDS)
                ): RECORDS_SELECTOR,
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
        return self.async_show_form(step_id="init", data_schema=schema)
