"""Destination checks for JWKS and remote MCP. Token contents cannot choose a URL."""

from __future__ import annotations

import ipaddress
import socket
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from apex.config import Settings
from apex.errors import DomainError

Resolver = Callable[[str, int], list[str]]


def validate_remote_url(
    url: str,
    settings: Settings,
    *,
    allow_local_fixture: bool,
    resolver: Resolver | None = None,
) -> str:
    """Return the URL when it satisfies the trust policy. Reject everything else.

    A malformed URL (bad port, bad IPv6 literal) is a client error, not a
    500: every parse failure becomes ``endpoint_rejected``.
    """
    try:
        parts = urlsplit(url)
        username = parts.username
        password = parts.password
        host = parts.hostname
        port = parts.port
    except ValueError as exc:
        raise DomainError("endpoint_rejected", "The endpoint URL is not acceptable.") from exc
    if username or password or parts.fragment:
        raise DomainError("endpoint_rejected", "The endpoint URL is not acceptable.")
    if not host or parts.path is None or any(char.isspace() for char in url):
        raise DomainError("endpoint_rejected", "The endpoint URL is not acceptable.")
    local_ok = _local_exception(settings, allow_local_fixture=allow_local_fixture)
    if parts.scheme == "https":
        pass
    elif parts.scheme == "http" and local_ok and _literal_loopback(host):
        pass
    else:
        raise DomainError("endpoint_rejected", "The endpoint URL is not acceptable.")
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    addresses = resolve_host(host, port, resolver)
    assert_safe_addresses(addresses, allow_loopback=local_ok)
    return url


def resolve_host(
    host: str,
    port: int,
    resolver: Resolver | None = None,
) -> list[str]:
    """Resolve a host. Tests pass a resolver; production uses the system resolver."""
    if resolver is not None:
        return resolver(host, port)
    if _literal_ip(host) is not None:
        return [host]
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise DomainError("endpoint_rejected", "The endpoint name could not be resolved.") from exc
    found: list[str] = []
    for info in infos:
        address = str(info[4][0])
        if address not in found:
            found.append(address)
    if not found:
        raise DomainError("endpoint_rejected", "The endpoint name could not be resolved.")
    return found


def assert_safe_addresses(addresses: list[str], *, allow_loopback: bool) -> None:
    if not addresses:
        raise DomainError("endpoint_rejected", "The endpoint has no address.")
    for address in addresses:
        ip = _literal_ip(address)
        if ip is None or _blocked(ip, allow_loopback=allow_loopback):
            raise DomainError("endpoint_rejected", "The endpoint address is not allowed.")


class _PinnedTransport(httpx.BaseTransport):
    """Connect only to the addresses validated for this request."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        addresses: list[str],
        allow_loopback: bool,
        resolver: Resolver | None,
    ) -> None:
        self._host = host
        self._port = port
        self._addresses = list(addresses)
        self._allow_loopback = allow_loopback
        self._resolver = resolver
        self._inner = httpx.HTTPTransport(trust_env=False, retries=0)

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        requested = request.url.host
        if requested not in {self._host, *self._addresses}:
            raise DomainError("endpoint_rejected", "The endpoint redirected the request.")
        current = resolve_host(self._host, self._port, self._resolver)
        assert_safe_addresses(current, allow_loopback=self._allow_loopback)
        if set(current) != set(self._addresses):
            raise DomainError(
                "endpoint_rejected", "The endpoint address changed during the request."
            )
        pinned = httpx.Request(
            request.method,
            request.url.copy_with(host=current[0]),
            headers=request.headers,
            content=request.read(),
            extensions={**request.extensions, "sni_hostname": self._host},
        )
        return self._inner.handle_request(pinned)

    def close(self) -> None:
        self._inner.close()


def fetch_bounded(
    url: str,
    settings: Settings,
    *,
    allow_local_fixture: bool,
    timeout_seconds: float,
    max_bytes: int,
    resolver: Resolver | None = None,
) -> bytes:
    """GET a URL once. The connection uses the checked address, then compares it again."""
    parts = urlsplit(
        validate_remote_url(
            url, settings, allow_local_fixture=allow_local_fixture, resolver=resolver
        )
    )
    host = parts.hostname or ""
    port = parts.port or (443 if parts.scheme == "https" else 80)
    before = resolve_host(host, port, resolver)
    local_ok = _local_exception(settings, allow_local_fixture=allow_local_fixture)
    assert_safe_addresses(before, allow_loopback=local_ok)
    transport = _PinnedTransport(
        host=host,
        port=port,
        addresses=before,
        allow_loopback=local_ok,
        resolver=resolver,
    )
    # Total deadline across connect/read, not just per-operation timeouts:
    # a slow-drip response cannot hold the caller past timeout_seconds.
    deadline = time.monotonic() + timeout_seconds
    try:
        with (
            httpx.Client(
                transport=transport,
                timeout=timeout_seconds,
                follow_redirects=False,
                trust_env=False,
            ) as client,
            client.stream("GET", url) as response,
        ):
            if response.is_redirect or response.status_code in range(300, 400):
                raise DomainError("endpoint_rejected", "The endpoint redirected the request.")
            if response.status_code != 200:
                raise DomainError("endpoint_rejected", "The endpoint rejected the request.")
            declared = response.headers.get("content-length")
            if declared is not None:
                try:
                    if int(declared) > max_bytes:
                        raise DomainError(
                            "endpoint_rejected", "The endpoint response is too large."
                        )
                except ValueError:
                    pass
            chunks: list[bytes] = []
            total = 0
            for chunk in response.iter_bytes():
                if time.monotonic() > deadline:
                    raise DomainError("endpoint_timeout", "The endpoint did not respond in time.")
                total += len(chunk)
                if total > max_bytes:
                    raise DomainError("endpoint_rejected", "The endpoint response is too large.")
                chunks.append(chunk)
            body = b"".join(chunks)
    except DomainError:
        raise
    except httpx.TimeoutException as exc:
        raise DomainError("endpoint_timeout", "The endpoint did not respond in time.") from exc
    except httpx.HTTPError as exc:
        raise DomainError("endpoint_rejected", "The endpoint could not be reached.") from exc
    after = resolve_host(host, port, resolver)
    if set(after) != set(before):
        raise DomainError("endpoint_rejected", "The endpoint address changed during the request.")
    assert_safe_addresses(after, allow_loopback=local_ok)
    return body


def _local_exception(settings: Settings, *, allow_local_fixture: bool) -> bool:
    return allow_local_fixture and settings.environment in {"development", "test"}


def _literal_loopback(host: str) -> bool:
    ip = _literal_ip(host)
    return ip is not None and ip.is_loopback


def _literal_ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def _blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_loopback: bool) -> bool:
    if allow_loopback and ip.is_loopback:
        return False
    # ``not is_global`` also blocks CGNAT shared address space
    # (100.64.0.0/10), documentation/benchmark ranges, and other
    # special-purpose addresses that ``is_private`` alone misses.
    # IPv4-mapped/6to4/Teredo IPv6 forms report is_global for the wrapper,
    # so judge the embedded IPv4 address instead.
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded is not None:
            return _blocked(embedded, allow_loopback=allow_loopback)
        if ip.teredo is not None:
            return True
    return not ip.is_global
