"""
Every API endpoint must be behind a login.

This is a whole-surface check rather than a handful of spot tests on purpose.
The hole it closes was not one careless endpoint: /api/sgdb-refresh,
/api/hltb-refresh, /api/igdb-refresh and a row of debug routes had no auth
dependency at all, so anyone who could reach the server could wipe every
cover in the install. Endpoints get added often; a test that enumerates the
router catches the next one, and a test of three named routes does not.
"""

import httpx
import pytest
from fastapi.routing import APIRoute

from app import auth
from app.db.repositories.users import create_user
from app.deps import require_admin, require_user
from app.main import app
from tests.conftest import requires_db

# The only routes that may be reached without a session, and why. Anything
# else needs require_user or require_admin. Think hard before adding to this.
PUBLIC = {
    "/api/auth/status",  # the SPA asks this to decide whether to show login
    "/api/auth/setup",   # first-run: creates the admin, self-disables after
    "/api/auth/login",
    "/api/auth/logout",
    # Same-origin image proxy: public CDN bytes only — the host allowlist in
    # app/imgproxy.py rejects anything else with 400, non-image content types
    # are downgraded, responses carry nosniff + a sandboxed CSP, and a per-IP
    # rate limit bounds abuse. No user data is reachable, and <img> tags work
    # logged out too.
    "/api/img",
    "/{full_path:path}",  # the SPA itself; the API it calls is still gated
}


def _auth_dep(route: APIRoute) -> str | None:
    """Which auth dependency guards this route, if any."""
    seen, stack = set(), list(route.dependant.dependencies)
    while stack:
        dep = stack.pop()
        if dep.call in (require_admin,):
            return "admin"
        if dep.call in (require_user,):
            seen.add("user")
        stack.extend(dep.dependencies)
    return "user" if seen else None


def test_no_endpoint_is_reachable_without_a_session():
    unguarded = sorted(
        f"{sorted(r.methods)[0]} {r.path}"
        for r in app.routes
        if isinstance(r, APIRoute) and r.path not in PUBLIC and _auth_dep(r) is None
    )
    assert not unguarded, "endpoints with no auth dependency:\n  " + "\n  ".join(unguarded)


def test_install_wide_jobs_are_admin_only():
    """These rewrite rows in every account's library — the cover job says in
    its own UI copy that it overwrites manually chosen art."""
    want_admin = {
        "/api/sgdb-refresh",
        "/api/hltb-refresh",
        "/api/igdb-refresh",
        "/api/exophase-refresh",
        "/api/exophase-import-icons",
        "/api/xbox-dedup-games",
    }
    by_path = {r.path: _auth_dep(r) for r in app.routes if isinstance(r, APIRoute)}
    for path in want_admin:
        assert path in by_path, f"{path} no longer exists — update this test"
        assert by_path[path] == "admin", f"{path} is guarded by {by_path[path]}, not admin"


def test_install_wide_signin_routes_are_admin_only():
    """These overwrite the install-wide credential files the whole household
    syncs with — the xbox/psn refresh token files in config.DATA_DIR
    (app/platforms/xbox_auth.py, app/platforms/psn_auth.py) — and xbox-setup-poll hands the fresh
    Xbox refresh token back in its response. Left on require_user, any
    signed-in family member could silently re-point every account's PSN/Xbox
    sync at their own sign-in and read the token."""
    want_admin = {
        "/api/xbox-setup",
        "/api/xbox-setup-poll",
        "/api/psn-service-ticket",
    }
    by_path = {r.path: _auth_dep(r) for r in app.routes if isinstance(r, APIRoute)}
    for path in want_admin:
        assert path in by_path, f"{path} no longer exists — update this test"
        assert by_path[path] == "admin", f"{path} is guarded by {by_path[path]}, not admin"


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@requires_db
async def test_cover_refresh_rejects_anonymous_and_non_admin(db_conn, client):
    resp = await client.post("/api/sgdb-refresh?force=true")
    assert resp.status_code == 401

    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})

    resp = await client.post("/api/sgdb-refresh?force=true")
    assert resp.status_code == 403


_SIGNIN_REQUESTS = [
    ("GET", "/api/xbox-setup", {}),
    ("GET", "/api/xbox-setup-poll?device_code=stub-device-code", {}),
    ("POST", "/api/psn-service-ticket", {"json": {"npsso": "stub-npsso"}}),
]


@requires_db
@pytest.mark.parametrize(
    "method,url,kwargs",
    _SIGNIN_REQUESTS,
    ids=["xbox-setup", "xbox-setup-poll", "psn-service-ticket"],
)
async def test_install_wide_signin_rejects_anonymous_and_non_admin(
    db_conn, client, method, url, kwargs
):
    """The dependency itself, not only the introspection above: a signed-in
    non-admin must be refused before the handler touches the install-wide
    credential file. The stubbed-looking device code and npsso would fail the
    exchange loudly if the gate ever let the call through."""
    resp = await client.request(method, url, **kwargs)
    assert resp.status_code == 401

    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})

    resp = await client.request(method, url, **kwargs)
    assert resp.status_code == 403


@requires_db
async def test_export_stays_open_to_every_signed_in_user(db_conn, client):
    """It moved out of the admin-only Maintenance page and into the profile
    modal; it must not have picked up an admin gate on the way."""
    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})

    resp = await client.get("/api/export")
    assert resp.status_code == 200
    assert resp.json()["username"] == "kid"
