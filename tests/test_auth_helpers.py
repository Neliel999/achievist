"""Unit tests for the pure token/parsing helpers in the platform auth modules.

These deliberately avoid the database and network — they cover the small
parsing functions that have caused real bugs before (e.g. Epic's date
parsing) so a future refactor can't silently break them.
"""

import httpx
import pytest

from app.platforms import psn_auth
from app.platforms.psn_auth import _extract_query_param
from app.platforms.epic import _cover, _parse_date


def test_extract_query_param_finds_code():
    url = "com.scee.psxandroid.scecompcall://redirect?code=abc123&state=xyz"
    assert _extract_query_param(url, "code") == "abc123"


def test_extract_query_param_missing_key_returns_none():
    url = "https://example.com/redirect?foo=bar"
    assert _extract_query_param(url, "code") is None


async def test_psn_token_exchange_failure_never_echoes_the_body(monkeypatch):
    """The token endpoint's body is the credential itself on success, and the
    routers hand str(RuntimeError) back verbatim as an HTTP 400 detail — only
    the status and the OAuth error fields may surface."""
    sentinel = "stub-token-body-sentinel"
    token_body = {
        "error": "invalid_grant",
        "error_description": "Authorization code expired",
        "access_token": sentinel,
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(302, headers={"location": "com.scee.psxandroid.scecompcall://redirect?code=stub-code"})
        assert request.url.path.endswith("/oauth/token")
        return httpx.Response(400, json=token_body)

    def _make_client(**_kw):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(psn_auth, "make_client", _make_client)

    with pytest.raises(RuntimeError) as excinfo:
        await psn_auth.exchange_npsso("stub-npsso-token")

    message = str(excinfo.value)
    assert "HTTP 400" in message
    assert "invalid_grant" in message
    assert "Authorization code expired" in message
    assert sentinel not in message


def test_epic_cover_prefers_wide_then_tall_then_thumbnail():
    images = [
        {"type": "Thumbnail", "url": "thumb.jpg"},
        {"type": "OfferImageTall", "url": "tall.jpg"},
        {"type": "OfferImageWide", "url": "wide.jpg"},
    ]
    assert _cover(images) == "wide.jpg"
    assert _cover([{"type": "OfferImageTall", "url": "tall.jpg"}]) == "tall.jpg"
    assert _cover([{"type": "Thumbnail", "url": "thumb.jpg"}]) == "thumb.jpg"


def test_epic_cover_handles_missing_or_malformed_images():
    assert _cover([]) is None
    assert _cover(None) is None  # type: ignore[arg-type]


def test_epic_parse_date_handles_valid_and_sentinel_values():
    dt = _parse_date("2026-07-31T20:19:12.504376Z")
    assert dt is not None
    assert dt.year == 2026 and dt.month == 7 and dt.day == 31

    assert _parse_date("N/A") is None
    assert _parse_date(None) is None
    assert _parse_date("") is None
    assert _parse_date("not-a-date") is None
