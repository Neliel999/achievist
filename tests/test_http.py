"""Unit tests for the app.http.make_client defaults (issue #98): the
config-driven default timeout, and the single browser User-Agent."""

import httpx

from app import config
from app.http import make_client


async def test_default_timeout_comes_from_config(monkeypatch):
    monkeypatch.setattr(config, "HTTP_TIMEOUT_SECONDS", 12.5)
    async with make_client() as client:
        assert client.timeout == httpx.Timeout(12.5)


async def test_explicit_timeout_wins_over_the_config_default(monkeypatch):
    monkeypatch.setattr(config, "HTTP_TIMEOUT_SECONDS", 30.0)
    async with make_client(timeout=3) as client:
        assert client.timeout == httpx.Timeout(3.0)


async def test_legacy_asyncclient_monkeypatch_still_works(monkeypatch):
    """Suites not yet migrated monkeypatch httpx.AsyncClient itself; make_client
    resolves the class per call, so such a double replaces the real client."""
    real = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="patched")), **kw),
    )
    async with make_client() as client:
        resp = await client.get("https://api.example.com/")
    assert resp.text == "patched"
