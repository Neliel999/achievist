"""Outbound HTTP: one factory class, injected where needed.

`HttpClientFactory` is the single place that builds outbound httpx clients, so
the client configuration — default timeout, browser User-Agent, connect
retries — lives in one place. The app creates one real instance at startup
(app/main.py lifespan, stored on app.state) and injects it into routers
(Depends), platform classes (constructor), and free functions/jobs (explicit
parameter). Tests inject their own instance with an httpx.MockTransport.

The call-time `httpx.AsyncClient` lookup inside `create` is kept for the
legacy suites that still monkeypatch the class itself; migrate them to a
factory with a MockTransport gradually, then drop the lookup.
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

# Transport-level kwargs httpx would forward to a default transport. When
# create() builds the retry transport itself they must be passed through
# explicitly (environment proxies are not honored then — pass proxy=).
_TRANSPORT_KW = ("verify", "cert", "trust_env", "http1", "http2", "limits", "proxy")

_RealAsyncClient = httpx.AsyncClient


class HttpClientFactory:
    """Builds outbound AsyncClients. Inject one instance; tests pass a MockTransport."""

    def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None):
        self._transport = transport

    def create(
        self,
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
        `transport` overrides the factory's own transport (that is how tests
        inject a MockTransport per call); the factory-level transport is used
        when the argument is left None.
        """
        if timeout is None:
            timeout = config.HTTP_TIMEOUT_SECONDS
        if transport is None:
            transport = self._transport
        headers = dict(kw.pop("headers", None) or {})
        if browser_ua and not any(k.lower() == "user-agent" for k in headers):
            headers["User-Agent"] = BROWSER_UA
        cls = httpx.AsyncClient  # call-time lookup: legacy tests monkeypatch this
        if transport is None and cls is _RealAsyncClient:
            # Retry transient connect errors; request-level retries stay with the
            # callers. Skipped when the class is monkeypatched — those test doubles
            # inject their own transport and would clash with a `transport=` kwarg.
            tkw = {k: kw.pop(k) for k in _TRANSPORT_KW if k in kw}
            transport = httpx.AsyncHTTPTransport(retries=2, **tkw)
        if transport is not None:
            kw["transport"] = transport
        return cls(timeout=timeout, headers=headers, **kw)
