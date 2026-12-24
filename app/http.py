"""HTTP client factory: the single place that builds outbound httpx clients.

Every module that talks to an external API goes through `make_client` instead
of constructing `httpx.AsyncClient` inline, so the client configuration — the
default timeout and the shared browser User-Agent — lives in one place
(issue #98).

`make_client` looks `httpx.AsyncClient` up at call time on purpose: the test
suite stubs outbound HTTP by monkeypatching `httpx.AsyncClient` itself, and that
keeps working as long as the attribute is resolved per call rather than bound
once at import.
"""

import httpx

from app import config

# Spoofed browser User-Agent for platforms that block httpx's default — the
# one place the string is defined (issue #98).
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/150.0.0.0 Safari/537.36"
)


def make_client(*, timeout: float | None = None, **kw) -> httpx.AsyncClient:
    """Build an AsyncClient for one outbound call (use it as a context manager).

    ``timeout`` is an explicit parameter: it defaults to
    config.HTTP_TIMEOUT_SECONDS, read at call time so tests can monkeypatch
    it; pass an explicit value only where a different one is justified, with
    a comment saying why.
    """
    if timeout is None:
        timeout = config.HTTP_TIMEOUT_SECONDS
    return httpx.AsyncClient(timeout=timeout, **kw)  # call-time lookup: legacy suites monkeypatch this
