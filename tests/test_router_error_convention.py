"""
Status-code tests for the error convention documented in app/routers/__init__.py:
failures come back with a real HTTP status and the message in FastAPI's
`detail` field — never as HTTP 200 with a {"error": ...} body (issue #95).

Covers the admin/debug/games sites converted from the old 200+error envelope,
plus a source scan that keeps the convention from regressing.
"""
import re
from contextlib import asynccontextmanager
from pathlib import Path

import httpx

from app import auth, config
from app.db.repositories.users import create_user
from app.main import app
from app.platforms import exophase
from tests.conftest import requires_db

pytestmark = requires_db


@asynccontextmanager
async def _client_for(db_conn, username: str, is_admin: bool):
    """A logged-in ASGI client; `is_admin` picks the require_admin vs
    require_user guard level."""
    user = await create_user(db_conn, username, auth.hash_password("password1234"), is_admin=is_admin)
    await db_conn.commit()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.post("/api/auth/login", json={"username": user["username"], "password": "password1234"})
        assert resp.status_code == 200
        yield c


async def test_no_router_returns_an_error_envelope():
    """Acceptance criterion for #95: `grep '"error":' app/routers` stays
    empty apart from the intentional docstring mention in __init__.py."""
    routers = Path(__file__).resolve().parent.parent / "app" / "routers"
    hits = []
    for path in sorted(routers.glob("*.py")):
        if path.name == "__init__.py":  # the documented convention mention
            continue
        for lineno, line in enumerate(path.read_text().splitlines(), 1):
            if re.search(r"""["']error["']\s*:""", line):
                hits.append(f"{path.name}:{lineno}")
    assert not hits, "routers returning an error envelope:\n  " + "\n  ".join(hits)


async def test_hltb_test_no_results_is_404_not_200_error(monkeypatch, db_conn):
    """Regression guard: the 404 raise must not be swallowed by the generic
    `except Exception` (HTTPException is an Exception) and re-emitted as 502."""

    class _FakeHLTB:
        def __init__(self, *_args, **_kwargs):
            pass

        async def async_search(self, _query):
            return []

    monkeypatch.setattr("howlongtobeatpy.HowLongToBeat", _FakeHLTB)
    async with _client_for(db_conn, "admin_hltb404", is_admin=True) as c:
        resp = await c.get("/api/hltb-test", params={"name": "No Such Game"})
    assert resp.status_code == 404
    assert "no results" in resp.json()["detail"]
    assert "error" not in resp.json()


async def test_hltb_test_upstream_failure_is_502(monkeypatch, db_conn):
    class _FakeHLTB:
        def __init__(self, *_args, **_kwargs):
            pass

        async def async_search(self, _query):
            raise RuntimeError("hltb upstream exploded")

    monkeypatch.setattr("howlongtobeatpy.HowLongToBeat", _FakeHLTB)
    async with _client_for(db_conn, "admin_hltb502", is_admin=True) as c:
        resp = await c.get("/api/hltb-test", params={"name": "Any Game"})
    assert resp.status_code == 502
    assert "hltb upstream exploded" in resp.json()["detail"]


async def test_exophase_import_icons_requires_fields_400(db_conn):
    async with _client_for(db_conn, "admin_exo400", is_admin=True) as c:
        resp = await c.post("/api/exophase-import-icons", json={"game_name": "", "icons": {}})
    assert resp.status_code == 400
    assert "game_name and icons required" in resp.json()["detail"]


async def test_exophase_import_icons_unknown_game_is_404(db_conn):
    async with _client_for(db_conn, "admin_exo404", is_admin=True) as c:
        resp = await c.post(
            "/api/exophase-import-icons",
            json={"game_name": "Definitely Not A Real Game XYZ", "icons": {"Ach": "https://example.com/i.png"}},
        )
    assert resp.status_code == 404
    assert "No xbox game found matching" in resp.json()["detail"]


async def test_sgdb_search_without_key_is_500(monkeypatch, db_conn):
    monkeypatch.setattr(config, "SGDB_API_KEY", "")
    async with _client_for(db_conn, "user_sgdb500", is_admin=False) as c:
        resp = await c.get("/api/sgdb-search", params={"q": "hades"})
    assert resp.status_code == 500
    assert "SGDB not configured" in resp.json()["detail"]


async def test_exophase_debug_unconfigured_is_500(monkeypatch, db_conn):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "")
    async with _client_for(db_conn, "admin_exo500", is_admin=True) as c:
        resp = await c.get("/api/exophase-debug")
    assert resp.status_code == 500
    assert "EXOPHASE_PLAYER_ID not configured" in resp.json()["detail"]


async def test_exophase_debug_upstream_failure_is_502(monkeypatch, db_conn):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "12345")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "test-token")

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("exophase unreachable")

    monkeypatch.setattr(exophase.ExophaseService, "fetch_games_list", _boom)
    async with _client_for(db_conn, "admin_exo502", is_admin=True) as c:
        resp = await c.get("/api/exophase-debug")
    assert resp.status_code == 502
    assert "Games list fetch failed" in resp.json()["detail"]
    assert "exophase unreachable" in resp.json()["detail"]
    # The access token must never leak into the error detail.
    assert "test-token" not in resp.json()["detail"]


async def test_sgdb_set_rejects_non_http_url_with_400(db_conn):
    """Regression guard: set_sgdb_cover's ServiceError(400) must surface as a
    400 — the route initially shipped without the try/except, so a rejected
    URL escaped the router as a 500."""
    async with _client_for(db_conn, "sgdb_set_400", is_admin=False) as c:
        resp = await c.post(
            "/api/sgdb-set", params={"platform_game_id": 1, "url": "ftp://cdn/x.png"}
        )
    assert resp.status_code == 400
    assert resp.json() == {"detail": "url must be empty (reset) or an http(s) URL"}
