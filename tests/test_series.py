"""
Tests for the /api/series endpoints — editorial game groupings with per-user
aggregate stats.

Two behaviors get the most coverage because they're easy to get wrong in SQL:
the igdb-merge (a game owned on several platforms counts once per series
entry) and the aggregate math (earned/total summed over merged games).
"""

from datetime import datetime, timedelta

import httpx
import pytest

from app import auth
from app.db.accounts import upsert_account
from app.db.games import (
    set_igdb_id,
    upsert_igdb_game,
    upsert_platform_game,
    upsert_user_game,
)
from app.db.users import create_user
from app.main import app
from tests.conftest import requires_db

pytestmark = requires_db

_NOW = datetime.now()


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(db_conn, client, username="parent", admin=True) -> int:
    user = await create_user(db_conn, username, auth.hash_password("parentpassword1"), is_admin=admin)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": username, "password": "parentpassword1"})
    return user["id"]


async def _seed_game(
    db_conn, account_id: int, app_id: str, name: str, *,
    earned: int = 0, total: int = 10, playtime: int = 0, days_ago: int | None = 1,
    platform: str = "steam", igdb_id: int | None = None,
) -> int:
    """A platform game plus the user's progress row for it."""
    game = await upsert_platform_game(db_conn, platform, app_id, name, None, total)
    if igdb_id is not None:
        await upsert_igdb_game(db_conn, igdb_id, name, None)
        await set_igdb_id(db_conn, game, igdb_id)
    last_played = None if days_ago is None else _NOW - timedelta(days=days_ago)
    await upsert_user_game(db_conn, account_id, game, playtime, earned, total, last_played)
    return game


async def _create_series(client, name="Persona", **extra) -> dict:
    resp = await client.post("/api/series", json={"name": name, **extra})
    assert resp.status_code == 201, resp.text
    return resp.json()


async def test_list_empty(db_conn, client):
    await _login(db_conn, client)
    resp = await client.get("/api/series")
    assert resp.status_code == 200
    assert resp.json() == []


async def test_reads_require_login(client):
    assert (await client.get("/api/series")).status_code == 401
    assert (await client.get("/api/series/persona")).status_code == 401


async def test_writes_require_admin(db_conn, client):
    await _login(db_conn, client, username="kid", admin=False)
    assert (await client.post("/api/series", json={"name": "Persona"})).status_code == 403
    assert (await client.patch("/api/series/1", json={"name": "X"})).status_code == 403
    assert (await client.post("/api/series/1/games", json={"game_id": 1})).status_code == 403
    assert (await client.delete("/api/series/1/games/1")).status_code == 403


async def test_writes_require_login(client):
    assert (await client.post("/api/series", json={"name": "Persona"})).status_code == 401


async def test_create_derives_slug_and_validates(db_conn, client):
    await _login(db_conn, client)
    series = await _create_series(client, name="Shin Megami Tensei!")
    assert series["slug"] == "shin-megami-tensei"
    assert series["name"] == "Shin Megami Tensei!"

    # explicit slug is kept
    other = await _create_series(client, name="Other", slug="my-slug-2")
    assert other["slug"] == "my-slug-2"

    assert (await client.post("/api/series", json={})).status_code == 400
    assert (await client.post("/api/series", json={"name": "X", "slug": "Bad Slug!"})).status_code == 400
    # duplicate slug -> 409
    assert (await client.post("/api/series", json={"name": "Again", "slug": "my-slug-2"})).status_code == 409


async def test_update_series(db_conn, client):
    await _login(db_conn, client)
    series = await _create_series(client, name="Persona")
    await _create_series(client, name="Other", slug="other")

    resp = await client.patch(f"/api/series/{series['id']}", json={"description": "JRPG saga", "name": "Persona!"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Persona!"
    assert body["description"] == "JRPG saga"
    assert body["slug"] == "persona"  # untouched

    # slug change works, conflict 409s, unknown id 404s
    resp = await client.patch(f"/api/series/{series['id']}", json={"slug": "persona-saga"})
    assert resp.json()["slug"] == "persona-saga"
    assert (await client.patch(f"/api/series/{series['id']}", json={"slug": "other"})).status_code == 409
    assert (await client.patch("/api/series/9999", json={"name": "X"})).status_code == 404
    assert (await client.patch(f"/api/series/{series['id']}", json={"slug": "Not Valid"})).status_code == 400


async def test_membership_crud(db_conn, client):
    user_id = await _login(db_conn, client)
    acct = await upsert_account(db_conn, user_id, "steam", "111", {})
    game1 = await _seed_game(db_conn, acct, "g1", "Game One")
    game2 = await _seed_game(db_conn, acct, "g2", "Game Two")
    await db_conn.commit()
    series = await _create_series(client)

    resp = await client.post(f"/api/series/{series['id']}/games", json={"game_id": game1})
    assert resp.status_code == 201
    assert resp.json() == {"series_id": series["id"], "game_id": game1, "order_index": 0, "entry_type": "main"}

    # order_index auto-increments; entry_type is validated
    resp = await client.post(
        f"/api/series/{series['id']}/games", json={"game_id": game2, "entry_type": "spin-off", "order_index": 5},
    )
    assert resp.status_code == 201
    assert resp.json()["order_index"] == 5
    assert resp.json()["entry_type"] == "spin-off"

    resp = await client.post(f"/api/series/{series['id']}/games", json={"game_id": game2})
    assert resp.status_code == 409
    assert (await client.post(f"/api/series/{series['id']}/games", json={"game_id": game1, "entry_type": "bogus"})).status_code == 400
    assert (await client.post(f"/api/series/{series['id']}/games", json={"game_id": 9999})).status_code == 404
    assert (await client.post("/api/series/9999/games", json={"game_id": game1})).status_code == 404
    assert (await client.post(f"/api/series/{series['id']}/games", json={})).status_code == 400

    resp = await client.delete(f"/api/series/{series['id']}/games/{game2}")
    assert resp.status_code == 204
    assert (await client.delete(f"/api/series/{series['id']}/games/{game2}")).status_code == 404


async def test_detail_aggregates_and_ordering(db_conn, client):
    user_id = await _login(db_conn, client)
    acct = await upsert_account(db_conn, user_id, "steam", "111", {})
    done = await _seed_game(db_conn, acct, "done", "Done Game", earned=10, total=10, playtime=600)
    partial = await _seed_game(db_conn, acct, "part", "Partial Game", earned=5, total=10, playtime=120, days_ago=3)
    await db_conn.commit()
    series = await _create_series(client, name="Saga")
    # insert out of order on purpose: ordering comes from order_index
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": partial, "order_index": 1})
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": done, "order_index": 0})

    resp = await client.get("/api/series/saga")
    assert resp.status_code == 200
    body = resp.json()
    assert body["name"] == "Saga"
    assert body["game_count"] == 2
    assert body["completed_count"] == 1
    assert body["total_earned"] == 15
    assert body["total_possible"] == 20
    assert body["completion_pct"] == 75.0

    games = body["games"]
    assert [g["name"] for g in games] == ["Done Game", "Partial Game"]
    assert games[0]["platform_game_id"] == done
    assert games[0]["earned_achievements"] == 10
    assert games[0]["completion_pct"] == 100.0
    assert games[0]["platforms"] == ["steam"]
    assert games[1]["earned_achievements"] == 5
    assert games[1]["playtime_minutes"] == 120
    assert games[1]["last_played_at"] is not None

    # list endpoint carries the same aggregates
    listed = (await client.get("/api/series")).json()
    assert len(listed) == 1
    assert listed[0]["slug"] == "saga"
    assert listed[0]["game_count"] == 2
    assert listed[0]["completed_count"] == 1
    assert listed[0]["completion_pct"] == 75.0


async def test_unowned_member_uses_catalog_total(db_conn, client):
    user_id = await _login(db_conn, client)
    acct = await upsert_account(db_conn, user_id, "steam", "111", {})
    owned = await _seed_game(db_conn, acct, "owned", "Owned", earned=4, total=10)
    unowned = await _seed_game(db_conn, acct, "ghost", "Ghost", earned=0, total=0)
    await db_conn.execute("DELETE FROM user_games WHERE platform_game_id = %s", (unowned,))
    await db_conn.commit()
    series = await _create_series(client)
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": owned})
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": unowned})

    body = (await client.get("/api/series/persona")).json()
    ghost = next(g for g in body["games"] if g["name"] == "Ghost")
    assert ghost["earned_achievements"] == 0
    assert ghost["total_achievements"] == 0  # catalog total was 0
    assert ghost["completion_pct"] == 0.0
    assert body["game_count"] == 2
    assert body["total_earned"] == 4
    assert body["total_possible"] == 10


async def test_same_game_on_two_platforms_counts_once(db_conn, client):
    """The acceptance criterion: synced from multiple platforms, one entry."""
    user_id = await _login(db_conn, client)
    steam = await upsert_account(db_conn, user_id, "steam", "111", {})
    psn = await upsert_account(db_conn, user_id, "psn", "222", {})
    await upsert_igdb_game(db_conn, 500, "God of War", None)
    g_steam = await _seed_game(db_conn, steam, "gow-steam", "God of War", earned=3, total=10, platform="steam", igdb_id=500)
    g_psn = await _seed_game(db_conn, psn, "gow-psn", "God of War", earned=4, total=10, platform="psn", igdb_id=500, days_ago=0)
    solo = await _seed_game(db_conn, steam, "solo", "Solo Game", earned=1, total=4)  # no igdb_id
    await db_conn.commit()
    series = await _create_series(client, name="Sagas")
    for gid in (g_steam, g_psn, solo):
        resp = await client.post(f"/api/series/{series['id']}/games", json={"game_id": gid})
        assert resp.status_code == 201

    body = (await client.get("/api/series/sagas")).json()
    # the two IGDB-linked rows merge into ONE game; the igdb-less one is separate
    assert body["game_count"] == 2
    assert body["completed_count"] == 0
    assert body["total_earned"] == 3 + 4 + 1
    assert body["total_possible"] == 10 + 10 + 4
    assert body["completion_pct"] == round(8 / 24 * 100, 1)

    gow = next(g for g in body["games"] if g["name"] == "God of War")
    assert gow["platforms"] == ["psn", "steam"]
    assert gow["earned_achievements"] == 7
    assert gow["total_achievements"] == 20
    assert gow["completion_pct"] == 35.0
    # representative row is the higher-completion one (psn 40% > steam 30%)
    assert gow["platform_game_id"] == g_psn
    assert gow["last_played_at"] is not None

    # list endpoint agrees
    listed = (await client.get("/api/series")).json()
    assert listed[0]["game_count"] == 2

    # removing via either platform row removes both memberships (igdb cascade)
    resp = await client.delete(f"/api/series/{series['id']}/games/{g_steam}")
    assert resp.status_code == 204
    body = (await client.get("/api/series/sagas")).json()
    assert body["game_count"] == 1
    assert [g["name"] for g in body["games"]] == ["Solo Game"]

async def test_series_scoped_to_logged_in_user(db_conn, client):
    """Aggregates only count the requesting user's progress."""
    user_id = await _login(db_conn, client)
    acct = await upsert_account(db_conn, user_id, "steam", "111", {})
    game = await _seed_game(db_conn, acct, "g", "Game", earned=10, total=10)
    await db_conn.commit()
    series = await _create_series(client)
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": game})

    # parent's view: full progress counted
    body = (await client.get("/api/series/persona")).json()
    assert body["total_earned"] == 10
    assert body["completed_count"] == 1

    # a different user with an account but no progress on the game sees zeros
    other_id = await _login(db_conn, client, username="kid", admin=False)
    await upsert_account(db_conn, other_id, "steam", "999", {})
    await db_conn.commit()

    body = (await client.get("/api/series/persona")).json()
    assert body["total_earned"] == 0
    assert body["completed_count"] == 0
    assert body["game_count"] == 1  # membership is global; progress is per-user
async def test_game_detail_lists_series(db_conn, client):
    user_id = await _login(db_conn, client)
    acct = await upsert_account(db_conn, user_id, "steam", "111", {})
    await upsert_igdb_game(db_conn, 500, "God of War", None)
    g_steam = await _seed_game(db_conn, acct, "gow-steam", "God of War", igdb_id=500)
    psn_acct = await upsert_account(db_conn, user_id, "psn", "222", {})
    g_psn = await _seed_game(db_conn, psn_acct, "gow-psn", "God of War", platform="psn", igdb_id=500)
    plain = await _seed_game(db_conn, acct, "plain", "Plain Game")
    await db_conn.commit()
    series = await _create_series(client, name="Sagas")
    # membership is only on the PSN row; the Steam row links via shared igdb_id
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": g_psn})

    for gid in (g_steam, g_psn):
        body = (await client.get(f"/api/games/{gid}")).json()
        assert body["series"] == [{"id": series["id"], "name": "Sagas", "slug": "sagas"}]
    body = (await client.get(f"/api/games/{plain}")).json()
    assert body["series"] == []


async def test_detail_unknown_slug(db_conn, client):
    await _login(db_conn, client)
    assert (await client.get("/api/series/nope")).status_code == 404


