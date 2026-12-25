"""
DB-backed contract test for GET /api/exophase-debug after its conversion to a
response model (issue #96): the served body validates against
app/schemas/debug.py's ExophaseDebugResponse. The upstream fetch is
monkeypatched; /api/xbox-360-debug already has full coverage in
tests/test_xbox_360_debug.py (extended there with a model_validate pin).
"""

import httpx
import pytest

from app import auth, config
from app.db.repositories.achievements import upsert_achievement
from app.db.repositories.games import upsert_platform_game
from app.db.repositories.users import create_user
from app.main import app
from app.schemas.debug import ExophaseDebugResponse
from tests.conftest import requires_db

pytestmark = requires_db


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_exophase_debug_body_validates(db_conn, client, monkeypatch):
    await create_user(db_conn, "parent", auth.hash_password("parentpassword1"), is_admin=True)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "parent", "password": "parentpassword1"})

    # an xbox game with one icon-less achievement, so the missing-icons list is non-empty
    game = await upsert_platform_game(db_conn, "xbox", "360title", "Halo 3", None, 1)
    await upsert_achievement(db_conn, game, "a1", "First", "", None, 10, None)
    await db_conn.commit()

    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "12345")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "stub-token")

    import app.platforms.exophase as exophase

    async def fake_fetch_games_list(client, player_id, access_token):
        # the JSON API sends master_id as a number
        return [
            {"title": "Halo 3", "master_id": 777, "is_360": True},
            {"title": "Other Game", "master_id": 888, "is_360": False},
        ]

    monkeypatch.setattr(exophase, "fetch_games_list", fake_fetch_games_list)

    resp = await client.get("/api/exophase-debug")
    assert resp.status_code == 200
    body = resp.json()
    ExophaseDebugResponse.model_validate(body)
    assert set(body) == set(ExophaseDebugResponse.model_fields)
    assert body["exophase_total_games"] == 2
    assert body["exophase_360_games"] == 1
    assert body["exophase_360_titles"] == ["Halo 3"]
    match = body["db_xbox_games_with_missing_icons"][0]
    assert set(match) == {"db_game", "slug", "exo_slug", "missing_icons", "exophase_match", "is_360_match"}
    assert match["db_game"] == "Halo 3"
    assert match["missing_icons"] == 1
    assert match["exophase_match"] == 777
    assert match["is_360_match"] == 777


async def test_debug_routes_require_admin(db_conn, client):
    assert (await client.get("/api/xbox-360-debug", params={"game_id": 1})).status_code == 401
    assert (await client.get("/api/exophase-debug")).status_code == 401
    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})
    assert (await client.get("/api/xbox-360-debug", params={"game_id": 1})).status_code == 403
    assert (await client.get("/api/exophase-debug")).status_code == 403
