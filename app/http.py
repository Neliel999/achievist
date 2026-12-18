"""HTTP client factory: the single place that builds outbound httpx clients.

Every module that talks to an external API goes through `make_client` instead
of constructing `httpx.AsyncClient` inline, so the client configuration —
default timeout, browser User-Agent, connect retries — lives in one place.

Tests inject an `httpx.MockTransport` instead of monkeypatching
`httpx.AsyncClient`: set the module-level `_transport` hook (the
`mock_http` fixture / `install_mock_transport` helper in tests/conftest.py)
or pass `transport=` directly. The call-time `httpx.AsyncClient` lookup is
kept for the legacy suites that still monkeypatch the class itself; migrate
them to the transport hook gradually, then drop the lookup.
"""

from __future__ import annotations

import httpx

from app import config

# Spoofed browser User-Agent for platforms that block httpx's default — the
# one place the string is defined (issue #98).
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
)

# Test hook: when set, every make_client call rides on this transport
# (typically an httpx.MockTransport). Production leaves it None.
_transport: httpx.AsyncBaseTransport | None = None

_RealAsyncClient = httpx.AsyncClient


def make_client(
    *,
    timeout: float | None = None,
    browser_ua: bool = False,
    transport: httpx.AsyncBaseTransport | None = None,
    **kw,
) -> httpx.AsyncClient:
    """Build an AsyncClient for one outbound call (use it as a context manager).

    `timeout` defaults to config.HTTP_TIMEOUT_SECONDS, read at call time so
    tests can monkeypatch it; pass an explicit value only where a different
    one is justified, with a comment saying why. `browser_ua=True` sets the
    shared BROWSER_UA unless the caller's headers already name a User-Agent.
    """
    if timeout is None:
        timeout = config.HTTP_TIMEOUT_SECONDS
    if transport is None:
        transport = _transport
    headers = dict(kw.pop("headers", None) or {})
    if browser_ua:
        headers.setdefault("User-Agent", BROWSER_UA)
    cls = httpx.AsyncClient  # call-time lookup: legacy tests monkeypatch this
    if transport is None and cls is _RealAsyncClient:
        # Retry transient connect errors; request-level retries stay with the
        # callers. Skipped when the class is monkeypatched — those test doubles
        # inject their own transport and would clash with a `transport=` kwarg.
        transport = httpx.AsyncHTTPTransport(retries=2)
    if transport is not None:
        kw["transport"] = transport
    return cls(timeout=timeout, headers=headers, **kw)
