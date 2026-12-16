"""
Tests for local platform-icon overrides (PLATFORM_ICONS_DIR): the startup
scan, the manifest endpoint, and the serving route's containment check,
extension allowlist, Content-Type and size cap.

No database needed: the auth dependency is overridden (the routes only need
a session, not a user row) and requests go through an ASGI transport harness
copied from test_imgproxy.py. config.PLATFORM_ICONS_DIR is monkeypatched and
platform_icons._state reset, so each request lazily rescans the tmp dir —
the same path the lifespan's load_icons() takes at startup.
"""

import logging
import os

import httpx
import pytest

from app import config, platform_icons
from app.deps import require_user
from app.main import app

SVG = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
PNG = b"\x89PNG-fake"
WEBP = b"RIFF-fake-WEBP"


def write_icon(tmp_path, name: str, content: bytes = SVG) -> None:
    (tmp_path / name).write_bytes(content)


@pytest.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PLATFORM_ICONS_DIR", str(tmp_path))
    monkeypatch.setattr(platform_icons, "_state", None)
    app.dependency_overrides[require_user] = lambda: {"id": 1, "username": "tester", "is_admin": False}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c, tmp_path
    app.dependency_overrides.pop(require_user, None)


async def get_manifest(c) -> dict:
    r = await c.get("/api/platform-icons")
    assert r.status_code == 200
    return r.json()


# --- manifest ----------------------------------------------------------------


async def test_feature_off_when_dir_unset(client, monkeypatch):
    monkeypatch.setattr(config, "PLATFORM_ICONS_DIR", "")
    monkeypatch.setattr(platform_icons, "_state", None)
    c, _ = client
    body = await get_manifest(c)
    assert body["icons"] == {}
    r = await c.get("/api/platform-icons/steam.svg")
    assert r.status_code == 404


async def test_manifest_lists_registry_platforms_with_format_priority(client):
    c, tmp_path = client
    write_icon(tmp_path, "steam.png", PNG)
    write_icon(tmp_path, "steam.webp", WEBP)
    write_icon(tmp_path, "steam.svg", SVG)
    write_icon(tmp_path, "xbox.png", PNG)
    write_icon(tmp_path, "notaplatform.svg", SVG)   # not a PLATFORMS key — ignored
    write_icon(tmp_path, "steam.gif", b"GIF89a")     # extension not allowlisted — ignored
    write_icon(tmp_path, "notes.txt", b"hello")      # not an image — ignored
    (tmp_path / "subdir").mkdir()
    write_icon(tmp_path / "subdir", "psn.svg", SVG)  # not a file at the top level — ignored

    body = await get_manifest(c)
    # svg beats png beats webp for the same platform
    assert body["icons"] == {
        "steam": "/api/platform-icons/steam.svg",
        "xbox": "/api/platform-icons/xbox.png",
    }
    assert body["etag"]


async def test_console_scoped_icons_are_listed_and_served(client):
    """<platform>-<CONSOLE>.<ext> (psn-PS5.svg) is a console-scoped override:
    its own manifest key and serving path, same allowlist/containment."""
    c, tmp_path = client
    write_icon(tmp_path, "psn.svg")
    write_icon(tmp_path, "psn-PS5.svg")
    write_icon(tmp_path, "psn-PS4.png", PNG)
    body = await get_manifest(c)
    assert body["icons"]["psn"] == "/api/platform-icons/psn.svg"
    assert body["icons"]["psn-PS5"] == "/api/platform-icons/psn-PS5.svg"
    assert body["icons"]["psn-PS4"] == "/api/platform-icons/psn-PS4.png"
    r = await c.get("/api/platform-icons/psn-PS5.svg")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/svg+xml"
    assert r.headers["x-content-type-options"] == "nosniff"
    r = await c.get("/api/platform-icons/psn-PS4.png")
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"


async def test_misspelled_icon_names_are_ignored_but_logged(client, caplog):
    """Files with an allowed extension but a non-matching name must not be
    silently dropped — the scan says so at warning level."""
    c, tmp_path = client
    write_icon(tmp_path, "playstation5.svg")  # not <platform>-<CONSOLE>
    write_icon(tmp_path, "psn-ps5.svg")       # console tag must be uppercase
    write_icon(tmp_path, "evil-PS5.svg")      # unknown platform
    write_icon(tmp_path, "psn-.svg")           # empty console tag
    with caplog.at_level(logging.WARNING, logger="app.platform_icons"):
        body = await get_manifest(c)
    assert body["icons"] == {}
    for name in ("playstation5.svg", "psn-ps5.svg", "evil-PS5.svg", "psn-.svg"):
        assert name in caplog.text


async def test_etag_changes_when_the_icon_set_changes(client, monkeypatch):
    c, tmp_path = client
    write_icon(tmp_path, "steam.svg")
    first = await get_manifest(c)
    write_icon(tmp_path, "psn.svg")
    monkeypatch.setattr(platform_icons, "_state", None)  # rescan, as a restart would
    second = await get_manifest(c)
    assert second["etag"] != first["etag"]
    assert set(second["icons"]) == {"steam", "psn"}


async def test_manifest_supports_304_revalidation(client):
    c, tmp_path = client
    write_icon(tmp_path, "steam.svg")
    r = await c.get("/api/platform-icons")
    etag = r.headers["etag"]
    assert r.headers["cache-control"] == "no-cache"
    r2 = await c.get("/api/platform-icons", headers={"If-None-Match": etag})
    assert r2.status_code == 304
    assert r2.headers["etag"] == etag


async def test_load_icons_at_startup_is_what_the_routes_serve(client, monkeypatch):
    """The lifespan scans once; later requests use that state even if the env
    var changes underneath (no rescan per request)."""
    c, tmp_path = client
    write_icon(tmp_path, "steam.svg")
    state = platform_icons.load_icons()
    assert state["icons"] == {"steam": "steam.svg"}
    monkeypatch.setattr(config, "PLATFORM_ICONS_DIR", "")
    body = await get_manifest(c)
    assert body["icons"] == {"steam": "/api/platform-icons/steam.svg"}


# --- serving -----------------------------------------------------------------


@pytest.mark.parametrize(
    "name,content,content_type",
    [
        ("steam.svg", SVG, "image/svg+xml"),
        ("steam.png", PNG, "image/png"),
        ("steam.webp", WEBP, "image/webp"),
    ],
)
async def test_serves_icon_with_explicit_type_and_security_headers(client, name, content, content_type):
    c, tmp_path = client
    write_icon(tmp_path, name, content)
    r = await c.get(f"/api/platform-icons/{name}")
    assert r.status_code == 200
    assert r.content == content
    assert r.headers["content-type"] == content_type
    assert r.headers["x-content-type-options"] == "nosniff"
    # Sandboxed CSP so direct navigation to an SVG cannot run its scripts;
    # served via <img> this does not affect rendering.
    assert r.headers["content-security-policy"] == "default-src 'none'; sandbox"
    assert r.headers["etag"]
    r2 = await c.get(f"/api/platform-icons/{name}", headers={"If-None-Match": r.headers["etag"]})
    assert r2.status_code == 304


async def raw_get(path: str):
    """Send a request straight to the ASGI app with `path` exactly as a server
    like uvicorn delivers it (percent-decoded). httpx normalizes encoded dot
    segments in the URL client-side, which would mask what the router itself
    does with them."""
    from app.main import app as asgi_app

    messages = []
    request_sent = False

    async def receive():
        # Starlette's Response waits for http.disconnect after sending the
        # body, so answer the request once and then report the disconnect.
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    await asgi_app(
        {
            "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1",
            "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
            "query_string": b"", "root_path": "",
            "headers": [(b"host", b"test")], "client": ("127.0.0.1", 1234), "server": ("test", 80),
        },
        receive, send,
    )
    start = next(m for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    headers = {k.decode(): v.decode() for k, v in start["headers"]}
    return start["status"], headers, body


async def test_encoded_path_traversal_never_reaches_the_filesystem(client):
    """%2e%2e arrives decoded as '..' — a single segment, so the route matches
    and the containment check must reject it with 404. %2f arrives as '/', so
    the {filename} route cannot match across segments and the request falls
    through like any unknown /api path — it must never come back as file
    bytes with an image Content-Type."""
    _, tmp_path = client  # the fixture's auth override also covers raw calls
    write_icon(tmp_path, "steam.svg")
    status, _, _ = await raw_get("/api/platform-icons/..")
    assert status == 404
    status, headers, body = await raw_get("/api/platform-icons/../../etc/passwd")
    assert not headers.get("content-type", "").startswith("image/")
    assert b"root:" not in body
    status, headers, body = await raw_get("/api/platform-icons/steam.svg")
    assert status == 200
    assert headers["content-type"] == "image/svg+xml"
    assert body == SVG


async def test_unknown_platform_or_extension_is_404_even_if_the_file_exists(client):
    c, tmp_path = client
    write_icon(tmp_path, "evil.svg")
    write_icon(tmp_path, "steam.gif", b"GIF89a")
    write_icon(tmp_path, "steam.exe", b"MZ")
    for name in ("evil.svg", "steam.gif", "steam.exe"):
        r = await c.get(f"/api/platform-icons/{name}")
        assert r.status_code == 404, name
    body = await get_manifest(c)
    assert body["icons"] == {}


async def test_size_cap_ignores_oversized_files(client, monkeypatch):
    c, tmp_path = client
    monkeypatch.setattr(platform_icons, "MAX_ICON_BYTES", 4)
    write_icon(tmp_path, "steam.svg", SVG)  # 43 bytes > 4
    write_icon(tmp_path, "psn.svg", b"<svg")  # 4 bytes, within cap
    body = await get_manifest(c)
    assert body["icons"] == {"psn": "/api/platform-icons/psn.svg"}
    assert (await c.get("/api/platform-icons/steam.svg")).status_code == 404
    assert (await c.get("/api/platform-icons/psn.svg")).status_code == 200


async def test_symlink_pointing_out_of_the_icons_dir_is_not_served(client, tmp_path):
    c = client[0]
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.svg").write_bytes(b"<svg>secret</svg>")
    os.symlink(outside / "secret.svg", tmp_path / "xbox.svg")
    body = await get_manifest(c)
    assert body["icons"] == {}
    assert (await c.get("/api/platform-icons/xbox.svg")).status_code == 404


# --- containment unit tests ----------------------------------------------------


@pytest.mark.parametrize(
    "filename",
    [
        "..",
        "../config.py",
        "..%2f..%2fetc%2fpasswd",
        "sub/psn.svg",
        "/etc/passwd",
        "\\etc\\passwd",
        "steam.svg/../../x",
        "",
        "steam",       # no extension
        ".svg",        # no platform stem
        "psn-..",      # console tag may not be dots
        "psn-PS5/../x",  # separators rejected before the console check
        "evil-PS5.svg",  # unknown platform prefix
        "psn-.svg",    # empty console tag
        "psn-ps5.svg", # console tag must be uppercase alnum
    ],
)
def test_resolve_icon_path_rejects_escapes_and_non_icon_names(tmp_path, monkeypatch, filename):
    monkeypatch.setattr(config, "PLATFORM_ICONS_DIR", str(tmp_path))
    write_icon(tmp_path, "steam.svg")
    platform_icons.load_icons()
    assert platform_icons.resolve_icon_path(filename) is None


def test_resolve_icon_path_accepts_a_real_icon(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PLATFORM_ICONS_DIR", str(tmp_path))
    write_icon(tmp_path, "steam.svg")
    platform_icons.load_icons()
    resolved = platform_icons.resolve_icon_path("steam.svg")
    assert resolved is not None
    assert resolved.parent == tmp_path.resolve()
    assert resolved.is_file()


# --- auth ----------------------------------------------------------------------


async def test_routes_require_a_session(client):
    c, _ = client
    app.dependency_overrides.pop(require_user, None)
    assert (await c.get("/api/platform-icons")).status_code == 401
    assert (await c.get("/api/platform-icons/steam.svg")).status_code == 401
