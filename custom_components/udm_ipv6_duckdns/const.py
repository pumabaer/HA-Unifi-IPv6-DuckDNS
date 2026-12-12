"""Constants for the UniFi IPv6 → DuckDNS integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "udm_ipv6_duckdns"

CONF_DOMAINS: Final = "domains"
CONF_DUCKDNS_TOKEN: Final = "duckdns_token"
CONF_TARGET: Final = "target"
CONF_SCAN_INTERVAL_MIN: Final = "scan_interval_minutes"
CONF_FORCE_HOURS: Final = "force_update_hours"
CONF_RECORDS: Final = "records"
CONF_SETTLE_SECONDS: Final = "settle_seconds"

# Before 2026.12.4: "both" (default), "ipv4" or "ipv6". Only read for old entries.
RECORDS_IPV4: Final = "ipv4"
RECORDS_IPV6: Final = "ipv6"

# Since 2026.12.4 the "records" option is replaced by one source per address
# family. Old entries without these keys are read via get_sources().
CONF_IPV4_SOURCE: Final = "ipv4_source"
CONF_IPV6_SOURCE: Final = "ipv6_source"
SRC_OFF: Final = "off"  # record is left unchanged
SRC_AUTO: Final = "auto"  # IPv4: DuckDNS detects it from the request
SRC_ACTIVE: Final = "active"  # IPv6: address of the WAN currently in use
IFACE_PREFIX: Final = "iface:"  # "iface:eth8" = address of this WAN interface
DEFAULT_IPV4_SOURCE: Final = SRC_AUTO
DEFAULT_IPV6_SOURCE: Final = SRC_ACTIVE

DEFAULT_PORT: Final = 22
DEFAULT_USERNAME: Final = "root"
# Any global IPv6 address works; the gateway is only asked which source
# address it would use to reach it. Cloudflare's public DNS is a stable choice.
DEFAULT_TARGET: Final = "2606:4700:4700::1111"
DEFAULT_SCAN_INTERVAL_MIN: Final = 15
DEFAULT_FORCE_HOURS: Final = 24
# After a changed address is seen, wait and read again before sending it, so a
# WAN switch or new prefix has settled (otherwise the old address may be sent).
DEFAULT_SETTLE_SECONDS: Final = 60

SSH_TIMEOUT: Final = 30
DUCKDNS_URL: Final = "https://www.duckdns.org/update"
DUCKDNS_TIMEOUT: Final = 30
