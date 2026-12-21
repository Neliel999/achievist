"""
Same-origin image proxy backend (issue #15: proxy and cache remote images).

The frontend stores raw third-party image URLs (icon_url, sgdb_cover_url,
igdb_cover_url, achievement icons, avatars), so on clients that cannot reach
those CDN hosts directly (e.g. a phone on a VPN exit node) nothing renders.
GET /api/img?url=... fetches the image server-side instead, behind a host
allowlist so the endpoint cannot be abused as an open proxy, and caches the
body on disk with a TTL so previously-synced games keep rendering even when
an upstream host is unreachable (stale-if-error).

Config lives in app/config.py (IMG_PROXY_*); read at call time so tests can
monkeypatch it. Tests inject an httpx.MockTransport by patching
fetch_image's client_factory (tests inject a MockTransport-backed one).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
import os
import re
import threading
import time
from urllib.parse import urljoin, urlsplit

import httpx

from app import config
from app.http import HttpClientFactory

log = logging.getLogger(__name__)

# Image hosts the app actually stores in DB URL fields (found by grepping
# app/ for URL bases). Keep in sync with KNOWN_HOSTS in
# frontend/src/lib/imgUrl.ts. Matching is exact host or any subdomain.
#
# PSN needs more than the API host: m.np.playstation.com only serves JSON, and
# the image URLs inside its payloads (trophyIconUrl, trophyTitleIconUrl, and
# the legacy trophy icons) point at separate PSN CDNs that a grep for URL
# bases in app/ never finds — app/platforms/psn.py stores them verbatim. Hence
# these payload image hosts, which are NOT API hosts:
#   image.api.playstation.com    trophyIconUrl
#   dl.playstation.net           trophyTitleIconUrl (psnobj.prod.dl. / nsx.np.dl.)
#   np.community.playstation.net legacy trophy icons (trophyNN.np.community.)
DEFAULT_ALLOWED_HOSTS: tuple[str, ...] = (
    "cdn2.steamgriddb.com",
    "cdn.steamgriddb.com",
    "steamgriddb.com",
    "media.steampowered.com",
    "steamstatic.com",
    "steamcdn-a.akamaihd.net",
    "m.exophase.com",
    "images.igdb.com",
    "retroachievements.org",
    "image-ssl.xboxlive.com",
    # Xbox payload image hosts (same pattern as the PSN ones below): the
    # titlehub images[].url / displayImage and achievement mediaAssets URLs
    # that app/platforms/xbox.py stores verbatim are served from the EDS
    # image CDN, not from the API hosts a grep for URL bases finds.
    "images-eds-ssl.xboxlive.com",
    "images-eds.xboxlive.com",
    # Epic payload image hosts: store keyImages and achievement
    # unlockedIconLink/lockedIconLink stored verbatim by app/platforms/epic.py.
    "cdn1.epicgames.com",
    "cdn2.epicgames.com",
    # GOG boxart/background stored by app/platforms/gog.py come from
    # gogdb.org product.json, which serves them from images.gog-statics.com.
    "images.gog-statics.com",
    "thumbnails.roblox.com",
    "render.guildwars2.com",
    "wgcdn.co",
    "wargaming.net",
    "m.np.playstation.com",
    # PSN payload image hosts (see the comment above): not API hosts.
    "image.api.playstation.com",
    "dl.playstation.net",
    "np.community.playstation.net",
)

_MAX_REDIRECTS = 3
_REDIRECT_STATUSES = (301, 302, 303, 307, 308)

# Per-IP sliding-window budget for the public /api/img endpoint. In-memory on
# purpose: the app runs a single uvicorn process (see Dockerfile), the same
# assumption app/ratelimit.py makes. Behind a reverse proxy every request
# arrives from one address, so the default limit is deliberately generous.
#
# The IP is request.client.host, i.e. the direct peer. That is only the real
# client if the app is NOT fronted with FORWARDED_ALLOW_IPS=* / trusted
# --proxy-headers — under those settings X-Forwarded-For is attacker-controlled
# and would open one bucket per spoofed header. Keep the shipped uvicorn
# defaults (trusted proxy = 127.0.0.1 only) or front with a proxy that
# overwrites XFF itself.
_ip_buckets: dict[str, list[float]] = {}
_MAX_TRACKED_IPS = 10_000

# Global caps on concurrent upstream fetches, so one client cannot hold
# hundreds of large responses in memory at once. Plain counters are safe:
# the check-and-increment has no await between it, so it is atomic on the
# event loop (and these tests' loops). Beyond the cap, requests wait briefly
# for a slot instead of failing instantly, so a cold-cache page load warms
# the cache instead of serving a storm of 502s.
_ADMIT_WAIT_SECONDS = 5.0
_inflight = 0
_inflight_bytes = 0


class Throttled(Exception):
    """Raised when no fetch slot frees up within _ADMIT_WAIT_SECONDS."""

# Running total of cache-dir bytes, synced from disk at most every
# _RESYNC_INTERVAL_SECONDS. Makes the under-cap check O(1) per write; the
# O(n) scan runs when the cap is exceeded or the resync is due. _cache_write
# runs on thread-pool workers, so all mutation happens under _cache_lock.
_cache_bytes: int | None = None
_cache_lock = threading.Lock()
_last_sync = 0.0
_RESYNC_INTERVAL_SECONDS = 300
# Only .tmp files older than this are collected as crash orphans; a fresher
# one may belong to a write in flight on another worker.
_TMP_GRACE_SECONDS = 3600


def allow_request(ip: str) -> int:
    """0 if `ip` is within the /api/img request budget, else how many seconds
    until the oldest entry expires (for the 429's Retry-After)."""
    limit = config.IMG_PROXY_RATE_LIMIT
    window = config.IMG_PROXY_RATE_WINDOW_SECONDS
    now = time.monotonic()
    bucket = _ip_buckets.setdefault(ip, [])
    while bucket and now - bucket[0] > window:
        bucket.pop(0)
    if len(bucket) >= limit:
        return max(1, int(bucket[0] + window - now) + 1)
    bucket.append(now)
    if len(_ip_buckets) > _MAX_TRACKED_IPS:
        oldest = min(_ip_buckets, key=lambda k: _ip_buckets[k][-1] if _ip_buckets[k] else 0.0)
        _ip_buckets.pop(oldest, None)
    return 0


def host_allowed(url: str) -> bool:
    """True only for http(s) URLs on an allowlisted host (exact or subdomain).

    Rejects non-http schemes, userinfo, explicit non-standard ports, and
    empty hosts — everything that could turn /api/img into an open proxy or
    an SSRF vector.
    """
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return False
    if parts.scheme not in ("http", "https"):
        return False
    if parts.username or parts.password:
        return False
    # Scheme/port pairing: https only on 443, http only on 80, so a URL can
    # never claim one scheme while connecting with the other's port.
    if parts.scheme == "https" and port not in (None, 443):
        return False
    if parts.scheme == "http" and port not in (None, 80):
        return False
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        return False
    entries = DEFAULT_ALLOWED_HOSTS + tuple(config.IMG_PROXY_EXTRA_HOSTS)
    return any(host == e or host.endswith("." + e) for e in entries)


# Sidecar format version. Entries written without it (or with a different
# version) are treated as a miss, so a cache populated by an older build can
# never be trusted to carry a content type this build would not serve.
_CACHE_VERSION = 2


def _safe_content_type(raw: str | None) -> str:
    """Map an upstream Content-Type to one we are willing to serve from our
    own origin: images only, and never active content such as SVG (script,
    foreignObject). Anything else is downgraded to a non-renderable type.

    The allowlist includes whole websites (e.g. retroachievements.org), not
    just image CDNs, so the claimed type is never trusted verbatim.
    """
    media = (raw or "").split(";")[0].strip().lower()
    if re.fullmatch(r"image/[a-z0-9.+-]+", media) and "xml" not in media:
        return media
    return "application/octet-stream"


def _cache_paths(cache_dir: str, url: str) -> tuple[str, str]:
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return os.path.join(cache_dir, key + ".img"), os.path.join(cache_dir, key + ".json")


def _cache_read(cache_dir: str, url: str) -> tuple[bytes, str, float] | None:
    """Return (body, content_type, fetched_at) for a cached entry, else None."""
    img_path, meta_path = _cache_paths(cache_dir, url)
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
        if not isinstance(meta, dict) or meta.get("v") != _CACHE_VERSION:
            return None
        fetched_at = float(meta["fetched_at"])
        if not math.isfinite(fetched_at):
            return None
        with open(img_path, "rb") as f:
            body = f.read()
        # Re-validate on read: the gate at write time does not cover entries
        # written by older builds (handled by the version check above) or a
        # hand-edited sidecar.
        return body, _safe_content_type(str(meta["content_type"])), fetched_at
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _cache_write(cache_dir: str, url: str, body: bytes, content_type: str) -> None:
    img_path, meta_path = _cache_paths(cache_dir, url)
    os.makedirs(cache_dir, exist_ok=True)
    tmp_path = img_path + ".tmp"
    with open(tmp_path, "wb") as f:
        f.write(body)
    os.replace(tmp_path, img_path)
    meta_tmp = meta_path + ".tmp"
    with open(meta_tmp, "w", encoding="utf-8") as f:
        json.dump(
            {"v": _CACHE_VERSION, "url": url, "content_type": content_type, "fetched_at": time.time()}, f
        )
    os.replace(meta_tmp, meta_path)
    _evict_if_needed(cache_dir, os.path.getsize(img_path) + os.path.getsize(meta_path))


def _scan_cache(cache_dir: str) -> list[tuple[str, float, int]]:
    """All cache files (bodies, sidecars, stale .tmp from crashed writes),
    oldest first."""
    try:
        entries = []
        for name in os.listdir(cache_dir):
            if not name.endswith((".img", ".json", ".tmp")):
                continue
            p = os.path.join(cache_dir, name)
            try:
                entries.append((p, os.path.getmtime(p), os.path.getsize(p)))
            except OSError:
                continue
        entries.sort(key=lambda t: t[1])
        return entries
    except OSError:
        return []


def _evict_if_needed(cache_dir: str, added_bytes: int) -> None:
    """Keep the cache dir under IMG_PROXY_MAX_MB, deleting oldest first.

    `added_bytes` is the size of the write that just landed, so the common
    under-cap case never scans the directory. The scan runs when the cap is
    exceeded and at least every _RESYNC_INTERVAL_SECONDS even when under it
    (so counter drift self-corrects), and collects old orphaned .tmp files
    from crashed writes — but never a .tmp younger than _TMP_GRACE_SECONDS,
    which may belong to a write in flight.
    """
    global _cache_bytes, _last_sync
    max_bytes = config.IMG_PROXY_MAX_MB * 1024 * 1024
    with _cache_lock:
        now = time.time()
        if _cache_bytes is None or now - _last_sync > _RESYNC_INTERVAL_SECONDS:
            _cache_bytes = sum(size for _, _, size in _scan_cache(cache_dir))
            _last_sync = now
        _cache_bytes += added_bytes
        if _cache_bytes <= max_bytes:
            return
        files = _scan_cache(cache_dir)
        by_path = {p: size for p, _, size in files}
        total = sum(by_path.values())
        for path, mtime, _size in files:
            if total <= max_bytes:
                break
            if path.endswith(".tmp") and mtime > now - _TMP_GRACE_SECONDS:
                continue  # possibly mid-write on another worker
            sidecar = None
            if path.endswith(".img"):
                sidecar = path[:-4] + ".json"
            elif path.endswith(".json"):
                sidecar = path[:-5] + ".img"
            for p in (path, sidecar):
                if p is not None and p in by_path:
                    try:
                        os.remove(p)
                    except OSError:
                        continue  # still on disk: keep it counted
                    total -= by_path.pop(p)
        _cache_bytes = total
        _last_sync = now


async def fetch_image(url: str, client_factory: HttpClientFactory | None = None) -> tuple[bytes, str] | None:
    """Fetch `url` upstream (allowlist-checked) with disk cache.

    Returns (body, content_type), or None if upstream failed and there is no
    cached copy. A fresh cache entry is served without touching upstream; a
    stale one is revalidated but still served if upstream fails.
    """
    if not host_allowed(url):
        return None
    cache_dir = config.IMG_PROXY_CACHE_DIR
    ttl = config.IMG_PROXY_TTL_SECONDS
    cached = await asyncio.to_thread(_cache_read, cache_dir, url)
    if cached is not None and time.time() - cached[2] <= ttl:
        return cached[0], cached[1]

    def stale() -> tuple[bytes, str] | None:
        return (cached[0], cached[1]) if cached is not None else None

    global _inflight, _inflight_bytes
    max_image = config.IMG_PROXY_MAX_IMAGE_MB * 1024 * 1024
    max_inflight_bytes = config.IMG_PROXY_MAX_INFLIGHT_MB * 1024 * 1024
    max_inflight = config.IMG_PROXY_MAX_INFLIGHT
    deadline = time.monotonic() + _ADMIT_WAIT_SECONDS
    while _inflight >= max_inflight or _inflight_bytes + max_image > max_inflight_bytes:
        if time.monotonic() >= deadline:
            log.debug("imgproxy: no fetch slot within %.1fs for %.200r", _ADMIT_WAIT_SECONDS, url)
            raise Throttled()
        await asyncio.sleep(0.05)
    _inflight += 1
    _inflight_bytes += max_image
    try:
        # Image fetches keep their own timeout knob, shorter than the general
        # HTTP_TIMEOUT_SECONDS default: a hung CDN must not pin a fetch slot
        # (bounded by IMG_PROXY_MAX_INFLIGHT) for the full default.
        http = client_factory or HttpClientFactory()
        async with http.create(timeout=config.IMG_PROXY_TIMEOUT_SECONDS) as client:
            current = url
            for _ in range(_MAX_REDIRECTS + 1):
                async with client.stream("GET", current, follow_redirects=False) as resp:
                    if resp.status_code in _REDIRECT_STATUSES:
                        location = resp.headers.get("location")
                        if not location:
                            return stale()
                        try:
                            current = urljoin(current, location)
                        except ValueError:
                            log.warning("imgproxy: unparseable redirect target from %.200r", url)
                            return stale()
                        if not host_allowed(current):
                            log.warning("imgproxy: redirect to non-allowlisted host: %.200r", current)
                            return stale()
                        continue
                    if resp.status_code != 200:
                        log.warning("imgproxy: upstream %s for %.200r", resp.status_code, url)
                        return stale()
                    # Stream with a size cap: resp.content would buffer an
                    # arbitrarily large body into memory before the cache
                    # size cap ever gets a chance to run.
                    buf = bytearray()
                    async for chunk in resp.aiter_bytes():
                        buf.extend(chunk)
                        if len(buf) > max_image:
                            log.warning("imgproxy: response over %d bytes for %.200r", max_image, url)
                            return stale()
                    body = bytes(buf)
                    content_type = _safe_content_type(resp.headers.get("content-type"))
                    try:
                        await asyncio.to_thread(_cache_write, cache_dir, url, body, content_type)
                    except OSError as e:
                        # A failed cache write (disk full, evicted tmp, ...) must
                        # not fail the request: the body was fetched fine.
                        log.warning("imgproxy: cache write failed for %.200r: %.200s", url, e)
                    return body, content_type
            log.warning("imgproxy: too many redirects for %.200r", url)
            return stale()
    except (httpx.HTTPError, httpx.InvalidURL, ValueError, UnicodeError) as e:
        # InvalidURL is not an HTTPError subclass; anything here is an
        # upstream/URL problem, not a server bug — never surface a 500.
        log.warning("imgproxy: fetch failed for %.200r: %.200s", url, e)
        return stale()
    finally:
        _inflight -= 1
        _inflight_bytes -= max_image
