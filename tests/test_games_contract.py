"""
DB-backed contract tests for the library routes after their conversion to
response models (issue #96): each served body validates against
app/schemas/games.py and carries exactly the model's keys.

Guide-link scraping is monkeypatched out so no background job hits the
network; the Exophase catalog fetch is stubbed like
tests/test_exophase_catalog_import.py.
"""

from datetime import datetime, timezone

import pytest

from app import auth
from app.db.repositories.accounts import upsert_account
from app.db.repositories.achievements import upsert_achievement, upsert_user_achievement
from app.db.repositories.games import upsert_platform_game, upsert_user_game
from app.db.repositories.users import create_user
from app.schemas.games import (
    AchievementSearchResponse,
    DismissGroupingResponse,
    Game,
    GameAchievement,
    GameDeck,
    GameDetail,
    GamesResponse,
    GroupingSuggestionsResponse,
    GroupResponse,
    ImportExophaseCatalogResponse,
    PsnConsolesResponse,
    RefreshGuideLinksResponse,
    UngroupResponse,
)
from app.platforms import exophase
from tests.conftest import requires_db
from tests.test_game_groups import _group, _setup, client  # noqa: F401

pytestmark = requires_db


async def _seed_library(db_conn, client) -> dict:
    """Logged-in user owning steam+gog copies both named "Halo 3" (so
    grouping suggests them) plus a PSN game tagged PS5,PS4."""
    g = await _setup(db_conn, client)
    await db_conn.execute(
        "UPDATE platform_games SET name = 'Halo 3' WHERE id = ANY(%s)", ([g["steam"], g["gog"]],)
    )
    psn_acc = await upsert_account(db_conn, g["user"]["id"], "psn", "np-1", {})
    psn_game = await upsert_platform_game(db_conn, "psn", "NPWR1", "PSN Halo", None, 5, psn_console="PS5,PS4")
    await upsert_user_game(db_conn, psn_acc, psn_game, 0, 0, 5)
    await db_conn.commit()
    return {**g, "psn_acc": psn_acc, "psn_game": psn_game}


async def test_games_page_body_validates(db_conn, client):
    await _seed_library(db_conn, client)

    resp = await client.get("/api/games")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    GamesResponse.model_validate(body)
    assert set(body) == set(GamesResponse.model_fields)
    assert body["total"] == 3
    # nothing grouped yet: every item is a plain game (issue #176 union)
    assert all(set(row) == set(Game.model_fields) for row in body["games"])
    assert all(row["type"] == "game" and "deck" not in row for row in body["games"])


async def test_grouped_deck_body_validates(db_conn, client):
    g = await _seed_library(db_conn, client)
    ach = await upsert_achievement(db_conn, g["steam"], "a1", "First Blood", None, None, 10, 42.5)
    await upsert_user_achievement(db_conn, g["steam_acc"], ach, True, datetime(2026, 12, 18, 9, 30, tzinfo=timezone.utc))
    await db_conn.commit()

    r = await _group(client, g["steam"], g["gog"])
    assert r.status_code == 200, r.text
    GroupResponse.model_validate(r.json())
    assert set(r.json()) == set(GroupResponse.model_fields)

    resp = await client.get("/api/games")
    body = resp.json()
    GamesResponse.model_validate(body)
    assert body["total"] == 2  # one deck item + the PSN game item
    [deck_item] = [row for row in body["games"] if row["type"] == "deck"]
    assert set(deck_item) == set(GameDeck.model_fields)
    assert deck_item["canonical_game_id"] == GroupResponse.model_validate(r.json()).canonical_game_id
    assert deck_item["progress"] == {"earned": 1, "total": 1, "pct": 100.0}
    assert deck_item["playtime_minutes"] == 15
    assert len(deck_item["members"]) == 2
    # members are plain games: no deck back-reference on them (issue #176)
    assert all(set(m) == set(Game.model_fields) and m["type"] == "game" for m in deck_item["members"])


async def test_game_detail_body_validates(db_conn, client):
    g = await _seed_library(db_conn, client)
    ach = await upsert_achievement(db_conn, g["steam"], "a1", "First Blood", "desc", "https://cdn/a.png", 10, 42.5)
    await upsert_user_achievement(db_conn, g["steam_acc"], ach, True, datetime(2026, 12, 18, 9, 30, tzinfo=timezone.utc))
    await db_conn.commit()

    resp = await client.get(f"/api/games/{g['steam']}")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    GameDetail.model_validate(body)
    assert set(body) == set(GameDetail.model_fields)
    assert body["platform_game_id"] == g["steam"]
    assert body["rarity_summary"] == [{"tier": "Uncommon", "cnt": 1}]
    assert body["total_points"] == 10
    assert body["last_played_at"] is None


async def test_game_achievements_body_validates(db_conn, client, monkeypatch):
    g = await _seed_library(db_conn, client)
    import app.guide_links as guide_links_module

    async def _noop(*_a, **_k):
        return None

    # patch at the source module: the router calls guide_links.<name>, so a
    # shadowed module global in the router can never mask the real call
    monkeypatch.setattr(guide_links_module, "maybe_schedule_guide_refresh", _noop)

    a1 = await upsert_achievement(db_conn, g["steam"], "a1", "First Blood", None, None, 10, 42.5)
    a2 = await upsert_achievement(db_conn, g["steam"], "a2", "Second", None, None, None, None)
    await upsert_user_achievement(db_conn, g["steam_acc"], a1, True, datetime(2026, 12, 18, 9, 30, tzinfo=timezone.utc))
    await db_conn.commit()

    resp = await client.get(f"/api/games/{g['steam']}/achievements")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert isinstance(body, list) and len(body) == 2
    for row in body:
        GameAchievement.model_validate(row)
        assert set(row) == set(GameAchievement.model_fields)
    unlocked = next(r for r in body if r["platform_ach_id"] == "a1")
    locked = next(r for r in body if r["platform_ach_id"] == "a2")
    assert unlocked["unlocked"] is True
    assert unlocked["unlocked_at"] == "2026-12-18T09:30:00Z"
    assert locked["unlocked"] is None  # no user_achievements row -> LEFT JOIN null
    assert locked["unlocked_at"] is None


async def test_achievements_search_body_validates(db_conn, client):
    g = await _seed_library(db_conn, client)
    await upsert_achievement(db_conn, g["steam"], "a1", "First Blood", None, None, 10, 42.5)
    await db_conn.commit()

    resp = await client.get("/api/achievements/search", params={"q": "first"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    AchievementSearchResponse.model_validate(body)
    assert set(body) == set(AchievementSearchResponse.model_fields)
    assert body["total"] == 1
    [row] = body["achievements"]
    assert row["game_name"] == "Halo 3"
    assert row["platform"] == "steam"
    assert row["game_icon_url"] is None


async def test_psn_consoles_body_validates(db_conn, client):
    await _seed_library(db_conn, client)

    resp = await client.get("/api/psn/consoles")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    PsnConsolesResponse.model_validate(body)
    assert body == {"consoles": ["PS4", "PS5"]}


async def test_grouping_suggestions_body_validates(db_conn, client):
    g = await _seed_library(db_conn, client)

    resp = await client.get("/api/games/grouping-suggestions")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    GroupingSuggestionsResponse.model_validate(body)
    assert set(body) == set(GroupingSuggestionsResponse.model_fields)
    assert len(body["suggestions"]) == 1  # the two "Halo 3" entries cluster
    games = body["suggestions"][0]["games"]
    assert {row["platform_game_id"] for row in games} == {g["steam"], g["gog"]}
    for row in games:
        # the wire carries the full suggestion row, not just the TS Pick<>
        assert set(row) == {
            "platform_game_id", "platform", "psn_console", "name", "completion_pct",
            "canonical_game_id", "igdb_id", "igdb_name", "aliases",
        }


async def test_dismiss_and_ungroup_bodies_validate(db_conn, client):
    g = await _seed_library(db_conn, client)

    resp = await client.post(
        "/api/games/grouping-suggestions/dismiss", params=[("ids", g["steam"]), ("ids", g["gog"])]
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    DismissGroupingResponse.model_validate(body)
    assert body == {"dismissed": 1}

    r = await _group(client, g["steam"], g["gog"])
    assert r.status_code == 200, r.text

    resp = await client.post("/api/games/ungroup", params=[("ids", g["steam"]), ("ids", g["gog"])])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    UngroupResponse.model_validate(body)
    assert body == {"ungrouped": 2}


async def test_refresh_guide_links_body_validates(db_conn, client, monkeypatch):
    g = await _seed_library(db_conn, client)
    import app.guide_links as guide_links_module

    async def _fake_refresh(_platform_game_id):
        return None

    monkeypatch.setattr(guide_links_module, "refresh_guide_links", _fake_refresh)

    resp = await client.post(f"/api/games/{g['steam']}/refresh-guide-links")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    RefreshGuideLinksResponse.model_validate(body)
    assert body == {"guide_url": None}


async def test_import_exophase_catalog_body_validates(db_conn, client, monkeypatch):
    admin = await create_user(db_conn, "admin_exo_games", auth.hash_password("password1234"), is_admin=True)
    linked_id = await upsert_account(db_conn, admin["id"], "xbox", "xuid-games", {})
    pg_id = await upsert_platform_game(db_conn, "xbox", "900", "Guitar Hero Hits", None, 50)
    await upsert_user_game(db_conn, linked_id, pg_id, 0, 1, 50)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "admin_exo_games", "password": "password1234"})

    async def fake_awards(self, exo_slug, page_type="achievements"):
        return [{"name": "I Wanna Rock", "description": "d", "icon": "https://cdn/i.png", "points": "15", "rarity_pct": "30.1"}]

    monkeypatch.setattr(exophase.ExophaseService, "fetch_game_page_awards", fake_awards)

    resp = await client.post(f"/api/games/{pg_id}/import-exophase-catalog")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    ImportExophaseCatalogResponse.model_validate(body)
    assert set(body) == set(ImportExophaseCatalogResponse.model_fields)
    assert body == {
        "game_name": "Guitar Hero Hits",
        "exo_slug": "guitar-hero-hits-xbox-360",
        "awards_found": 1,
        "achievements_created": 1,
    }
