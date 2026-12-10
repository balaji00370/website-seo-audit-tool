"""Stops the crawler from reaching localhost or private networks (SSRF protection).

Every URL the tool fetches, including each redirect hop and every request a
page makes inside the browser, goes through HostGuard.check().
"""

import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

from app.config import settings


class UnsafeURLError(ValueError):
    """The URL is malformed, uses a forbidden scheme, or points at a blocked address."""


def is_blocked_ip(address: str) -> bool:
    ip = ipaddress.ip_address(address.split("%", 1)[0])  # drop IPv6 zone id
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    # is_global is False for loopback, private, link-local, shared (CGNAT),
    # reserved and unspecified ranges. Multicast is checked separately.
    return not ip.is_global or ip.is_multicast


def validate_url_syntax(url: str) -> str:
    """Return the URL stripped of whitespace, or raise UnsafeURLError."""
    url = url.strip()
    try:
        parts = urlsplit(url)
        port = parts.port  # raises ValueError for a bad port
    except ValueError as exc:
        raise UnsafeURLError(f"Invalid URL: {exc}") from exc
    if parts.scheme not in ("http", "https"):
        raise UnsafeURLError("Only http and https URLs are allowed")
    if not parts.hostname:
        raise UnsafeURLError("The URL has no host name")
    if parts.username or parts.password:
        raise UnsafeURLError("URLs with a user name or password are not allowed")
    if port is not None and not (1 <= port <= 65535):
        raise UnsafeURLError("Invalid port")
    return url


class HostGuard:
    """Resolves host names and refuses blocked addresses. Caches results per host."""

    def __init__(self, allow_private: bool | None = None):
        self.allow_private = settings.allow_private_networks if allow_private is None else allow_private
        self._cache: dict[str, str | None] = {}  # host -> error message, or None if allowed

    async def check(self, url: str) -> None:
        validate_url_syntax(url)
        parts = urlsplit(url)
        host = parts.hostname.lower()
        if self.allow_private:
            return
        if host not in self._cache:
            self._cache[host] = await self._check_host(host, parts.port or (443 if parts.scheme == "https" else 80))
        error = self._cache[host]
        if error:
            raise UnsafeURLError(error)

    async def _check_host(self, host: str, port: int) -> str | None:
        if host == "localhost" or host.endswith(".localhost"):
            return "Local addresses are not allowed"
        try:
            infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror:
            return f"Could not resolve host name {host}"
        if not infos:
            return f"Could not resolve host name {host}"
        for info in infos:
            if is_blocked_ip(info[4][0]):
                return "Private, local and reserved network addresses are not allowed"
        return None
