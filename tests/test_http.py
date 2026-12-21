"""Unit tests for app.http.HttpClientFactory (issue #98): config-driven
default timeout, the single BROWSER_UA definition, the transport injection
point, and the connect-retry default."""

import httpx
import pytest

from app import config
from app import http as http_module
from app.http import BROWSER_UA, HttpClientFactory
from tests.conftest import mock_client_factory


async def test_default_timeout_comes_from_config(monkeypatch):
    monkeypatch.setattr(config, "HTTP_TIMEOUT_SECONDS", 12.5)
    async with HttpClientFactory().create() as client:
        assert client.timeout == httpx.Timeout(12.5)


async def test_explicit_timeout_wins_over_the_config_default(monkeypatch):
    monkeypatch.setattr(config, "HTTP_TIMEOUT_SECONDS", 30.0)
    async with HttpClientFactory().create(timeout=3) as client:
        assert client.timeout == httpx.Timeout(3.0)


async def test_default_transport_retries_connect_errors():
    async with HttpClientFactory().create() as client:
        assert isinstance(client._transport, httpx.AsyncHTTPTransport)
        # httpx pins retries on the httpcore pool; assert the value, not just the type.
        assert client._transport._pool._retries == 2


async def test_transport_level_kwargs_are_forwarded_to_the_default_transport():
    async with HttpClientFactory().create(limits=httpx.Limits(max_connections=7)) as client:
        assert client._transport._pool._max_connections == 7


async def test_browser_ua_flag_sets_the_shared_user_agent():
    async with HttpClientFactory().create(browser_ua=True) as client:
        assert client.headers["User-Agent"] == BROWSER_UA


async def test_browser_ua_flag_does_not_override_a_caller_user_agent():
    async with HttpClientFactory().create(browser_ua=True, headers={"User-Agent": "custom/1.0"}) as client:
        assert client.headers["User-Agent"] == "custom/1.0"


async def test_browser_ua_flag_is_case_insensitive_about_the_caller_header():
    async with HttpClientFactory().create(browser_ua=True, headers={"user-agent": "custom/1.0"}) as client:
        assert client.headers["User-Agent"] == "custom/1.0"
        assert len(client.headers.get_list("User-Agent")) == 1


async def test_factory_transport_serves_requests():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True, "path": request.url.path})

    factory, seen = mock_client_factory(handler)
    async with factory.create() as client:
        resp = await client.get("https://api.example.com/thing")
    assert resp.json() == {"ok": True, "path": "/thing"}
    assert [str(r.url) for r in seen] == ["https://api.example.com/thing"]


async def test_per_call_transport_argument_overrides_the_factory_transport():
    factory, _ = mock_client_factory(lambda r: httpx.Response(200, text="factory"))
    async with factory.create(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="arg"))) as client:
        resp = await client.get("https://api.example.com/")
    assert resp.text == "arg"


async def test_legacy_asyncclient_monkeypatch_still_works(monkeypatch):
    """Suites not yet migrated monkeypatch httpx.AsyncClient itself; create()
    resolves the class per call and must not pass a `transport=` kwarg to the
    double (it injects its own)."""
    real = http_module._RealAsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient",
        lambda **kw: real(transport=httpx.MockTransport(lambda r: httpx.Response(200, text="patched")), **kw),
    )
    async with HttpClientFactory().create() as client:
        resp = await client.get("https://api.example.com/")
    assert resp.text == "patched"


def test_browser_ua_is_the_only_user_agent_string_in_app():
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent / "app"
    offenders = []
    for path in root.rglob("*.py"):
        for n, line in enumerate(path.read_text().splitlines(), 1):
            if "Mozilla/5.0" in line and "BROWSER_UA" not in line and path.name != "http.py":
                offenders.append(f"{path.relative_to(root)}:{n}")
    assert offenders == []
