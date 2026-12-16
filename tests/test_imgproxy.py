"""
Tests for the same-origin image proxy (GET /api/img, app/imgproxy.py).

No database needed: ASGI transport harness copied from test_api_smoke.py.
Upstream HTTP is faked by monkeypatching imgproxy._make_client to return a
client on httpx.MockTransport; the disk cache is pointed at tmp_path by
monkeypatching config.IMG_PROXY_CACHE_DIR (imgproxy reads config at call
time, so this works without reloading modules).
"""

import json
import time

import httpx
import pytest

from app import config, imgproxy
from app.main import app


ALLOWED = "https://cdn2.steamgriddb.com/grid/example.png"


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "IMG_PROXY_CACHE_DIR", str(tmp_path))
    monkeypatch.setattr(config, "IMG_PROXY_EXTRA_HOSTS", [])
    # Reset module-level limiter/fetch/cache state so tests are order-independent.
    monkeypatch.setattr(imgproxy, "_ip_buckets", {})
    monkeypatch.setattr(imgproxy, "_inflight", 0)
    monkeypatch.setattr(imgproxy, "_inflight_bytes", 0)
    monkeypatch.setattr(imgproxy, "_cache_bytes", None)
    monkeypatch.setattr(imgproxy, "_last_sync", 0.0)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


def mock_upstream(monkeypatch, handler):
    """Point imgproxy at a MockTransport; returns a list recording requests."""
    calls = []

    def _handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return handler(request)

    def _make_client(timeout):
        return httpx.AsyncClient(transport=httpx.MockTransport(_handler))

    monkeypatch.setattr(imgproxy, "_make_client", _make_client)
    return calls


def ok_image(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=b"\x89PNG-fake", headers={"Content-Type": "image/png"})


# --- host_allowed unit tests -------------------------------------------------

def test_host_allowed_exact_and_subdomain():
    assert imgproxy.host_allowed("https://cdn2.steamgriddb.com/x.png")
    assert imgproxy.host_allowed("https://avatars.steamstatic.com/abc.jpg")
    assert imgproxy.host_allowed("http://media.steampowered.com/steamcommunity/public/images/apps/1/a.jpg")


def test_host_allowed_normalizes_case_and_trailing_dot():
    assert imgproxy.host_allowed("https://CDN2.SteamGridDB.com./x.png")


def test_host_allowed_rejects_unknown_host_and_lookalikes():
    assert not imgproxy.host_allowed("https://example.com/x.png")
    assert not imgproxy.host_allowed("https://evil-steamstatic.com/x.png")
    assert not imgproxy.host_allowed("https://steamstatic.com.evil.com/x.png")


def test_host_allowed_psn_payload_image_hosts():
    # m.np.playstation.com only serves JSON. The image URLs inside its payloads
    # are on other PSN CDNs, and app/platforms/psn.py stores them verbatim
    # (trophyIconUrl, trophyTitleIconUrl, legacy trophy icons), so a grep for
    # URL bases in app/ never finds them — they must be allowlisted explicitly.
    assert imgproxy.host_allowed(
        "https://image.api.playstation.com/trophy/MjE0Ng==/abc.png"
    )
    assert imgproxy.host_allowed(
        "https://psnobj.prod.dl.playstation.net/psnobj/MjE0Ng==/trophy.png"
    )
    assert imgproxy.host_allowed(
        "https://nsx.np.dl.playstation.net/nsx/nsx/MjE0Ng==/trophy.png"
    )
    assert imgproxy.host_allowed(
        "https://trophy01.np.community.playstation.net/trophy/np/MjE0Ng==/x.png"
    )


def test_host_allowed_rejects_psn_lookalikes():
    # Dot-suffix matching: a hyphenated or extra-label prefix is not a subdomain.
    assert not imgproxy.host_allowed("https://evil-image.api.playstation.com/x.png")
    assert not imgproxy.host_allowed("https://notplaystation.net/x.png")
    assert not imgproxy.host_allowed("https://nl.playstation.net/x.png")
    assert not imgproxy.host_allowed("https://image.api.playstation.com.evil.com/x.png")
    assert not imgproxy.host_allowed("https://nsx.np.dl.playstation.net.evil.com/x.png")
    assert not imgproxy.host_allowed("https://np.community.playstation.net.evil.com/x.png")


def test_host_allowed_xbox_epic_gog_payload_image_hosts():
    # Same gap as the PSN hosts above: the image URLs inside Xbox/Epic/GOG
    # payloads live on CDNs that a grep for URL bases in app/ never finds,
    # and the sync modules store them verbatim — so they must be allowlisted
    # explicitly (issue #88).
    # Xbox titlehub images[].url / displayImage and achievement mediaAssets:
    # served from the EDS image CDN (image-ssl.xboxlive.com already covers the
    # legacy 360 icon path built by app/platforms/xbox.py).
    assert imgproxy.host_allowed("https://images-eds-ssl.xboxlive.com/image?url=abc123")
    assert imgproxy.host_allowed("http://images-eds.xboxlive.com/image?url=abc123")
    # Epic keyImages and achievement unlocked/lockedIconLink.
    assert imgproxy.host_allowed("https://cdn1.epicgames.com/spt-assets/abc/cat.jpg")
    assert imgproxy.host_allowed("https://cdn2.epicgames.com/epic/offer/abc.jpg")
    # GOG boxart/background from gogdb.org product.json.
    assert imgproxy.host_allowed("https://images.gog-statics.com/abc123.jpg")


def test_host_allowed_rejects_xbox_epic_gog_lookalikes():
    assert not imgproxy.host_allowed("https://evil-images-eds-ssl.xboxlive.com/image?url=x")
    assert not imgproxy.host_allowed("https://images-eds-ssl.xboxlive.com.evil.com/x.png")
    assert not imgproxy.host_allowed("https://cdn1.epicgames.com.evil.com/x.png")
    assert not imgproxy.host_allowed("https://evil-cdn1.epicgames.com/x.png")
    assert not imgproxy.host_allowed("https://images.gog-statics.com.evil.com/x.jpg")
    assert not imgproxy.host_allowed("https://gog-statics.com.evil.com/x.jpg")


def test_host_allowed_rejects_non_http_scheme_userinfo_and_ports():
    assert not imgproxy.host_allowed("file:///etc/passwd")
    assert not imgproxy.host_allowed("ftp://cdn2.steamgriddb.com/x.png")
    assert not imgproxy.host_allowed("https://user:pass@cdn2.steamgriddb.com/x.png")
    assert not imgproxy.host_allowed("https://cdn2.steamgriddb.com:8080/x.png")
    assert not imgproxy.host_allowed("https:///x.png")
    # scheme/port pairing: https must not ride port 80, http must not ride 443
    assert not imgproxy.host_allowed("https://cdn2.steamgriddb.com:80/x.png")
    assert not imgproxy.host_allowed("http://cdn2.steamgriddb.com:443/x.png")
    assert imgproxy.host_allowed("https://cdn2.steamgriddb.com:443/x.png")
    assert imgproxy.host_allowed("http://cdn2.steamgriddb.com:80/x.png")


def test_host_allowed_extra_hosts_from_config(monkeypatch):
    monkeypatch.setattr(config, "IMG_PROXY_EXTRA_HOSTS", ["nextcloud.example.com"])
    assert imgproxy.host_allowed("https://nextcloud.example.com/s/share/x.png")
    assert imgproxy.host_allowed("https://files.nextcloud.example.com/x.png")
    assert not imgproxy.host_allowed("https://nextcloud.example.com.evil.com/x.png")


# --- endpoint behavior --------------------------------------------------------

async def test_allowed_host_proxied_with_cache_headers(client, monkeypatch, tmp_path):
    calls = mock_upstream(monkeypatch, ok_image)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert resp.content == b"\x89PNG-fake"
    assert resp.headers["content-type"] == "image/png"
    assert resp.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert len(calls) == 1
    # body + metadata landed in the disk cache
    assert len(list(tmp_path.glob("*.img"))) == 1
    assert len(list(tmp_path.glob("*.json"))) == 1


async def test_disallowed_host_400_and_never_fetched(client, monkeypatch):
    calls = mock_upstream(monkeypatch, ok_image)
    resp = await client.get("/api/img", params={"url": "https://example.com/x.png"})
    assert resp.status_code == 400
    assert calls == []


async def test_non_http_scheme_400(client, monkeypatch):
    mock_upstream(monkeypatch, ok_image)
    resp = await client.get("/api/img", params={"url": "file:///etc/passwd"})
    assert resp.status_code == 400


async def test_missing_url_param_422(client):
    resp = await client.get("/api/img")
    assert resp.status_code == 422


async def test_upstream_500_without_cache_502(client, monkeypatch):
    mock_upstream(monkeypatch, lambda r: httpx.Response(500))
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502


async def test_upstream_error_serves_stale_cache(client, monkeypatch, tmp_path):
    # seed a stale (older than TTL) cache entry
    monkeypatch.setattr(config, "IMG_PROXY_TTL_SECONDS", 60)
    imgproxy._cache_write(str(tmp_path), ALLOWED, b"stale-bytes", "image/png")
    _, meta_path = imgproxy._cache_paths(str(tmp_path), ALLOWED)
    meta = json.loads(open(meta_path).read())
    meta["fetched_at"] = time.time() - 3600
    with open(meta_path, "w") as f:
        json.dump(meta, f)

    calls = mock_upstream(monkeypatch, lambda r: httpx.Response(500))
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert resp.content == b"stale-bytes"
    assert len(calls) == 1  # stale entry was revalidated, not silently served


async def test_fresh_cache_hit_does_not_touch_upstream(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "IMG_PROXY_TTL_SECONDS", 3600)
    imgproxy._cache_write(str(tmp_path), ALLOWED, b"cached-bytes", "image/webp")
    calls = mock_upstream(monkeypatch, lambda r: httpx.Response(500))
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert resp.content == b"cached-bytes"
    assert resp.headers["content-type"] == "image/webp"
    assert calls == []


async def test_redirect_to_allowlisted_host_followed(client, monkeypatch):
    target = "https://cdn2.steamgriddb.com/grid/other.png"

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url == httpx.URL(ALLOWED):
            return httpx.Response(302, headers={"Location": target})
        return ok_image(request)

    mock_upstream(monkeypatch, handler)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert resp.content == b"\x89PNG-fake"


async def test_redirect_to_disallowed_host_fails(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://example.com/evil.png"})

    calls = mock_upstream(monkeypatch, handler)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502
    assert len(calls) == 1  # the redirect target was never fetched


async def test_redirect_to_non_http_scheme_fails(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "file:///etc/passwd"})

    calls = mock_upstream(monkeypatch, handler)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502
    assert len(calls) == 1


async def test_redirect_to_unparseable_location_fails_cleanly(client, monkeypatch):
    # urljoin raises ValueError on e.g. Location: //[ — must not become a 500.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "//["})

    mock_upstream(monkeypatch, handler)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502


async def test_network_error_without_cache_502(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    mock_upstream(monkeypatch, handler)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502


async def test_non_image_content_type_downgraded_and_hardened(client, monkeypatch):
    # The allowlist includes whole websites (retroachievements.org & co.), so
    # an upstream text/html response must never be served as HTML from our
    # origin: downgraded to octet-stream plus nosniff/CSP headers.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html><script>alert(1)</script></html>",
                              headers={"Content-Type": "text/html; charset=utf-8"})

    mock_upstream(monkeypatch, handler)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/octet-stream"
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert "default-src 'none'" in resp.headers["content-security-policy"]


async def test_svg_content_type_downgraded(client, monkeypatch):
    # SVG is an active content type (script, foreignObject); even image/*
    # must not pass it through from our origin.
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<svg onload=alert(1)>", headers={"Content-Type": "image/svg+xml"})

    mock_upstream(monkeypatch, handler)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/octet-stream"


async def test_legacy_cache_sidecar_without_version_is_a_miss(client, monkeypatch, tmp_path):
    # Sidecars written before the content-type gate (no "v" field) must never
    # be served with their original content type.
    img_path, meta_path = imgproxy._cache_paths(str(tmp_path), ALLOWED)
    with open(img_path, "wb") as f:
        f.write(b"<html>legacy</html>")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump({"url": ALLOWED, "content_type": "text/html", "fetched_at": time.time()}, f)
    mock_upstream(monkeypatch, lambda r: httpx.Response(500))
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502  # legacy entry ignored, upstream failed


async def test_malformed_sidecars_are_a_miss(client, monkeypatch, tmp_path):
    # A sidecar whose root is not an object, or whose fetched_at is infinite
    # (json accepts Infinity), must be a cache miss, never a 500 or a
    # forever-fresh entry.
    img_path, meta_path = imgproxy._cache_paths(str(tmp_path), ALLOWED)
    with open(img_path, "wb") as f:
        f.write(b"x")
    for bad in ('[1, 2]', '{"v": 2, "content_type": "image/png", "fetched_at": Infinity}'):
        with open(meta_path, "w", encoding="utf-8") as f:
            f.write(bad)
        mock_upstream(monkeypatch, lambda r: httpx.Response(500))
        resp = await client.get("/api/img", params={"url": ALLOWED})
        assert resp.status_code == 502


async def test_cache_read_revalidates_content_type(client, monkeypatch, tmp_path):
    # Even a current-version sidecar carrying a non-image type (hand-edited
    # or from a buggy build) is downgraded on the read path.
    imgproxy._cache_write(str(tmp_path), ALLOWED, b"bytes", "image/png")
    _, meta_path = imgproxy._cache_paths(str(tmp_path), ALLOWED)
    meta = json.loads(open(meta_path).read())
    meta["content_type"] = "text/html"
    with open(meta_path, "w") as f:
        json.dump(meta, f)
    mock_upstream(monkeypatch, lambda r: httpx.Response(500))
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/octet-stream"


async def test_cache_eviction_respects_size_cap(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "IMG_PROXY_MAX_MB", 0)  # cap of 0 bytes: evict everything
    mock_upstream(monkeypatch, ok_image)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200  # response still served; cache evicted after write
    assert list(tmp_path.glob("*.img")) == []
    assert list(tmp_path.glob("*.json")) == []


def test_eviction_deletes_oldest_first_and_collects_tmp_orphans(tmp_path, monkeypatch):
    # 1 MiB cap: the 2 MiB old entry and the 3 MiB stale .tmp must both go
    # (the cap cannot be met without them), while a fresh .tmp is protected
    # by the grace window. Old mtimes use a recent-past timestamp — epoch
    # values can be clamped by some filesystems (broke on the CI runner).
    import os

    monkeypatch.setattr(config, "IMG_PROXY_MAX_MB", 1)
    monkeypatch.setattr(imgproxy, "_cache_bytes", None)
    monkeypatch.setattr(imgproxy, "_last_sync", 0.0)
    old = time.time() - 2 * 3600
    old_img, old_json = imgproxy._cache_paths(str(tmp_path), "https://cdn2.steamgriddb.com/old.png")
    new_img, new_json = imgproxy._cache_paths(str(tmp_path), "https://cdn2.steamgriddb.com/new.png")
    for p, data in [(old_img, b"0" * (2 * 1024 * 1024)), (old_json, b"{}"),
                    (new_img, b"new"), (new_json, b"{}")]:
        with open(p, "wb") as f:
            f.write(data)
    stale_tmp = str(tmp_path / ("0" * 64 + ".tmp"))
    with open(stale_tmp, "wb") as f:
        f.write(b"t" * (3 * 1024 * 1024))
    fresh_tmp = str(tmp_path / ("1" * 64 + ".tmp"))
    with open(fresh_tmp, "wb") as f:
        f.write(b"x")
    for p in (stale_tmp, old_img, old_json):
        os.utime(p, (old, old))

    imgproxy._evict_if_needed(str(tmp_path), added_bytes=0)

    assert not os.path.exists(old_img) and not os.path.exists(old_json)
    assert not os.path.exists(stale_tmp)
    assert os.path.exists(fresh_tmp)  # within the grace window, never collected
    remaining = sum(os.path.getsize(os.path.join(str(tmp_path), n)) for n in os.listdir(str(tmp_path)))
    assert remaining <= 1024 * 1024


async def test_redirect_loop_exhaustion_502(client, monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "https://cdn2.steamgriddb.com/loop"})

    calls = mock_upstream(monkeypatch, handler)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502
    assert len(calls) == imgproxy._MAX_REDIRECTS + 1


async def test_oversize_upstream_response_502(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "IMG_PROXY_MAX_IMAGE_MB", 0)  # cap of 0 bytes: any body is too big
    mock_upstream(monkeypatch, ok_image)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502
    assert list(tmp_path.glob("*.img")) == []  # the rejected body was not cached


async def test_size_cap_boundary_exact_accepted_over_rejected(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "IMG_PROXY_MAX_IMAGE_MB", 1)  # 1 MiB cap
    exact = b"x" * (1024 * 1024)

    def handler(request: httpx.Request) -> httpx.Response:
        body = exact + b"x" if request.url.path.endswith("over.png") else exact
        return httpx.Response(200, content=body, headers={"Content-Type": "image/png"})

    mock_upstream(monkeypatch, handler)
    ok = await client.get("/api/img", params={"url": "https://cdn2.steamgriddb.com/exact.png"})
    over = await client.get("/api/img", params={"url": "https://cdn2.steamgriddb.com/over.png"})
    assert ok.status_code == 200 and len(ok.content) == 1024 * 1024
    assert over.status_code == 502
    assert len(list(tmp_path.glob("*.img"))) == 1  # only the in-cap body was cached


def test_default_max_image_mb_covers_sgdb_4k_heroes():
    # SGDB 4K PNG heroes reach 15-30 MiB (the Granblue Fantasy: Relink hero is
    # >8 MiB); the default cap must sit above that or every such image 502s.
    assert config.IMG_PROXY_MAX_IMAGE_MB == 32


async def test_image_over_old_8mb_cap_but_under_default_is_served_and_cached(client, monkeypatch, tmp_path):
    # The Granblue hero scenario: a >8 MiB PNG that the old default cap
    # rejected with 502 (and never cached) must now proxy and cache fine.
    monkeypatch.setattr(config, "IMG_PROXY_MAX_IMAGE_MB", 32)
    body = b"\x89PNG" + b"x" * (9 * 1024 * 1024)  # 9 MiB: over the old cap
    mock_upstream(monkeypatch, lambda r: httpx.Response(200, content=body, headers={"Content-Type": "image/png"}))
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert len(resp.content) == len(body)
    assert len(list(tmp_path.glob("*.img"))) == 1


async def test_image_over_cap_502_no_store_and_not_cached(client, monkeypatch, tmp_path):
    monkeypatch.setattr(config, "IMG_PROXY_MAX_IMAGE_MB", 32)
    body = b"x" * (33 * 1024 * 1024)  # over the 32 MiB cap
    mock_upstream(monkeypatch, lambda r: httpx.Response(200, content=body, headers={"Content-Type": "image/png"}))
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 502
    assert resp.headers["cache-control"] == "no-store"
    assert list(tmp_path.glob("*.img")) == []  # the rejected body was not cached


async def test_error_responses_carry_no_store(client, monkeypatch):
    # Only successful proxied bodies may be cached (immutable); every error
    # (400/429/502/503) must be no-store so a transient failure is retried.
    mock_upstream(monkeypatch, lambda r: httpx.Response(500))
    bad_host = await client.get("/api/img", params={"url": "https://example.com/x.png"})
    assert bad_host.status_code == 400
    assert bad_host.headers["cache-control"] == "no-store"
    upstream_fail = await client.get("/api/img", params={"url": ALLOWED})
    assert upstream_fail.status_code == 502
    assert upstream_fail.headers["cache-control"] == "no-store"


async def test_inflight_cap_waits_then_503_and_releases_slot(client, monkeypatch):
    monkeypatch.setattr(config, "IMG_PROXY_MAX_INFLIGHT", 1)
    monkeypatch.setattr(config, "IMG_PROXY_MAX_INFLIGHT_MB", 64)
    monkeypatch.setattr(imgproxy, "_ADMIT_WAIT_SECONDS", 0.0)  # no waiting: refuse at once
    monkeypatch.setattr(imgproxy, "_inflight", 1)  # the only slot is held
    mock_upstream(monkeypatch, ok_image)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 503
    assert resp.headers["retry-after"] == "5"
    assert resp.headers["cache-control"] == "no-store"
    assert imgproxy._inflight == 1  # refusal did not touch the counters


async def test_inflight_counters_reset_after_request(client, monkeypatch):
    mock_upstream(monkeypatch, ok_image)
    resp = await client.get("/api/img", params={"url": ALLOWED})
    assert resp.status_code == 200
    assert imgproxy._inflight == 0
    assert imgproxy._inflight_bytes == 0


async def test_rate_limit_429(client, monkeypatch):
    monkeypatch.setattr(config, "IMG_PROXY_RATE_LIMIT", 2)
    monkeypatch.setattr(config, "IMG_PROXY_RATE_WINDOW_SECONDS", 60)
    monkeypatch.setattr(imgproxy, "_ip_buckets", {})
    mock_upstream(monkeypatch, ok_image)
    first = await client.get("/api/img", params={"url": ALLOWED})
    second = await client.get("/api/img", params={"url": ALLOWED})
    third = await client.get("/api/img", params={"url": ALLOWED})
    assert (first.status_code, second.status_code) == (200, 200)
    assert third.status_code == 429
    assert 0 < int(third.headers["retry-after"]) <= 60
    assert third.headers["cache-control"] == "no-store"


def test_parse_extra_hosts_rejects_suffixes_and_garbage():
    from app.config import _parse_extra_hosts

    assert _parse_extra_hosts("nextcloud.example.com, files.example.org.") == [
        "nextcloud.example.com",
        "files.example.org",
    ]
    # A bare public suffix, IP literal or malformed entry must not widen the
    # allowlist.
    assert _parse_extra_hosts("com") == []
    assert _parse_extra_hosts("10.0.0.5, 192.168.1.1") == []
    assert _parse_extra_hosts("evil..com, nota host!, .hidden, -evil.com, evil-.com") == []
    assert _parse_extra_hosts("") == []
    # Two-label homelab names are allowed (flagged with a warning in logs).
    assert _parse_extra_hosts("nas.local") == ["nas.local"]


def test_frontend_known_hosts_match_backend_allowlist():
    # KNOWN_HOSTS in frontend/src/lib/imgUrl.ts and DEFAULT_ALLOWED_HOSTS in
    # app/imgproxy.py are maintained by hand in two languages; drift silently
    # breaks images on exactly the CDN-blocked clients this proxy exists for.
    import re
    from pathlib import Path

    ts = Path(__file__).resolve().parent.parent / "frontend" / "src" / "lib" / "imgUrl.ts"
    m = re.search(r"const KNOWN_HOSTS = \[(.*?)\];", ts.read_text(encoding="utf-8"), re.S)
    assert m, "KNOWN_HOSTS array not found in imgUrl.ts"
    frontend_hosts = set(re.findall(r'"([^"]+)"', m.group(1)))
    assert frontend_hosts == set(imgproxy.DEFAULT_ALLOWED_HOSTS)
