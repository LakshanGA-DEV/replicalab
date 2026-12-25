"""Outbound HTTP for untrusted addresses.

The fetcher resolves a host itself, refuses every non-public address, and then connects to
the exact address it checked. Because the check and the connection share one lookup, a DNS
answer that changes in between (DNS rebinding) has no effect. Redirects go through the same
checks, and bodies are read in chunks up to a hard limit.
"""

from __future__ import annotations

import ipaddress
import logging
import random
import socket
import ssl
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpcore

from replicalab import __version__
from replicalab.core.config import get_settings
from replicalab.core.errors import AppError, Invalid, NotFound, TooLarge, Unavailable
from replicalab.core.observability import metrics

log = logging.getLogger("replicalab.net")
Resolver = Callable[[str, int], list[str]]


def system_resolver(host: str, port: int) -> list[str]:
    try:
        return [str(i[4][0]) for i in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    except OSError:
        return []


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", maxsplit=1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        embedded = ip.ipv4_mapped or ip.sixtofour
        if embedded:
            return is_public(str(embedded))
        if ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64
            return is_public(str(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)))
    return ip.is_global and not ip.is_multicast


class _PinnedBackend(httpcore.SyncBackend):
    def __init__(self, resolver: Resolver) -> None:
        super().__init__()
        self._resolver = resolver

    def connect_tcp(self, host: str, port: int, **kwargs: Any) -> httpcore.NetworkStream:  # type: ignore[override]
        addresses = self._resolver(host, port)
        if not addresses:
            raise Unavailable(f"The host {host} could not be found.", code="dns_failure")
        if not all(is_public(a) for a in addresses):
            raise Invalid("This address is not allowed.", code="blocked_address")
        return super().connect_tcp(addresses[0], port, **kwargs)


@dataclass(frozen=True)
class Response:
    status: int
    url: str
    headers: dict[str, str]
    body: bytes

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").split(";")[0].strip().lower()


def validate_url(url: str) -> str:
    """Return a cleaned URL or raise Invalid. Runs before any network activity."""
    url = url.strip()
    if any(ord(c) < 33 for c in url) or "\\" in url or len(url) > 2000:
        raise Invalid("Enter a complete web address.", code="invalid_url")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise Invalid("Enter a complete web address.", code="invalid_url") from exc
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise Invalid("Only http and https addresses are supported.", code="invalid_url")
    if parts.username or parts.password:
        raise Invalid("Addresses with a user name are not allowed.", code="invalid_url")
    if port not in {None, 80, 443}:
        raise Invalid("Only the standard web ports are allowed.", code="blocked_address")
    host = parts.hostname.rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise Invalid("This address is not allowed.", code="blocked_address")
    looks_numeric = host.replace(".", "").replace(":", "")
    try:
        ipaddress.ip_address(host)
        literal = True
    except ValueError:
        # Forms such as 2130706433 or 0x7f.1 are IP addresses to some resolvers.
        literal = False
        if looks_numeric.isdigit() or host.startswith("0x"):
            raise Invalid("This address is not allowed.", code="blocked_address") from None
    if literal and not is_public(host):
        raise Invalid("This address is not allowed.", code="blocked_address")
    return url


class Fetcher:
    def __init__(self, resolver: Resolver = system_resolver, proxy: str | None = None) -> None:
        import os

        proxy = proxy if proxy is not None else os.environ.get("REPLICALAB_HTTP_PROXY", "")
        context = ssl.create_default_context()
        self._resolver = resolver
        self._pool: httpcore.ConnectionPool
        if proxy:
            # An egress proxy resolves names itself and is then the network boundary.
            self._pool = httpcore.ConnectionPool(
                ssl_context=context, proxy=httpcore.Proxy(proxy), max_connections=10
            )
        else:
            self._pool = httpcore.ConnectionPool(
                ssl_context=context, network_backend=_PinnedBackend(resolver), max_connections=10
            )

    def get(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        max_bytes: int = 5 * 1024 * 1024,
        max_redirects: int = 5,
        allowed_hosts: Iterable[str] | None = None,
    ) -> Response:
        settings = get_settings()
        contact = f" (mailto:{settings.contact_email})" if settings.contact_email else ""
        base = {"user-agent": f"ReplicaLab/{__version__}{contact}", "accept": "*/*"}
        base |= {k.lower(): v for k, v in (headers or {}).items()}
        origin = urlsplit(url).hostname
        allowed = set(allowed_hosts) if allowed_hosts else None
        t = settings.http_timeout_seconds
        timeout = {"connect": t, "read": t, "write": t, "pool": t}
        deadline = time.monotonic() + 6 * t
        for _ in range(max_redirects + 1):
            url = validate_url(url)
            host = urlsplit(url).hostname or ""
            if allowed is not None and host not in allowed:
                raise Invalid("The provider redirected to an unexpected host.", code="bad_redirect")
            send = dict(base)
            if host != origin:
                send.pop("authorization", None)
            try:
                with self._pool.stream(
                    "GET", url, headers=list(send.items()), extensions={"timeout": timeout}
                ) as r:
                    head = {k.decode().lower(): v.decode("latin-1") for k, v in r.headers}
                    if r.status in {301, 302, 303, 307, 308} and "location" in head:
                        url = urljoin(url, head["location"])
                        continue
                    if int(head.get("content-length") or 0) > max_bytes:
                        raise TooLarge(f"The file is larger than {max_bytes >> 20} MB.")
                    body = bytearray()
                    for chunk in r.iter_stream():
                        body += chunk
                        if len(body) > max_bytes:
                            raise TooLarge(f"The file is larger than {max_bytes >> 20} MB.")
                        if time.monotonic() > deadline:
                            raise Unavailable("The download took too long.", code="timeout")
                    return Response(r.status, url, head, bytes(body))
            except httpcore.TimeoutException as exc:
                raise Unavailable(f"{host} did not answer in time.", code="timeout") from exc
            except (httpcore.NetworkError, httpcore.ProtocolError, httpcore.ProxyError) as exc:
                raise Unavailable(f"{host} could not be reached.", code="network") from exc
        raise Invalid("The address redirects too many times.", code="bad_redirect")


@dataclass
class Endpoint:
    """A provider host with spacing between calls, retries and a circuit breaker."""

    name: str
    hosts: tuple[str, ...]
    min_interval: float = 0.0
    attempts: int = 3
    failure_limit: int = 5
    cooldown: float = 60.0
    fetcher: Fetcher | None = None
    sleep: Callable[[float], None] = time.sleep
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _next_at: float = 0.0
    _failures: int = 0
    _open_until: float = 0.0
    last_error: str = ""

    def status(self) -> dict[str, Any]:
        is_open = time.monotonic() < self._open_until
        return {"healthy": not is_open, "failures": self._failures, "last_error": self.last_error}

    def get(self, url: str, *, headers: dict[str, str] | None = None, **kw: Any) -> Response:
        if time.monotonic() < self._open_until:
            raise Unavailable(f"{self.name} is not responding. Try again in a minute.")
        fetcher = self.fetcher or default_fetcher()
        error: AppError = Unavailable(f"{self.name} is not responding.")
        for attempt in range(self.attempts):
            with self._lock:
                now = time.monotonic()
                wait = max(0.0, self._next_at - now)
                self._next_at = max(now, self._next_at) + self.min_interval
            if wait:
                self.sleep(wait)
            try:
                r = fetcher.get(url, headers=headers, allowed_hosts=self.hosts, **kw)
            except Unavailable as exc:
                error = exc
            else:
                if r.status < 400:
                    self._failures, self.last_error = 0, ""
                    metrics.count("replicalab_provider_requests_total", provider=self.name, ok="1")
                    return r
                if r.status == 404:
                    raise NotFound(f"{self.name} has no record of this item.", code="not_in_source")
                if r.status not in {408, 425, 429} and r.status < 500:
                    raise Unavailable(
                        f"{self.name} refused the request (HTTP {r.status}).", code="refused"
                    )
                limited = r.status == 429
                error = Unavailable(
                    f"{self.name} is limiting requests. Try again shortly."
                    if limited
                    else f"{self.name} returned an error (HTTP {r.status}).",
                    code="provider_rate_limited" if limited else "provider_error",
                )
                after = r.headers.get("retry-after", "")
                if after.isdigit() and attempt + 1 < self.attempts:
                    self.sleep(min(float(after), 10.0))
                    continue
            if attempt + 1 < self.attempts:
                self.sleep(0.5 * 2**attempt + random.random() * 0.25)
        self._failures += 1
        self.last_error = error.message
        metrics.count("replicalab_provider_requests_total", provider=self.name, ok="0")
        log.warning("provider failure", extra={"fields": {"provider": self.name}})
        if self._failures >= self.failure_limit:
            self._open_until, self._failures = time.monotonic() + self.cooldown, 0
        raise error


_default: Fetcher | None = None


def default_fetcher() -> Fetcher:
    global _default
    if _default is None:
        _default = Fetcher()
    return _default
