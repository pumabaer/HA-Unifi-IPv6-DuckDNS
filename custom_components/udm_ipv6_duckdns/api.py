"""Talking to the UniFi gateway (SSH) and to DuckDNS (HTTPS)."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
import ipaddress
import logging
import re
import shlex
import socket

import aiohttp
import paramiko

from .const import (
    CONF_IPV4_SOURCE,
    CONF_IPV6_SOURCE,
    CONF_RECORDS,
    DEFAULT_IPV4_SOURCE,
    DEFAULT_IPV6_SOURCE,
    DUCKDNS_TIMEOUT,
    DUCKDNS_URL,
    IFACE_PREFIX,
    RECORDS_IPV4,
    RECORDS_IPV6,
    SRC_ACTIVE,
    SRC_AUTO,
    SRC_OFF,
    SSH_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)

_SRC_RE = re.compile(r"\bsrc\s+([0-9a-fA-F:]+)")
# "13: eth8: <BROADCAST,..." or "21: eth7@switch0: <...": start of an interface
_IFACE_RE = re.compile(r"^\d+:\s+([^:@\s]+)(?:@\S+)?:")
# "    inet6 2a02::1dc/128 scope global dynamic" / "    inet 89.1.2.3 peer ..."
_ADDR_RE = re.compile(r"^\s+(inet6?)\s+([0-9a-fA-F:.]+)(?:/\d+)?(.*)$")
# Interfaces that are never a WAN: LAN bridges, VPN, tunnels, internals.
_NOT_WAN_RE = re.compile(
    r"^(lo|br|wg|gre|ip6tnl|ip6gre|sit|tun|tap|vti|veth|docker|ifb|switch|imq|"
    r"teql|erspan|ipsec|vxlan|virbr|dummy|bond)"
)
_SEPARATOR = "@@UDM_IPV6_DUCKDNS@@"

FAMILY_V4 = "inet"
FAMILY_V6 = "inet6"


class UdmError(Exception):
    """Base error."""


class CannotConnect(UdmError):
    """The gateway could not be reached via SSH."""


class InvalidAuth(UdmError):
    """SSH login was refused."""


class NoIPv6(UdmError):
    """The gateway has no usable global IPv6 address."""


class DuckDnsError(UdmError):
    """DuckDNS refused the update."""


class AddressError(UdmError):
    """The chosen WAN has no usable address (missing, down or not public)."""

    def __init__(self, key: str, message: str) -> None:
        super().__init__(message)
        self.key = key  # translation key used by the config flow


def get_sources(options: Mapping[str, object]) -> tuple[str, str]:
    """IPv4 and IPv6 source, also for entries from before 2026.12.4."""
    if CONF_IPV4_SOURCE in options or CONF_IPV6_SOURCE in options:
        return (
            str(options.get(CONF_IPV4_SOURCE, DEFAULT_IPV4_SOURCE)),
            str(options.get(CONF_IPV6_SOURCE, DEFAULT_IPV6_SOURCE)),
        )
    records = options.get(CONF_RECORDS)
    if records == RECORDS_IPV4:
        return SRC_AUTO, SRC_OFF
    if records == RECORDS_IPV6:
        return SRC_OFF, SRC_ACTIVE
    return SRC_AUTO, SRC_ACTIVE


def iface_of(source: str) -> str | None:
    """'iface:eth8' -> 'eth8', anything else -> None."""
    return source[len(IFACE_PREFIX) :] if source.startswith(IFACE_PREFIX) else None


def needs_ssh(ipv4_source: str, ipv6_source: str) -> bool:
    return ipv6_source != SRC_OFF or iface_of(ipv4_source) is not None


@dataclass
class IfAddr:
    """One address of an interface."""

    address: str
    public: bool
    deprecated: bool


def _is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    # is_global is False for private, CGNAT (100.64/10), DS-Lite (192.0.0.x)
    # and ULA (fc00::/7) addresses.
    return address.is_global


def parse_ip_addr(output: str) -> dict[str, dict[str, list[IfAddr]]]:
    """Global addresses per interface from `ip addr show` output."""
    result: dict[str, dict[str, list[IfAddr]]] = {}
    current: str | None = None
    for line in output.splitlines():
        if m := _IFACE_RE.match(line):
            current = m.group(1)
            continue
        m = _ADDR_RE.match(line)
        if not m or current is None:
            continue
        family, raw, rest = m.groups()
        if "scope global" not in rest:
            continue
        try:
            address = ipaddress.ip_address(raw)
        except ValueError:
            continue
        result.setdefault(current, {}).setdefault(family, []).append(
            IfAddr(str(address), _is_public(address), "deprecated" in rest)
        )
    return result


def wan_candidates(
    interfaces: Mapping[str, Mapping[str, list[IfAddr]]], family: str
) -> dict[str, IfAddr]:
    """Possible WAN interfaces for one family, with the address to show."""
    found: dict[str, IfAddr] = {}
    for name in sorted(interfaces):
        if _NOT_WAN_RE.match(name):
            continue
        addrs = interfaces[name].get(family)
        if addrs:
            found[name] = _best(addrs)
    return found


def _best(addrs: list[IfAddr]) -> IfAddr:
    for want_public, want_fresh in ((True, True), (True, False), (False, True)):
        for a in addrs:
            if a.public == want_public and (not want_fresh or not a.deprecated):
                return a
    return addrs[0]


def pick_address(
    interfaces: Mapping[str, Mapping[str, list[IfAddr]]], iface: str, family: str
) -> str:
    """Public address of `iface`, or AddressError."""
    label = "IPv4" if family == FAMILY_V4 else "IPv6"
    addrs = interfaces.get(iface, {}).get(family)
    if not addrs:
        key = "no_ipv4" if family == FAMILY_V4 else "no_ipv6"
        raise AddressError(key, f"{iface} has no {label} address (WAN down?)")
    best = _best(addrs)
    if not best.public:
        key = "ipv4_not_public" if family == FAMILY_V4 else "no_ipv6"
        raise AddressError(
            key, f"{label} {best.address} on {iface} is not public (private/CGNAT)"
        )
    return best.address


@dataclass
class GatewayReading:
    """What one SSH login returned."""

    route_ipv6: str | None = None
    route_error: str | None = None
    interfaces: dict[str, dict[str, list[IfAddr]]] = field(default_factory=dict)


def normalize_domains(raw: str) -> str:
    """Turn 'foo.duckdns.org, bar' into 'foo,bar' (what DuckDNS expects)."""
    parts = []
    for item in re.split(r"[,\s]+", raw.strip()):
        item = item.strip().lower()
        if not item:
            continue
        if item.endswith(".duckdns.org"):
            item = item[: -len(".duckdns.org")]
        parts.append(item)
    return ",".join(parts)


def parse_source_address(output: str) -> str:
    """Extract the global IPv6 source address from `ip -6 route get` output."""
    match = _SRC_RE.search(output)
    if not match:
        raise NoIPv6("no 'src' address in route lookup output")
    try:
        address = ipaddress.IPv6Address(match.group(1))
    except ValueError as err:
        raise NoIPv6(f"not a valid IPv6 address: {match.group(1)}") from err
    if not address.is_global:
        raise NoIPv6(f"source address {address} is not a global address")
    return str(address)


def _ssh_run(
    host: str, port: int, username: str, password: str, command: str
) -> tuple[int, str, str]:
    """Run one command over SSH (blocking, runs in a worker thread)."""
    client = paramiko.SSHClient()
    # Like `check_known_hosts: false` of the SSH Command integration: the
    # connection only goes to the gateway in the own LAN.
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            host,
            port=port,
            username=username,
            password=password,
            timeout=SSH_TIMEOUT,
            banner_timeout=SSH_TIMEOUT,
            auth_timeout=SSH_TIMEOUT,
            look_for_keys=False,
            allow_agent=False,
        )
        _stdin, stdout, stderr = client.exec_command(command, timeout=SSH_TIMEOUT)
        out = stdout.read().decode(errors="replace")
        err = stderr.read().decode(errors="replace")
        status = stdout.channel.recv_exit_status()
        return status, out, err
    finally:
        client.close()


async def async_read_gateway(
    host: str,
    port: int,
    username: str,
    password: str,
    *,
    route_target: str | None,
    addresses: bool,
) -> GatewayReading:
    """One SSH login: active-WAN IPv6 (route lookup) and/or all addresses."""
    parts = []
    if route_target:
        parts.append(f"ip -6 route get {shlex.quote(route_target)} 2>&1")
    if addresses:
        parts.append("ip addr show")
    command = f"; echo {_SEPARATOR}; ".join(parts)
    try:
        _status, output, stderr = await asyncio.to_thread(
            _ssh_run, host, port, username, password, command
        )
    except paramiko.AuthenticationException as err:
        raise InvalidAuth(str(err)) from err
    except (paramiko.SSHException, OSError, socket.timeout, EOFError) as err:
        raise CannotConnect(f"{type(err).__name__}: {err}") from err

    chunks = output.split(_SEPARATOR)
    reading = GatewayReading()
    if route_target:
        route_out = chunks.pop(0)
        try:
            reading.route_ipv6 = parse_source_address(route_out)
        except NoIPv6 as err:
            reading.route_error = f"{err} ({route_out.strip()[:120]})"
    if addresses:
        addr_out = chunks[0] if chunks else ""
        if not addr_out.strip():
            raise CannotConnect(f"'ip addr show' gave no output: {stderr.strip()}")
        reading.interfaces = parse_ip_addr(addr_out)
    return reading


async def async_read_sources(
    host: str,
    port: int,
    username: str,
    password: str,
    ipv4_source: str,
    ipv6_source: str,
    route_target: str,
) -> tuple[str | None, str | None, list[AddressError]]:
    """Read the addresses the sources ask for (one SSH login).

    Returns (ipv4, ipv6, errors). ipv4 is only set for an interface source;
    with "auto" DuckDNS detects it, with "off" it is left alone. A source
    without a usable address gives None plus an entry in errors, so the other
    family can still be sent.
    """
    v4_iface = iface_of(ipv4_source)
    v6_iface = iface_of(ipv6_source)
    if v4_iface is None and ipv6_source == SRC_OFF:
        return None, None, []
    reading = await async_read_gateway(
        host,
        port,
        username,
        password,
        route_target=route_target if ipv6_source == SRC_ACTIVE else None,
        addresses=v4_iface is not None or v6_iface is not None,
    )
    errors: list[AddressError] = []
    ipv4 = ipv6 = None
    if v4_iface:
        try:
            ipv4 = pick_address(reading.interfaces, v4_iface, FAMILY_V4)
        except AddressError as err:
            errors.append(err)
    if ipv6_source == SRC_ACTIVE:
        if reading.route_ipv6:
            ipv6 = reading.route_ipv6
        else:
            errors.append(AddressError("no_ipv6", reading.route_error or "no IPv6"))
    elif v6_iface:
        try:
            ipv6 = pick_address(reading.interfaces, v6_iface, FAMILY_V6)
        except AddressError as err:
            errors.append(err)
    return ipv4, ipv6, errors


@dataclass
class DuckDnsResult:
    """What DuckDNS reported back (verbose answer)."""

    ipv4: str | None
    ipv6: str | None
    changed: bool


async def async_resolve_ipv4(host: str) -> str | None:
    """Current A record of a DuckDNS name, used to keep IPv4 unchanged."""
    loop = asyncio.get_running_loop()
    try:
        async with asyncio.timeout(10):
            infos = await loop.getaddrinfo(host, None, family=socket.AF_INET)
    except (OSError, TimeoutError):
        return None
    for info in infos:
        address = ipaddress.IPv4Address(info[4][0])
        if address.is_global:
            return str(address)
    return None


async def async_update_duckdns(
    session: aiohttp.ClientSession,
    domains: str,
    token: str,
    *,
    ipv6: str | None = None,
    ipv4: str | None = None,
) -> DuckDnsResult:
    """Update DuckDNS.

    - ``ipv6`` given: the AAAA record is set to it, otherwise left alone.
    - ``ipv4`` given: the A record is set to it. Without it DuckDNS takes the
      public IPv4 the request comes from (auto-detection).
    """
    params = {"domains": domains, "token": token, "verbose": "true"}
    if ipv4:
        params["ip"] = ipv4
    if ipv6:
        params["ipv6"] = ipv6
    try:
        async with asyncio.timeout(DUCKDNS_TIMEOUT):
            async with session.get(DUCKDNS_URL, params=params) as resp:
                text = (await resp.text()).strip()
                status = resp.status
    except (aiohttp.ClientError, TimeoutError) as err:
        raise DuckDnsError(f"request failed: {type(err).__name__}") from err

    lines = [line.strip() for line in text.splitlines()]
    first_line = lines[0] if lines else ""
    if status != 200 or first_line != "OK":
        # Never log the token: only status and the first line of the answer.
        raise DuckDnsError(f"DuckDNS answered HTTP {status}: {first_line or 'empty'}")
    # Verbose answer: OK / <ipv4> / <ipv6> / UPDATED|NOCHANGE
    return DuckDnsResult(
        ipv4=lines[1] or None if len(lines) > 1 else None,
        ipv6=lines[2] or None if len(lines) > 2 else None,
        changed=len(lines) > 3 and lines[3] == "UPDATED",
    )
