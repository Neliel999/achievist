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
    assert resp.json() == {"series_id": series["id"], "game_id": game1, "order_index": 0, "entry_types": ["main"]}

    # order_index is honored; entry_types accepts several tags and validates them
    resp = await client.post(
        f"/api/series/{series['id']}/games",
        json={"game_id": game2, "entry_types": ["spin-off", "remake"], "order_index": 5},
    )
    assert resp.status_code == 201
    assert resp.json()["order_index"] == 5
    assert resp.json()["entry_types"] == ["spin-off", "remake"]

    resp = await client.post(f"/api/series/{series['id']}/games", json={"game_id": game2})
    assert resp.status_code == 409
    assert (await client.post(f"/api/series/{series['id']}/games", json={"game_id": game1, "entry_types": ["bogus"]})).status_code == 400
    assert (await client.post(f"/api/series/{series['id']}/games", json={"game_id": game1, "entry_types": []})).status_code == 400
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


async def test_entry_types_multi_tag_and_filter(db_conn, client):
    """A game can be main AND remake; ?entry_type= filters the game rows."""
    user_id = await _login(db_conn, client)
    acct = await db.upsert_account(db_conn, user_id, "steam", "111", {})
    remake = await _seed_game(db_conn, acct, "ff7r", "Final Fantasy VII Remake", earned=5, total=10)
    og = await _seed_game(db_conn, acct, "ff7", "Final Fantasy VII", earned=10, total=10)
    await db_conn.commit()
    series = await _create_series(client, name="FF7")
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": remake, "entry_types": ["main", "remake"]})
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": og, "entry_types": ["main"]})

    body = (await client.get("/api/series/ff7")).json()
    by_name = {g["name"]: g for g in body["games"]}
    assert by_name["Final Fantasy VII Remake"]["entry_types"] == ["main", "remake"]
    assert by_name["Final Fantasy VII"]["entry_types"] == ["main"]
    # header aggregates are series-wide, not filtered
    assert body["game_count"] == 2

    remakes = (await client.get("/api/series/ff7?entry_type=remake")).json()
    assert [g["name"] for g in remakes["games"]] == ["Final Fantasy VII Remake"]
    assert remakes["game_count"] == 2  # header still series-wide

    mains = (await client.get("/api/series/ff7?entry_type=main")).json()
    assert len(mains["games"]) == 2

    collections = (await client.get("/api/series/ff7?entry_type=collection")).json()
    assert collections["games"] == []

    # invalid filter value -> 422 (Query pattern), same as /api/games filters
    assert (await client.get("/api/series/ff7?entry_type=bogus")).status_code == 422


async def test_bulk_add_skips_existing(db_conn, client):
    user_id = await _login(db_conn, client)
    acct = await db.upsert_account(db_conn, user_id, "steam", "111", {})
    g1 = await _seed_game(db_conn, acct, "a", "A")
    g2 = await _seed_game(db_conn, acct, "b", "B")
    g3 = await _seed_game(db_conn, acct, "c", "C")
    await db_conn.commit()
    series = await _create_series(client)
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": g1})  # already a member

    resp = await client.post(
        f"/api/series/{series['id']}/games/bulk",
        json={"game_ids": [g1, g2, g3, g2], "entry_types": ["collection"]},
    )
    assert resp.status_code == 201
    assert resp.json() == {"added": [g2, g3], "skipped": [g1]}

    body = (await client.get("/api/series/persona?entry_type=collection")).json()
    assert sorted(g["name"] for g in body["games"]) == ["B", "C"]
    assert (await client.get("/api/series/persona?entry_type=main")).json()["games"][0]["name"] == "A"

    # validation
    assert (await client.post(f"/api/series/{series['id']}/games/bulk", json={"game_ids": []})).status_code == 400
    assert (await client.post(f"/api/series/{series['id']}/games/bulk", json={"game_ids": [9999]})).status_code == 404
    assert (await client.post("/api/series/9999/games/bulk", json={"game_ids": [g1]})).status_code == 404


async def test_patch_membership_retags_and_cascades_to_same_igdb(db_conn, client):
    user_id = await _login(db_conn, client)
    steam = await db.upsert_account(db_conn, user_id, "steam", "111", {})
    psn = await db.upsert_account(db_conn, user_id, "psn", "222", {})
    await db.upsert_igdb_game(db_conn, 500, "God of War", None)
    g_steam = await _seed_game(db_conn, steam, "gow-steam", "God of War", platform="steam", igdb_id=500)
    g_psn = await _seed_game(db_conn, psn, "gow-psn", "God of War", platform="psn", igdb_id=500)
    await db_conn.commit()
    series = await _create_series(client, name="Sagas")
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": g_steam, "entry_types": ["main"]})
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": g_psn, "entry_types": ["main", "collection"]})

    # retag via the STEAM row: both same-igdb memberships get the new set
    resp = await client.patch(
        f"/api/series/{series['id']}/games/{g_steam}",
        json={"entry_types": ["remake"], "order_index": 7},
    )
    assert resp.status_code == 200
    assert resp.json()["entry_types"] == ["remake"]
    assert resp.json()["order_index"] == 7

    body = (await client.get("/api/series/sagas")).json()
    gow = body["games"][0]
    assert gow["entry_types"] == ["remake"]  # merged view shows the cascaded set
    assert gow["order_index"] == 7

    assert (await client.get("/api/series/sagas?entry_type=main")).json()["games"] == []
    assert len((await client.get("/api/series/sagas?entry_type=remake")).json()["games"]) == 1

    # unknown membership -> 404; bad tags -> 400
    assert (await client.patch(f"/api/series/{series['id']}/games/9999", json={"entry_types": ["main"]})).status_code == 404
    assert (await client.patch(f"/api/series/{series['id']}/games/{g_steam}", json={"entry_types": ["nope"]})).status_code == 400


async def _seed_deck_game(db_conn, account_id: int, app_id: str, name: str, *,
                          earned: int = 0, total: int = 10, platform: str = "steam",
                          psn_console: str | None = None, sgdb_cover_url: str | None = None) -> int:
    """A platform game plus user progress; deck linking happens via the API."""
    game = await db.upsert_platform_game(
        db_conn, platform, app_id, name, None, total, psn_console=psn_console,
    )
    if sgdb_cover_url is not None:
        await db_conn.execute(
            "UPDATE platform_games SET sgdb_cover_url = %s WHERE id = %s",
            (sgdb_cover_url, game),
        )
    await db.upsert_user_game(db_conn, account_id, game, 0, earned, total, _NOW - timedelta(days=1))
    return game


async def _group(db_conn, client, *game_ids: int) -> int:
    resp = await client.post("/api/games/group", params=[("ids", g) for g in game_ids])
    assert resp.status_code == 200, resp.text
    return resp.json()["canonical_game_id"]


async def test_deck_grouped_rows_count_once_and_carry_console_tags(db_conn, client):
    """Rows linked by canonical_game_id (a library deck) merge into one series
    entry, exactly like the same-IGDB merge, and expose per-member console tags."""
    user_id = await _login(db_conn, client)
    steam = await db.upsert_account(db_conn, user_id, "steam", "111", {})
    psn = await db.upsert_account(db_conn, user_id, "psn", "222", {})
    # same deck, NO shared igdb_id — only the deck links them
    g_steam = await _seed_deck_game(db_conn, steam, "h-steam", "Hades", earned=3, total=10)
    g_psn = await _seed_deck_game(
        db_conn, psn, "h-psn", "Hades", earned=6, total=10,
        platform="psn", psn_console="PS5,PS4", sgdb_cover_url="https://img/sgdb/hades.jpg",
    )
    solo = await _seed_game(db_conn, steam, "solo", "Solo Game", earned=1, total=4)
    await db_conn.commit()
    await _group(db_conn, client, g_steam, g_psn)
    series = await _create_series(client, name="Rogues")
    for gid in (g_steam, g_psn, solo):
        assert (await client.post(f"/api/series/{series['id']}/games", json={"game_id": gid})).status_code == 201

    body = (await client.get("/api/series/rogues")).json()
    assert body["game_count"] == 2  # deck counts once
    assert body["total_earned"] == 3 + 6 + 1
    assert body["total_possible"] == 10 + 10 + 4

    hades = next(g for g in body["games"] if g["name"] == "Hades")
    assert hades["platforms"] == ["psn", "steam"]
    assert hades["earned_achievements"] == 9
    assert hades["completion_pct"] == round(9 / 20 * 100, 1)
    # the deck members carry the console tags for the per-console badges
    members = {m["platform"]: m for m in hades["members"]}
    assert set(members) == {"steam", "psn"}
    assert members["psn"]["psn_console"] == "PS5,PS4"
    assert members["psn"]["completion_pct"] == 60.0
    assert members["steam"]["psn_console"] is None
    assert members["psn"]["platform_game_id"] == g_psn
    # rep row is the higher-completion member
    assert hades["platform_game_id"] == g_psn

    # list endpoint agrees on the merge
    listed = (await client.get("/api/series")).json()
    assert listed[0]["game_count"] == 2
    # hero falls back to the first member's SGDB cover when hero_url is NULL
    assert listed[0]["hero_url"] == "https://img/sgdb/hades.jpg"

    # writes cascade across the deck: removing via the steam row removes both
    resp = await client.delete(f"/api/series/{series['id']}/games/{g_steam}")
    assert resp.status_code == 204
    body = (await client.get("/api/series/rogues")).json()
    assert body["game_count"] == 1
    assert [g["name"] for g in body["games"]] == ["Solo Game"]

    # retag via one deck row cascades to both memberships
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": g_steam, "entry_types": ["main"]})
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": g_psn, "entry_types": ["main"]})
    resp = await client.patch(
        f"/api/series/{series['id']}/games/{g_steam}", json={"entry_types": ["collection"]},
    )
    assert resp.status_code == 200
    body = (await client.get("/api/series/rogues?entry_type=collection")).json()
    hades = next(g for g in body["games"] if g["name"] == "Hades")
    assert hades["entry_types"] == ["collection"]


async def test_game_detail_series_links_through_deck(db_conn, client):
    """A membership on one deck row links every row of that deck's game page."""
    user_id = await _login(db_conn, client)
    steam = await db.upsert_account(db_conn, user_id, "steam", "111", {})
    psn = await db.upsert_account(db_conn, user_id, "psn", "222", {})
    g_steam = await _seed_deck_game(db_conn, steam, "h-steam", "Hades")
    g_psn = await _seed_deck_game(db_conn, psn, "h-psn", "Hades", platform="psn", psn_console="PS5")
    await db_conn.commit()
    await _group(db_conn, client, g_steam, g_psn)
    series = await _create_series(client, name="Rogues")
    await client.post(f"/api/series/{series['id']}/games", json={"game_id": g_steam})

    for gid in (g_steam, g_psn):
        body = (await client.get(f"/api/games/{gid}")).json()
        assert body["series"] == [{"id": series["id"], "name": "Rogues", "slug": "rogues"}]


async def test_series_hero_url_crud(db_conn, client):
    """hero_url is admin-settable, validated, and returned by all reads."""
    await _login(db_conn, client)
    series = await _create_series(
        client, name="Persona", hero_url="https://img/sgdb/persona-hero.jpg",
    )
    assert series["hero_url"] == "https://img/sgdb/persona-hero.jpg"

    listed = (await client.get("/api/series")).json()
    assert listed[0]["hero_url"] == "https://img/sgdb/persona-hero.jpg"
    detail = (await client.get("/api/series/persona")).json()
    assert detail["hero_url"] == "https://img/sgdb/persona-hero.jpg"

    resp = await client.patch(f"/api/series/{series['id']}", json={"hero_url": "https://img/sgdb/new.jpg"})
    assert resp.json()["hero_url"] == "https://img/sgdb/new.jpg"
    # clearing works (empty -> NULL)
    resp = await client.patch(f"/api/series/{series['id']}", json={"hero_url": ""})
    assert resp.json()["hero_url"] is None
    # non-http(s) rejected
    assert (await client.patch(f"/api/series/{series['id']}", json={"hero_url": "ftp://x"})).status_code == 400
    assert (await client.post("/api/series", json={"name": "X", "hero_url": "javascript:alert(1)"})).status_code == 400


