"""Talking to the UniFi gateway (SSH) and to DuckDNS (HTTPS)."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import ipaddress
import logging
import re
import shlex
import socket

import aiohttp
import paramiko

from .const import DUCKDNS_TIMEOUT, DUCKDNS_URL, SSH_TIMEOUT

_LOGGER = logging.getLogger(__name__)

_SRC_RE = re.compile(r"\bsrc\s+([0-9a-fA-F:]+)")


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


async def async_get_wan_ipv6(
    host: str, port: int, username: str, password: str, target: str
) -> str:
    """Log into the gateway and ask which IPv6 source address it uses."""
    command = f"ip -6 route get {shlex.quote(target)}"
    try:
        status, output, stderr = await asyncio.to_thread(
            _ssh_run, host, port, username, password, command
        )
    except paramiko.AuthenticationException as err:
        raise InvalidAuth(str(err)) from err
    except (paramiko.SSHException, OSError, socket.timeout, EOFError) as err:
        raise CannotConnect(f"{type(err).__name__}: {err}") from err

    if status != 0:
        raise NoIPv6(f"'{command}' exited with {status}: {stderr.strip()}")
    return parse_source_address(output)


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
