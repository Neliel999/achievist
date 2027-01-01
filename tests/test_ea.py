"""
Tests for app/platforms/ea.py — EA App achievement sync via Exophase's public
per-player API (Exophase has already reverse-engineered EA/Origin achievement
data; EA's own unofficial GraphQL API was a dead end — see the comments in
app/platforms/ea.py for why).

DB-free fetch tests mock the Exophase module helpers directly rather than
hitting real network; the last test exercises run_platform_sync against a
real database, including EA's SYNC_MAINTENANCE actions.
"""

from datetime import datetime

import pytest

from app import config
from app.db import fetch, fetchrow
from app.db.repositories.accounts import upsert_linked_account
from app.db.repositories.achievements import upsert_achievement
from app.db.repositories.games import upsert_platform_game
from app.db.repositories.users import create_user
from app.platforms import exophase as exophase_module
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.ea import EAPlatform
from app.sync import run_platform_sync
from tests.conftest import requires_db

_ACCOUNT = {"user_id": 1, "external_id": "ea", "credentials": {}}

_GAME = {
    "master_id": 1, "master_playerid": 999, "title": "Battlefield X",
    "total_awards": 2, "earned_awards": 1, "cover": "https://cdn/cover.png",
    "exo_slug": "battlefield-x-origin", "page_type": "achievements",
}

_AWARDS = [
    {"slug": "first-blood", "name": "First Blood", "description": "Get a kill",
     "icon": "https://cdn/first-blood.png", "points": "10", "rarity_pct": "45.5", "locked": False},
    {"slug": "ace", "name": "Ace", "description": "Win a round",
     "icon": "https://cdn/ace.png", "points": "20", "rarity_pct": "5.0", "locked": True},
]

_EARNED = {"first-blood": {"timestamp": 1704067200, "icon": "https://cdn/first-blood-earned.png"}}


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


async def test_fetch_maps_games_and_achievements_with_config_credentials(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "cfg-pid")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "cfg-tok")
    calls = _patch_exophase(monkeypatch, games=[_GAME])
    sink = {}

    result = await EAPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert calls["games"] == ("cfg-pid", "cfg-tok", "origin")
    assert calls["awards"] == ("battlefield-x-origin", "achievements")
    assert calls["earned"] == (999, 1)

    assert len(result.games) == 1
    game = result.games[0]
    assert game.platform_app_id == "battlefield-x-origin"
    assert game.name == "Battlefield X"
    assert game.icon_url == "https://cdn/cover.png"
    assert game.total_achievements == 2
    assert game.earned == 1

    by_slug = {a.platform_ach_id: a for a in game.achievements}
    assert set(by_slug) == {"first-blood", "ace"}
    first = by_slug["first-blood"]
    assert first.name == "First Blood"
    assert first.description == "Get a kill"
    assert first.icon_url == "https://cdn/first-blood-earned.png"  # earned icon wins
    assert first.points == 10
    assert first.rarity_pct == 45.5
    assert first.unlocked is True
    assert first.unlocked_at == datetime.fromtimestamp(1704067200)
    ace = by_slug["ace"]
    assert ace.name == "Ace"
    assert ace.description == "Win a round"
    assert ace.icon_url == "https://cdn/ace.png"
    assert ace.points == 20
    assert ace.rarity_pct == 5.0
    assert ace.unlocked is False
    assert ace.unlocked_at is None

    assert sink == {"games_seen": 1, "achievements_synced": 2}


async def test_fetch_prefers_account_credentials_over_config(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "cfg-pid")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "cfg-tok")
    calls = _patch_exophase(monkeypatch, games=[])
    account = {**_ACCOUNT, "credentials": {
        "exophase_player_id": "acct-pid", "exophase_access_token": "acct-tok",
    }}

    result = await EAPlatform().fetch(account, KnownSyncState(), ProgressReporter({}))

    assert calls["games"] == ("acct-pid", "acct-tok", "origin")
    assert result.games == []


async def test_fetch_skips_unchanged_game_via_known_earned_counts(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "cfg-pid")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "cfg-tok")
    calls = _patch_exophase(monkeypatch, games=[_GAME])
    known = KnownSyncState(earned_counts={
        "battlefield-x-origin": {"earned": 1, "stored": 2},
    })
    sink = {}

    result = await EAPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    assert "awards" not in calls and "earned" not in calls
    assert len(result.games) == 1
    game = result.games[0]
    assert game.earned == 1
    assert game.total_achievements == 2
    assert game.achievements == []  # empty = leave stored achievements alone
    assert sink == {"games_seen": 1}


async def test_fetch_refetches_when_earned_changed_since_known(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "cfg-pid")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "cfg-tok")
    calls = _patch_exophase(monkeypatch, games=[_GAME])
    known = KnownSyncState(earned_counts={
        "battlefield-x-origin": {"earned": 0, "stored": 2},
    })
    sink = {}

    result = await EAPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    assert calls["awards"] == ("battlefield-x-origin", "achievements")
    assert len(result.games[0].achievements) == 2
    assert sink == {"games_seen": 1, "achievements_synced": 2}


async def test_fetch_skips_games_with_no_awards(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "cfg-pid")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "cfg-tok")
    calls = _patch_exophase(monkeypatch, games=[{**_GAME, "total_awards": 0}])
    sink = {}

    result = await EAPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert result.games == []
    assert "awards" not in calls and "earned" not in calls
    assert sink == {}


async def test_fetch_raises_when_unconfigured(monkeypatch):
    monkeypatch.setattr(config, "EXOPHASE_PLAYER_ID", "")
    monkeypatch.setattr(config, "EXOPHASE_ACCESS_TOKEN", "")
    with pytest.raises(RuntimeError, match="EXOPHASE_PLAYER_ID"):
        await EAPlatform().fetch(
            {"external_id": "ea", "credentials": {}}, KnownSyncState(), ProgressReporter({}),
        )


@requires_db
async def test_run_platform_sync_persists_rows_and_runs_maintenance(monkeypatch, db_conn):
    _patch_exophase(monkeypatch, games=[_GAME])
    user = await create_user(db_conn, "parent", "x")

    # Stale linked account from an older keying — replace_other_accounts
    # must remove it.
    await upsert_linked_account(db_conn, user["id"], "ea", "legacy-ea")
    # Pre-dedupe_awards() leftovers for this game — dedupe_achievements must
    # collapse them even though the fetched game re-upserts its own rows.
    pg_id = await upsert_platform_game(
        db_conn, "ea", "battlefield-x-origin", "Battlefield X", None, 2,
    )
    await upsert_achievement(
        db_conn, pg_id, "108-backseat-mechanic", "Backseat Mechanic",
        "You helped fix the bike.", None, 10, 83.42,
    )
    await upsert_achievement(
        db_conn, pg_id, "230-backseat-mechanic", "Backseat Mechanic",
        "You helped fix the bike.", None, 10, 83.42,
    )

    account = {
        "user_id": user["id"], "external_id": "ea",
        "credentials": {"exophase_player_id": "123", "exophase_access_token": "tok"},
    }
    platform = EAPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetch(
        db_conn,
        "SELECT id, external_id FROM linked_accounts WHERE user_id = %s AND platform = 'ea'",
        user["id"],
    )
    assert [r["external_id"] for r in linked] == ["ea"]
    linked_id = linked[0]["id"]

    ug = await fetchrow(
        db_conn,
        "SELECT earned_achievements, total_achievements FROM user_games "
        "WHERE linked_account_id = %s AND platform_game_id = %s",
        linked_id, pg_id,
    )
    assert (ug["earned_achievements"], ug["total_achievements"]) == (1, 2)

    rows = await fetch(
        db_conn,
        "SELECT a.platform_ach_id, ua.unlocked FROM achievements a "
        "LEFT JOIN user_achievements ua ON ua.achievement_id = a.id "
        "AND ua.linked_account_id = %s "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        linked_id, pg_id,
    )
    # The duplicate Backseat Mechanic rows collapsed to the lowest-id copy.
    assert [(r["platform_ach_id"], r["unlocked"]) for r in rows] == [
        ("108-backseat-mechanic", None),
        ("ace", False),
        ("first-blood", True),
    ]
    assert progress == {"games_seen": 1, "achievements_synced": 2}
