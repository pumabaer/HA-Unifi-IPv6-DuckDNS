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

RECORDS_BOTH: Final = "both"
RECORDS_IPV4: Final = "ipv4"
RECORDS_IPV6: Final = "ipv6"
RECORDS_OPTIONS: Final = [RECORDS_BOTH, RECORDS_IPV4, RECORDS_IPV6]
DEFAULT_RECORDS: Final = RECORDS_BOTH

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
