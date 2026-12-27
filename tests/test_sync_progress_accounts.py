"""Sync progress is tracked per account, and served per user.

Two halves of the same bug live here:

* ``_sync_progress["platforms"]`` was keyed by platform name, so on a household
  install with two Steam (or GOG, or Xbox) accounts each sync overwrote the
  previous entry — its status, its counts and its error with it. Entries are
  keyed per account now; the first test is the regression test for that.
* ``GET /api/sync/progress`` served that whole mapping to every signed-in user,
  every account's error string included. It is filtered down to the caller's
  own accounts, admins keeping the install-wide view. An entry with no
  ``user_id`` belongs to nobody, so a non-admin never sees it.

Entries also carry the account's ``display_name``, which is what lets the UI
tell two accounts on the same platform apart.

Neither half needs a database: the sync path runs against a stub pool and a
stub platform worker, and the route takes a plain user dict.

The one credential below is a throwaway stub.
"""

from app import sync
from app.platforms.base import KnownSyncState, SyncResult
from app.routers import ops
from app.sync import SyncService

# Stub only: it exists to prove an error message cannot carry it into the feed.
_STUB_STEAM_KEY = "STUBSTEAMKEY0123456789"

_HEALTHY_EXTERNAL_ID = "76561198000000001"
_FAILING_EXTERNAL_ID = "76561198000000002"


class _Pool:
    """A pool whose connections commit/rollback to nothing."""

    def connection(self):
        class _Ctx:
            async def __aenter__(self):
                return object()

            async def __aexit__(self, *exc_info):
                return False

        return _Ctx()


class _StubSteam:
    """One platform, two accounts: the second one's key is revoked.

    Realistic shape for the bug — the same platform class syncing two accounts
    of the same household — and its counters go through the ProgressReporter
    run_platform_sync hands fetch() per account.
    """

    KEY = "steam"
    SYNC_MAINTENANCE = ()

    async def external_id_for(self, account):
        return account["external_id"]

    async def fetch(self, account, known, progress):
        if account["external_id"] == _FAILING_EXTERNAL_ID:
            raise RuntimeError(
                "Client error '401 Unauthorized' for url "
                "'https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
                f"?key={_STUB_STEAM_KEY}&steamid={_FAILING_EXTERNAL_ID}'"
            )
        progress.inc("games_seen", 2)
        progress.inc("achievements_synced", 5)
        return SyncResult(games=[])


def _stub_account_db(monkeypatch) -> list[tuple]:
    """Keep the sync's own bookkeeping off the database."""
    status_calls: list[tuple] = []

    async def fake_start_sync_run(conn, platform, linked_account_id):
        return 7

    async def fake_set_account_status(conn, account_id, status, last_error=None):
        status_calls.append((account_id, status, last_error))

    async def fake_finish_sync_run(conn, run_id, status="ok", detail=None):
        return None

    async def fake_upsert_linked_account(conn, user_id, platform, external_id):
        return 1

    async def fake_build_fetch_known(conn, platform, linked_account_id):
        return KnownSyncState()

    async def fake_persist_sync_result(conn, platform, linked_account_id, result, *, dedupe=False):
        return None

    async def fake_set_account_credentials(conn, account_id, credentials):
        return None

    async def fake_delete_other_accounts_for_platform(conn, user_id, platform, keep_external_id):
        return None

    async def fake_repair_legacy_gog_exophase_rows(conn, linked_account_id):
        return None

    monkeypatch.setattr(sync, "start_sync_run", fake_start_sync_run)
    monkeypatch.setattr(sync, "set_account_status", fake_set_account_status)
    monkeypatch.setattr(sync, "finish_sync_run", fake_finish_sync_run)
    monkeypatch.setattr(sync, "upsert_linked_account", fake_upsert_linked_account)
    monkeypatch.setattr(sync, "build_fetch_known", fake_build_fetch_known)
    monkeypatch.setattr(sync, "persist_sync_result", fake_persist_sync_result)
    monkeypatch.setattr(sync, "set_account_credentials", fake_set_account_credentials)
    monkeypatch.setattr(sync, "delete_other_accounts_for_platform", fake_delete_other_accounts_for_platform)
    monkeypatch.setattr(sync, "repair_legacy_gog_exophase_rows", fake_repair_legacy_gog_exophase_rows)
    return status_calls


def _account(
    account_id: int,
    external_id: str,
    credentials: dict | None = None,
    display_name: str | None = None,
) -> dict:
    return {
        "id": account_id,
        "user_id": 1,
        "platform": "steam",
        "external_id": external_id,
        "display_name": display_name,
        "credentials": credentials or {},
    }


async def test_two_accounts_on_one_platform_each_keep_their_own_progress(monkeypatch):
    """The second account's failure must not erase the first account's entry."""
    status_calls = _stub_account_db(monkeypatch)
    monkeypatch.setattr(sync, "PLATFORMS", {"steam": _StubSteam})
    service = SyncService()

    healthy = _account(
        11, _HEALTHY_EXTERNAL_ID, {"api_key": "STUBSTEAMKEYHEALTHY0001"}, display_name="dad"
    )
    failing = _account(12, _FAILING_EXTERNAL_ID, {"api_key": _STUB_STEAM_KEY})

    await service.sync_one_account(_Pool(), healthy)
    await service.sync_one_account(_Pool(), failing)

    accounts = service.progress_for({"id": 1, "is_admin": True})["accounts"]
    assert set(accounts) == {"11", "12"}, "one entry per account, not one per platform"

    done = accounts["11"]
    assert done["status"] == "done"
    assert done["games_seen"] == 2
    assert done["achievements_synced"] == 5
    assert done["error"] is None
    assert (
        done["account_id"], done["platform"], done["display_name"], done["user_id"]
    ) == (11, "steam", "dad", 1)

    failed = accounts["12"]
    assert failed["status"] == "error"
    assert _STUB_STEAM_KEY not in failed["error"]
    assert "key=<redacted>" in failed["error"]
    # An account with no display name carries None, so the UI falls back to
    # the bare platform label.
    assert (
        failed["account_id"], failed["platform"], failed["display_name"], failed["user_id"]
    ) == (12, "steam", None, 1)

    # Both entries survive side by side — that is the fix.
    assert accounts["11"]["status"] == "done"

    # Each account's own status write went to its own account.
    assert [(account_id, status) for account_id, status, _ in status_calls] == [
        (11, "connected"),
        (12, "error"),
    ]


def test_progress_key_falls_back_to_platform_and_external_id():
    """Only an id-less account row needs the fallback key."""
    assert SyncService.progress_key(_account(7, "stub-ext")) == "7"
    assert SyncService.progress_key({"platform": "steam", "external_id": "stub-ext"}) == "steam:stub-ext"


_OTHER_USER_ERROR = "stub failure: another household member's account"
_UNOWNED_ERROR = "stub failure: an account with no owner"


def _entry(
    account_id: int,
    platform: str,
    user_id: int | None,
    *,
    display_name: str | None = None,
    status: str = "done",
    games_seen: int = 0,
    achievements_synced: int = 0,
    error: str | None = None,
) -> dict:
    """One progress entry in the shape SyncService.sync_one_account writes."""
    return {
        "account_id": account_id,
        "platform": platform,
        "display_name": display_name,
        "user_id": user_id,
        "status": status,
        "games_seen": games_seen,
        "achievements_synced": achievements_synced,
        "error": error,
    }


def _seed_progress(service: SyncService) -> None:
    service._progress["running"] = False
    service._progress["started_at"] = "2026-01-02T03:04:05+00:00"
    service._progress["accounts"] = {
            "11": _entry(11, "steam", 1, display_name="dad", games_seen=2, achievements_synced=5),
            "12": _entry(12, "gog", 1, status="error", error="stub failure: my own account"),
            # Another household member's account, error string and all.
            "21": _entry(21, "steam", 2, display_name="roomie", status="error", error=_OTHER_USER_ERROR),
            # No owner at all (a pre-multi-user row, say): nobody's account, so
            # a non-admin must not see it either — fail closed.
            "31": _entry(31, "xbox", None, status="error", error=_UNOWNED_ERROR),
    }


async def test_progress_route_hides_another_users_accounts_and_errors():
    service = SyncService()
    _seed_progress(service)

    body = await ops.sync_progress(user={"id": 1, "is_admin": False}, sync_service=service)

    assert set(body["accounts"]) == {"11", "12"}
    assert body["accounts"]["11"]["display_name"] == "dad"
    assert body["accounts"]["12"]["error"] == "stub failure: my own account"
    # Neither the other member's account nor the unowned one is served.
    assert "21" not in body["accounts"]
    assert "31" not in body["accounts"]
    assert _OTHER_USER_ERROR not in str(body)
    assert _UNOWNED_ERROR not in str(body)
    assert "roomie" not in str(body)
    # The run itself is install-wide, so its state stays global.
    assert body["running"] is False
    assert body["started_at"] == "2026-01-02T03:04:05+00:00"


async def test_progress_route_shows_every_account_to_an_admin():
    """The admin owns the install-wide view, other members' errors included."""
    service = SyncService()
    _seed_progress(service)

    body = await ops.sync_progress(user={"id": 1, "is_admin": True}, sync_service=service)

    assert set(body["accounts"]) == {"11", "12", "21", "31"}
    assert body["accounts"]["21"]["display_name"] == "roomie"
    assert body["accounts"]["21"]["error"] == _OTHER_USER_ERROR
    assert body["accounts"]["31"]["user_id"] is None
    assert body["accounts"]["31"]["error"] == _UNOWNED_ERROR
