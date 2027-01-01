"""Unit tests for the app.http.make_client defaults (issue #98): the
config-driven default timeout, and the single browser User-Agent."""

import inspect
import pathlib

import httpx

from app import config
from app.http import make_client, oauth_error_detail


def test_timeout_is_an_explicit_make_client_parameter():
    """Review point: timeout is a named parameter, not hidden in **kw."""
    assert "timeout" in inspect.signature(make_client).parameters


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


def test_browser_ua_is_the_only_mozilla_literal_in_app():
    """Regression guard: exactly one Mozilla/5.0 literal exists under app/, and
    it is BROWSER_UA in app/http.py — every platform imports it from there."""
    root = pathlib.Path(__file__).resolve().parent.parent / "app"
    hits = [
        f"{path.relative_to(root).as_posix()}:{n}"
        for path in root.rglob("*.py")
        for n, line in enumerate(path.read_text().splitlines(), 1)
        if "Mozilla/5.0" in line
    ]
    assert len(hits) == 1, hits
    assert hits[0].startswith("http.py:"), hits


def test_oauth_error_detail_surfaces_only_status_and_oauth_fields():
    resp = httpx.Response(
        400,
        json={
            "error": "invalid_grant",
            "error_description": "AADSTS70000: code expired.",
            "access_token": "stub-access-token-do-not-leak",
        },
    )
    detail = oauth_error_detail(resp)
    assert detail == "HTTP 400 — invalid_grant — AADSTS70000: code expired."
    assert "stub-access-token-do-not-leak" not in detail


def test_oauth_error_detail_drops_bodies_that_are_not_json():
    resp = httpx.Response(502, text="<html>upstream stub-gateway-body</html>")
    assert oauth_error_detail(resp) == "HTTP 502"
