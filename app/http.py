"""HTTP client factory: the single place that builds outbound httpx clients.

Every module that talks to an external API goes through `make_client` instead
of constructing `httpx.AsyncClient` inline, so the client configuration (timeout,
proxy, base transport) can be changed in one place.

`make_client` looks `httpx.AsyncClient` up at call time on purpose: the test
suite stubs outbound HTTP by monkeypatching `httpx.AsyncClient` itself, and that
keeps working as long as the attribute is resolved per call rather than bound
once at import.
"""

import httpx


def make_client(**kw) -> httpx.AsyncClient:
    """Build an AsyncClient for one outbound call (use it as a context manager)."""
    return httpx.AsyncClient(**kw)
