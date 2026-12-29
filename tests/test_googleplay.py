"""
Tests for app/platforms/googleplay.py — syncs via Exophase's public
per-player API rather than registering a Google Cloud OAuth client for
Play Games Services' official (but heavier-to-integrate) API. Mirrors
tests/test_ea.py and tests/test_ubisoft.py: DB-free fetch tests mock the
Exophase module helpers, and the last test drives run_platform_sync against
a real database.
"""

import pytest

from app import config
from app.db import fetchrow
from app.db.repositories.accounts import upsert_linked_account
from app.db.repositories.users import create_user
from app.platforms import exophase as exophase_module
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.googleplay import GooglePlayPlatform
from app.sync import run_platform_sync
from tests.conftest import requires_db

_ACCOUNT = {"user_id": 1, "external_id": "googleplay", "credentials": {}}

_GAME = {
    "master_id": 1, "master_playerid": 999, "title": "Mini Metro",
    "total_awards": 3, "earned_awards": 1, "cover": "https://cdn/cover.png",
    "exo_slug": "mini-metro-android", "page_type": "achievements",
}

_AWARDS = [
    {"slug": "1-first-line", "name": "First Line", "description": "d1",
     "icon": "https://cdn/a.png", "points": "10", "rarity_pct": "70.0", "locked": False},
    {"slug": "2-network", "name": "Network", "description": "d2",
     "icon": "https://cdn/b.png", "points": "20", "rarity_pct": "30.0", "locked": True},
    {"slug": "3-planner", "name": "Planner", "description": "d3",
     "icon": "https://cdn/c.png", "points": "30", "rarity_pct": "5.0", "locked": True},
]

_EARNED = {"1-first-line": {"timestamp": 1704067200, "icon": "https://cdn/a-earned.png"}}


def _patch_exophase(monkeypatch, *, games, awards=_AWARDS, earned=_EARNED, calls=None):
    """Patch ExophaseService's fetch methods (the #218 class seam) so fetch()
    tests exercise the real parse/mapping logic without network."""
    calls = {} if calls is None else calls

    async def fake_games(self, client):
        calls["games"] = (self.player_id, self.access_token, self.environment)
        return games

    async def fake_awards(self, exo_slug, page_type="achievements"):
        calls["awards"] = (exo_slug, page_type)
        return awards

    async def fake_earned(self, master_playerid, game_id):
        calls["earned"] = (master_playerid, game_id)
        return earned

    monkeypatch.setattr(exophase_module.ExophaseService, "fetch_environment_games", fake_games)
    monkeypatch.setattr(exophase_module.ExophaseService, "fetch_game_page_awards", fake_awards)
    monkeypatch.setattr(exophase_module.ExophaseService, "fetch_earned", fake_earned)
    return calls


async def test_fetch_maps_android_environment_and_achievements_with_config_credentials(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "cfg-pid")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "cfg-tok")
    calls = _patch_exophase(monkeypatch, games=[_GAME])
    sink = {}

    result = await GooglePlayPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert calls["games"] == ("cfg-pid", "cfg-tok", "android")
    assert calls["awards"] == ("mini-metro-android", "achievements")
    assert calls["earned"] == (999, 1)

    assert len(result.games) == 1
    game = result.games[0]
    assert game.platform_app_id == "mini-metro-android"
    assert game.name == "Mini Metro"
    assert game.icon_url == "https://cdn/cover.png"
    assert game.total_achievements == 3
    assert game.earned == 1

    by_slug = {a.platform_ach_id: a for a in game.achievements}
    assert set(by_slug) == {"1-first-line", "2-network", "3-planner"}
    assert by_slug["1-first-line"].unlocked is True
    assert by_slug["1-first-line"].icon_url == "https://cdn/a-earned.png"
    assert by_slug["1-first-line"].points == 10
    assert by_slug["1-first-line"].rarity_pct == 70.0
    assert by_slug["2-network"].unlocked is False
    assert by_slug["3-planner"].unlocked is False
    assert sink == {"games_seen": 1, "achievements_synced": 3}


async def test_fetch_prefers_account_credentials_over_config(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "cfg-pid")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "cfg-tok")
    calls = _patch_exophase(monkeypatch, games=[])
    account = {**_ACCOUNT, "credentials": {
        "exophase_player_id": "acct-pid", "exophase_access_token": "acct-tok",
    }}

    await GooglePlayPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    assert calls["games"] == ("acct-pid", "acct-tok", "android")


async def test_fetch_skips_unchanged_game_via_known_earned_counts(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "cfg-pid")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "cfg-tok")
    calls = _patch_exophase(monkeypatch, games=[_GAME])
    known = KnownSyncState(earned_counts={
        "mini-metro-android": {"earned": 1, "stored": 3},
    })
    sink = {}

    result = await GooglePlayPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    assert "awards" not in calls and "earned" not in calls
    assert result.games[0].achievements == []
    assert sink == {"games_seen": 1}


async def test_fetch_raises_when_unconfigured(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "")
    with pytest.raises(RuntimeError, match="EXOPHASE_PLAYER_ID"):
        await GooglePlayPlatform().fetch(
            {"external_id": "googleplay", "credentials": {}}, KnownSyncState(), ProgressReporter({}),
        )


@requires_db
async def test_run_platform_sync_upserts_games_and_achievements(monkeypatch, db_conn):
    _patch_exophase(monkeypatch, games=[_GAME])
    user = await create_user(db_conn, "parent", "x")

    account = {
        "user_id": user["id"], "external_id": "googleplay",
        "credentials": {"exophase_player_id": "123", "exophase_access_token": "tok"},
    }
    platform = GooglePlayPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)
    await db_conn.commit()

    linked_id = await upsert_linked_account(db_conn, user["id"], "googleplay", "googleplay")
    row = await fetchrow(
        db_conn,
        "SELECT ug.earned_achievements, ug.total_achievements FROM user_games ug "
        "JOIN platform_games pg ON pg.id = ug.platform_game_id "
        "WHERE ug.linked_account_id = %s AND pg.platform_app_id = %s",
        linked_id, "mini-metro-android",
    )
    assert row["earned_achievements"] == 1
    assert row["total_achievements"] == 3
    assert progress == {"games_seen": 1, "achievements_synced": 3}
