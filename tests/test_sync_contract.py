"""Tests for the extended #102 fetch contract (KnownSyncState, maintenance
actions, credential rotation, library removals, gog client ids).

The contract pieces live on Platform (app/platforms/base.py), with the
known-state read side in app/db/repositories/known_state.py and the persist
side in app/db/repositories/sync.py; these tests pin them with a stub
platform so every seam — run_platform_sync maintenance ordering, build_fetch_known's
platform-declared extras, persist_sync_result's dedupe/removal/client-id writes —
is verified against a real database without any HTTP.
"""

import pytest

from app.db import fetch, fetchrow
from app.db.repositories.accounts import (
    get_account,
    upsert_account,
    upsert_linked_account,
)
from app.db.repositories.achievements import upsert_achievement, upsert_user_achievement
from app.db.repositories.games import (
    upsert_platform_game,
    upsert_user_game,
)
from app.db.repositories.known_state import build_fetch_known
from app.db.repositories.sync import persist_sync_result
from app.db.repositories.users import create_user
from app.platforms.base import (
    KnownSyncState,
    Platform,
    ProgressReporter,
    SyncedAchievement,
    SyncedGame,
    SyncResult,
)
from app.sync import run_platform_sync
from tests.conftest import requires_db

pytestmark = requires_db


class _StubPlatform(Platform):
    """Returns a canned SyncResult; maintenance actions set per instance."""
    KEY = "stub"
    LABEL = "Stub"

    def __init__(self, result: SyncResult, maintenance: tuple[str, ...] = ()):
        super().__init__()
        self._result = result
        self.SYNC_MAINTENANCE = maintenance

    async def fetch(self, account, known, progress):
        progress.inc("games_seen")
        return self._result


@pytest.fixture
def stub_platform(monkeypatch):
    """Make the stub resolvable by build_fetch_known.

    build_fetch_known resolves the platform's writer via writer_for
    (app/db/repositories/known_state.py), so an unregistered key is a
    KeyError — deliberately louder than a silent empty state. A stub that runs
    through run_platform_sync has to be in the registry for the duration of
    the test.
    """
    from app.platforms import PLATFORMS

    monkeypatch.setitem(PLATFORMS, "stub", _StubPlatform)


async def _account(db_conn, user_id: int, platform: str = "stub",
                   external_id: str = "sid", credentials: dict | None = None) -> dict:
    account_id = await upsert_account(db_conn, user_id, platform, external_id,
                                      credentials or {})
    return {"id": account_id, "user_id": user_id, "platform": platform,
            "external_id": external_id, "credentials": credentials or {}}


@requires_db
async def test_run_platform_sync_runs_replace_other_accounts_maintenance(db_conn, stub_platform):
    user = await create_user(db_conn, "m1", "x")
    account = await _account(db_conn, user["id"])
    # a stale linked account row from an older keying, plus the current one
    await upsert_linked_account(db_conn, user["id"], "stub", "old-key")
    current_linked = await upsert_linked_account(db_conn, user["id"], "stub", "sid")

    platform = _StubPlatform(SyncResult(games=[]), maintenance=("replace_other_accounts",))
    await run_platform_sync(platform, account, db_conn)

    rows = await fetch(
        db_conn, "SELECT id FROM linked_accounts WHERE user_id = %s AND platform = 'stub'",
        user["id"],
    )
    assert [r["id"] for r in rows] == [current_linked]


@requires_db
async def test_run_platform_sync_runs_legacy_gog_repair_maintenance(
    db_conn, monkeypatch, stub_platform,
):
    from app import sync

    called = []

    async def _spy(conn, linked_id):
        called.append(linked_id)

    monkeypatch.setattr(sync, "repair_legacy_gog_exophase_rows", _spy)

    user = await create_user(db_conn, "m2", "x")
    account = await _account(db_conn, user["id"])

    platform = _StubPlatform(SyncResult(games=[]), maintenance=("repair_legacy_gog_rows",))
    await run_platform_sync(platform, account, db_conn)

    assert called  # ran once with the freshly upserted linked account id


@requires_db
async def test_run_platform_sync_persists_rotated_credentials(db_conn, stub_platform):
    user = await create_user(db_conn, "m3", "x")
    account = await _account(db_conn, user["id"], credentials={"refresh_token": "old"})

    result = SyncResult(
        games=[],
        credentials={"refresh_token": "new", "access_token": "fresh"},
    )
    platform = _StubPlatform(result)
    await run_platform_sync(platform, account, db_conn)

    stored = await get_account(db_conn, account["id"], user["id"])
    assert stored["credentials"] == {"refresh_token": "new", "access_token": "fresh"}


@requires_db
async def test_persist_removes_games_that_left_the_library(db_conn):
    user = await create_user(db_conn, "m4", "x")
    linked_id = await upsert_linked_account(db_conn, user["id"], "stub", "sid")
    gone_pg = await upsert_platform_game(db_conn, "stub", "gone", "Gone Game", None, 0)
    keep_pg = await upsert_platform_game(db_conn, "stub", "keep", "Kept Game", None, 0)
    await upsert_user_game(db_conn, linked_id, gone_pg, 0, 0, 0, None)
    await upsert_user_game(db_conn, linked_id, keep_pg, 0, 0, 0, None)

    result = SyncResult(
        games=[SyncedGame(platform_app_id="keep", name="Kept Game", total_achievements=1)],
        removed_platform_app_ids=["gone"],
    )
    await persist_sync_result(db_conn, "stub", linked_id, result)

    remaining = await fetch(
        db_conn,
        "SELECT pg.platform_app_id FROM user_games ug "
        "JOIN platform_games pg ON pg.id = ug.platform_game_id "
        "WHERE ug.linked_account_id = %s ORDER BY pg.platform_app_id",
        linked_id,
    )
    assert [r["platform_app_id"] for r in remaining] == ["keep"]


@requires_db
async def test_persist_dedupe_collapses_duplicate_achievements(db_conn):
    user = await create_user(db_conn, "m5", "x")
    linked_id = await upsert_linked_account(db_conn, user["id"], "stub", "sid")
    pg_id = await upsert_platform_game(db_conn, "stub", "g1", "Game", None, 2)

    # Pre-dedupe_awards() leftovers: same achievement twice, case-insensitive
    # name twins, one unlocked — dedupe must keep the unlocked row.
    a1 = await upsert_achievement(db_conn, pg_id, "1", "DIY", None, None, None, None)
    a2 = await upsert_achievement(db_conn, pg_id, "2", "Diy", "desc", None, None, None)
    await upsert_user_achievement(db_conn, linked_id, a1, True, None)

    result = SyncResult(games=[SyncedGame(platform_app_id="g1", name="Game", total_achievements=2)])
    await persist_sync_result(db_conn, "stub", linked_id, result, dedupe=True)

    rows = await fetch(
        db_conn,
        "SELECT a.platform_ach_id, ua.unlocked FROM achievements a "
        "LEFT JOIN user_achievements ua ON ua.achievement_id = a.id "
        "WHERE a.platform_game_id = %s",
        pg_id,
    )
    assert [(r["platform_ach_id"], r["unlocked"]) for r in rows] == [("1", True)]


@requires_db
async def test_persist_writes_gog_client_id(db_conn):
    user = await create_user(db_conn, "m6", "x")
    linked_id = await upsert_linked_account(db_conn, user["id"], "stub", "sid")

    result = SyncResult(games=[SyncedGame(
        platform_app_id="123", name="Game", total_achievements=0, gog_client_id="cid-1",
    )])
    await persist_sync_result(db_conn, "stub", linked_id, result)

    row = await fetchrow(
        db_conn, "SELECT gog_client_id FROM platform_games WHERE platform = 'stub'",
    )
    assert row["gog_client_id"] == "cid-1"


@requires_db
async def test_build_fetch_known_fills_platform_extras(db_conn):
    from app.db.repositories.games import upsert_platform_game as _upg

    user = await create_user(db_conn, "m7", "x")
    linked_id = await upsert_linked_account(db_conn, user["id"], "psn", "pid")
    # a PSN game whose stored trophies are placeholder-named -> missing details
    pg_id = await _upg(db_conn, "psn", "NPWR0001", "Placeholder Game", None, 1)
    ach_id = await upsert_achievement(db_conn, pg_id, "1", "Trophy 1", None, None, None, None)
    await upsert_user_achievement(db_conn, linked_id, ach_id, False, None)
    await upsert_user_game(db_conn, linked_id, pg_id, 0, 0, 1, None)
    # gog's catalog is per linked account: own the game on a gog account, and
    # give another gog account a game that must not leak into this snapshot.
    gog_linked_id = await upsert_linked_account(db_conn, user["id"], "gog", "gid")
    gog_pg = await _upg(db_conn, "gog", "77", "GOG Game", None, 0)
    await upsert_user_game(db_conn, gog_linked_id, gog_pg, 0, 0, 0, None)
    other_gog_linked_id = await upsert_linked_account(db_conn, user["id"], "gog", "other-gid")
    other_gog_pg = await _upg(db_conn, "gog", "88", "Other GOG Game", None, 0)
    await upsert_user_game(db_conn, other_gog_linked_id, other_gog_pg, 0, 0, 0, None)
    from app.db.repositories.games import set_gog_client_id
    await set_gog_client_id(db_conn, gog_pg, "gog-cid")

    psn_state = await build_fetch_known(db_conn, "psn", linked_id)
    assert psn_state.psn_games_missing_trophy_details == {"NPWR0001"}
    assert psn_state.earned_counts  # earned-count snapshot loaded too

    gog_state = await build_fetch_known(db_conn, "gog", gog_linked_id)
    assert gog_state.gog_catalog == {
        "77": {"gog_client_id": "gog-cid", "name": "GOG Game", "icon_url": None},
    }

    plain = await build_fetch_known(db_conn, "steam", linked_id)
    # steam declares no extras, so it gets the base class — there is no field
    # for another platform's state to leak into.
    assert type(plain) is KnownSyncState
    assert plain.earned_counts
