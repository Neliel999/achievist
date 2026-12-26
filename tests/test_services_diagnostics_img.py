"""DB-free unit tests for the diagnostics-log and image-proxy services (#100).

The services call app.db helpers and app.imgproxy functions; these tests
monkeypatch those where they are defined and assert the returned shapes, error
mapping and call order (no HTTP, no Postgres, no network).
"""

import pytest

from app import imgproxy, logbuf
from app.db.repositories import accounts as accounts_db
from app.services import ServiceError
from app.services import diagnostics as diagnostics_service
from app.services import img as img_service


class _FakeConn:
    """Stand-in connection: the patched query functions never touch it."""


class _FakePool:
    def connection(self):
        class _CM:
            async def __aenter__(self):
                return _FakeConn()

            async def __aexit__(self, *exc):
                return False

        return _CM()


def _patch_pool(monkeypatch, module):
    async def _get_pool():
        return _FakePool()

    monkeypatch.setattr(module, "get_pool", _get_pool)


def returning(value):
    """An async callable that ignores its arguments and returns `value`."""
    async def _coro(*_a, **_k):
        return value

    return _coro


# ── diagnostics service ───────────────────────────────────────────────────────

async def test_get_logs_scrubs_account_credentials_and_shapes(monkeypatch):
    _patch_pool(monkeypatch, diagnostics_service)
    monkeypatch.setattr(accounts_db, "list_all_accounts", returning([
        {"credentials": {"token": "secret-one", "count": 3}},
        {"credentials": None},
        {"credentials": {"password": "secret-two"}},
    ]))
    lines = [
        {"time": "2026-12-25T10:00:00+00:00", "level": "WARNING", "logger": "app", "message": "hi"}
    ]
    seen = {}

    def fake_read(*, level=None, limit=200, extra_secrets=()):
        seen.update(level=level, limit=limit, extra_secrets=list(extra_secrets))
        return lines

    monkeypatch.setattr(logbuf, "read", fake_read)
    monkeypatch.setattr(logbuf, "size", lambda: 4)

    result = await diagnostics_service.get_logs(limit=50, level="WARNING")

    assert seen == {
        "level": "WARNING",
        "limit": 50,
        "extra_secrets": ["secret-one", "secret-two"],
    }
    assert result == {
        "lines": lines,
        "count": 1,
        "buffer_size": 4,
        "buffer_capacity": logbuf.MAX_LINES,
    }


async def test_get_logs_invalid_level_is_400_service_error(monkeypatch):
    _patch_pool(monkeypatch, diagnostics_service)
    monkeypatch.setattr(accounts_db, "list_all_accounts", returning([]))

    def bad_read(**kwargs):
        raise ValueError("unknown level: 'BOGUS'")

    monkeypatch.setattr(logbuf, "read", bad_read)

    with pytest.raises(ServiceError) as err:
        await diagnostics_service.get_logs(level="BOGUS")

    assert err.value.status_code == 400
    assert err.value.detail == "unknown level: 'BOGUS'"


# ── image-proxy service ───────────────────────────────────────────────────────

ALLOWED = "https://cdn2.steamgriddb.com/grid/example.png"


async def test_fetch_proxied_image_returns_body_and_immutable_headers(monkeypatch):
    calls = []
    monkeypatch.setattr(imgproxy, "allow_request", lambda ip: calls.append(("allow", ip)) or 0)
    monkeypatch.setattr(imgproxy, "host_allowed", lambda url: calls.append(("host", url)) or True)

    async def fake_fetch(url):
        calls.append(("fetch", url))
        return b"\x89PNG-fake", "image/png"

    monkeypatch.setattr(imgproxy, "fetch_image", fake_fetch)

    body, headers = await img_service.fetch_proxied_image(ALLOWED, "1.2.3.4")

    assert body == b"\x89PNG-fake"
    assert headers == {
        "Content-Type": "image/png",
        "Cache-Control": "public, max-age=31536000, immutable",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    }
    assert calls == [("allow", "1.2.3.4"), ("host", ALLOWED), ("fetch", ALLOWED)]


async def test_fetch_proxied_image_disallowed_host_stops_before_fetch(monkeypatch):
    fetched = []

    async def fake_fetch(url):
        fetched.append(url)
        return b"x", "image/png"

    monkeypatch.setattr(imgproxy, "allow_request", lambda ip: 0)
    monkeypatch.setattr(imgproxy, "host_allowed", lambda url: False)
    monkeypatch.setattr(imgproxy, "fetch_image", fake_fetch)

    with pytest.raises(ServiceError) as err:
        await img_service.fetch_proxied_image(ALLOWED, "1.2.3.4")

    assert err.value.status_code == 400
    assert err.value.detail == "host not allowed"
    assert err.value.headers == {"Cache-Control": "no-store"}
    assert fetched == []


async def test_fetch_proxied_image_real_allowlist_rejects_unknown_host_before_fetch(monkeypatch):
    fetched = []

    async def fake_fetch(url):
        fetched.append(url)
        return b"x", "image/png"

    monkeypatch.setattr(imgproxy, "allow_request", lambda ip: 0)
    monkeypatch.setattr(imgproxy, "fetch_image", fake_fetch)

    with pytest.raises(ServiceError) as err:
        await img_service.fetch_proxied_image("https://example.com/x.png", "1.2.3.4")

    assert err.value.status_code == 400
    assert err.value.detail == "host not allowed"
    assert fetched == []


async def test_fetch_proxied_image_rate_limited_429_with_retry_after(monkeypatch):
    calls = []
    monkeypatch.setattr(imgproxy, "allow_request", lambda ip: 17)
    monkeypatch.setattr(imgproxy, "host_allowed", lambda url: calls.append("host") or True)

    async def fake_fetch(url):
        calls.append("fetch")
        return b"x", "image/png"

    monkeypatch.setattr(imgproxy, "fetch_image", fake_fetch)

    with pytest.raises(ServiceError) as err:
        await img_service.fetch_proxied_image(ALLOWED, "1.2.3.4")

    assert err.value.status_code == 429
    assert err.value.detail == "rate limited"
    assert err.value.headers == {"Cache-Control": "no-store", "Retry-After": "17"}
    assert calls == []


async def test_fetch_proxied_image_throttled_503_with_retry_after(monkeypatch):
    async def fake_fetch(url):
        raise imgproxy.Throttled()

    monkeypatch.setattr(imgproxy, "allow_request", lambda ip: 0)
    monkeypatch.setattr(imgproxy, "host_allowed", lambda url: True)
    monkeypatch.setattr(imgproxy, "fetch_image", fake_fetch)

    with pytest.raises(ServiceError) as err:
        await img_service.fetch_proxied_image(ALLOWED, "1.2.3.4")

    assert err.value.status_code == 503
    assert err.value.detail == "too many in-flight image fetches"
    assert err.value.headers == {"Cache-Control": "no-store", "Retry-After": "5"}


async def test_fetch_proxied_image_upstream_failure_502(monkeypatch):
    monkeypatch.setattr(imgproxy, "allow_request", lambda ip: 0)
    monkeypatch.setattr(imgproxy, "host_allowed", lambda url: True)
    monkeypatch.setattr(imgproxy, "fetch_image", returning(None))

    with pytest.raises(ServiceError) as err:
        await img_service.fetch_proxied_image(ALLOWED, "1.2.3.4")

    assert err.value.status_code == 502
    assert err.value.detail == "upstream fetch failed"
    assert err.value.headers == {"Cache-Control": "no-store"}
