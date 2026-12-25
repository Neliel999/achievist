"""
DB-backed contract tests for the admin router after its conversion to
response models (issue #96): each served body validates against
app/schemas/admin.py and carries exactly the model's keys.

Upstream calls are stubbed: howlongtobeatpy for /api/hltb-test,
httpx.MockTransport behind a patched make_client for /api/sgdb-search, and a
recorded no-op for kick_job on the refresh triggers so no enrichment job
actually spawns.
"""

from types import SimpleNamespace

import httpx
import pytest

from app import auth, config, hltb as hltb_names
from app import http as http_mod
from app import jobs as jobs_mod
from app.db.repositories.achievements import upsert_achievement
from app.db.repositories.games import upsert_platform_game
from app.db.repositories.users import create_user
from app.main import app
from app.schemas.admin import (
    ExophaseImportIconsResponse,
    HltbTestResult,
    SgdbSearchResponse,
    SgdbSearchResult,
)
from app.schemas.common import StatusOk, SyncTriggerResponse
from tests.conftest import requires_db

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(db_conn, client, username: str, is_admin: bool):
    await create_user(db_conn, username, auth.hash_password("password1234"), is_admin=is_admin)
    await db_conn.commit()
    resp = await client.post("/api/auth/login", json={"username": username, "password": "password1234"})
    assert resp.status_code == 200


def _fake_hltb(entry):
    class _FakeHLTB:
        def __init__(self, *_args, **_kwargs):
            pass

        async def async_search(self, _query):
            return [entry]

    return _FakeHLTB


@requires_db
async def test_hltb_test_body_validates(db_conn, client, monkeypatch):
    await _login(db_conn, client, "admin_hltb_contract", is_admin=True)
    entry = SimpleNamespace(
        game_name="Halo 3",
        similarity=0.97,
        main_story=None,  # absent comp_* keys leave the library default None
        main_extra=None,
        completionist=21.5,
    )
    monkeypatch.setattr("howlongtobeatpy.HowLongToBeat", _fake_hltb(entry))

    resp = await client.get("/api/hltb-test", params={"name": "Halo 3"})
    assert resp.status_code == 200
    body = resp.json()
    HltbTestResult.model_validate(body)
    assert set(body) == set(HltbTestResult.model_fields)
    assert body == {
        "name": "Halo 3",
        "searched": hltb_names.clean_name("Halo 3"),
        "matched": "Halo 3",
        "similarity": 0.97,
        "main_story": None,
        "main_extra": None,
        "completionist": 21.5,
    }


def _sgdb_mock_client(handler):
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _sgdb_handler(request: httpx.Request) -> httpx.Response:
    url = str(request.url)
    if "/search/autocomplete/" in url:
        return httpx.Response(200, json={"success": True, "data": [{"id": 7, "name": "Halo 3"}]})
    if "/heroes/game/" in url:
        return httpx.Response(200, json={"success": True, "data": [{"url": "https://cdn/hero.png"}]})
    if "/grids/game/" in url:
        dims = request.url.params.get("dimensions")
        if dims == "600x900":
            return httpx.Response(200, json={"success": True, "data": [{"url": "https://cdn/vert.png"}]})
        return httpx.Response(200, json={"success": True, "data": [{"url": f"https://cdn/grid-{dims}.png"}]})
    if "/icons/game/" in url:
        return httpx.Response(200, json={"success": True, "data": [{"url": "https://cdn/icon.png"}]})
    raise AssertionError(f"unexpected request: {url}")


@requires_db
async def test_sgdb_search_text_query_body_validates(db_conn, client, monkeypatch):
    await _login(db_conn, client, "sgdb_user_text", is_admin=False)
    monkeypatch.setattr(config, "SGDB_API_KEY", "test-key")

    monkeypatch.setattr(http_mod, "make_client", lambda **kw: _sgdb_mock_client(_sgdb_handler))

    resp = await client.get("/api/sgdb-search", params={"q": "halo"})
    assert resp.status_code == 200
    body = resp.json()
    SgdbSearchResponse.model_validate(body)
    assert set(body) == set(SgdbSearchResponse.model_fields)
    assert body["games"] == [
        {
            "id": 7,
            "name": "Halo 3",
            "heroes": ["https://cdn/hero.png"],
            "grids": ["https://cdn/grid-460x215.png", "https://cdn/grid-920x430.png"],
            "verticals": ["https://cdn/vert.png"],
            "icons": ["https://cdn/icon.png"],
        }
    ]


@requires_db
async def test_sgdb_search_numeric_id_body_validates(db_conn, client, monkeypatch):
    await _login(db_conn, client, "sgdb_user_id", is_admin=False)
    monkeypatch.setattr(config, "SGDB_API_KEY", "test-key")

    monkeypatch.setattr(http_mod, "make_client", lambda **kw: _sgdb_mock_client(_sgdb_handler))

    resp = await client.get("/api/sgdb-search", params={"q": "7"})
    assert resp.status_code == 200
    body = resp.json()
    SgdbSearchResponse.model_validate(body)
    # numeric queries skip the autocomplete call and go straight to the art
    assert body["games"][0]["id"] == 7
    assert body["games"][0]["name"] == "Game ID 7"
    assert set(body["games"][0]) == set(SgdbSearchResult.model_fields)


@requires_db
async def test_refresh_triggers_answer_202_started(db_conn, client, monkeypatch):
    await _login(db_conn, client, "admin_refresh_contract", is_admin=True)
    import app.routers.admin as admin_router

    kicked = []
    record = lambda name, job: kicked.append(name)
    # exophase-refresh still kicks from the router's own from-import; the
    # refresh trio now kicks from app/services/admin.py through the app.jobs
    # module — patch both seams so no real enrichment job spawns.
    monkeypatch.setattr(admin_router, "kick_job", record)
    monkeypatch.setattr(jobs_mod, "kick_job", record)

    for path in ("/api/exophase-refresh", "/api/hltb-refresh", "/api/igdb-refresh", "/api/sgdb-refresh"):
        resp = await client.post(path)
        assert resp.status_code == 202
        body = resp.json()
        SyncTriggerResponse.model_validate(body)
        assert body == {"status": "started"}
    assert set(kicked) == {"exophase_360_icons", "hltb", "igdb", "sgdb"}


@requires_db
async def test_exophase_import_icons_body_validates(db_conn, client):
    await _login(db_conn, client, "admin_exo_contract", is_admin=True)
    game_id = await upsert_platform_game(db_conn, "xbox", "title-1", "Halo 3", None, 1)
    await upsert_achievement(db_conn, game_id, "ach-1", "Achievement One", None, None, 10, None)
    await db_conn.commit()

    resp = await client.post(
        "/api/exophase-import-icons",
        json={"game_name": "Halo 3", "icons": {"Achievement One": "https://cdn/a1.png"}},
    )
    assert resp.status_code == 200
    body = resp.json()
    ExophaseImportIconsResponse.model_validate(body)
    assert set(body) == set(ExophaseImportIconsResponse.model_fields)
    assert body == {
        "game_name": "Halo 3",
        "achievements_found": 1,
        "icons_updated": 1,
        "achievements_created": 0,
    }


@requires_db
async def test_art_set_and_sgdb_set_answer_status_ok(db_conn, client):
    await _login(db_conn, client, "admin_art_contract", is_admin=False)
    game_id = await upsert_platform_game(db_conn, "steam", "42", "Art Test", None, 10)
    await db_conn.commit()

    cases = [
        ("/api/art-set", {"platform_game_id": game_id, "field": "icon", "url": "https://cdn/icon.png"}),
        ("/api/art-set", {"platform_game_id": game_id, "field": "cover", "url": ""}),
        ("/api/sgdb-set", {"platform_game_id": game_id, "url": "https://cdn/cover.png"}),
    ]
    for path, params in cases:
        resp = await client.post(path, params=params)
        assert resp.status_code == 200
        body = resp.json()
        StatusOk.model_validate(body)
        assert body == {"status": "ok"}
