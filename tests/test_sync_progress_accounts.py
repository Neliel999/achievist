"""Sync progress is tracked per account, and served per user.

Two halves of the same bug live here:

* ``_sync_progress["platforms"]`` was keyed by platform name, so on a household
  install with two Steam (or GOG, or Xbox) accounts each sync overwrote the
  previous entry — its status, its counts and its error with it. Entries are
  keyed per account now; the first test is the regression test for that.
* ``GET /api/sync/progress`` served that whole mapping to every signed-in user,
  every account's error string included. It is filtered down to the caller's
  own accounts, admins keeping the install-wide view.

Neither half needs a database: the sync path runs against a stub pool and a
stub platform worker, and the route takes a plain user dict.

The one credential below is a throwaway stub.
"""

from app import sync
from app.routers import ops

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
    of the same household — and its counters go through ``self._progress``, the
    Platform._progress contract ``_sync_one_account`` fills in per account.
    """

    async def sync(self, account, conn):
        if account["external_id"] == _FAILING_EXTERNAL_ID:
            raise RuntimeError(
                "Client error '401 Unauthorized' for url "
                "'https://api.steampowered.com/IPlayerService/GetOwnedGames/v1/"
                f"?key={_STUB_STEAM_KEY}&steamid={_FAILING_EXTERNAL_ID}'"
            )
        self._progress["games_seen"] = 2
        self._progress["achievements_synced"] = 5


def _stub_account_db(monkeypatch) -> list[tuple]:
    """Keep the sync's own bookkeeping off the database."""
    status_calls: list[tuple] = []

    async def fake_start_sync_run(conn, platform, linked_account_id):
        return 7

    async def fake_set_account_status(conn, account_id, status, last_error=None):
        status_calls.append((account_id, status, last_error))

    async def fake_finish_sync_run(conn, run_id, status="ok", detail=None):
        return None

    monkeypatch.setattr(sync, "start_sync_run", fake_start_sync_run)
    monkeypatch.setattr(sync, "set_account_status", fake_set_account_status)
    monkeypatch.setattr(sync, "finish_sync_run", fake_finish_sync_run)
    return status_calls


def _account(account_id: int, external_id: str, credentials: dict | None = None) -> dict:
    return {
        "id": account_id,
        "user_id": 1,
        "platform": "steam",
        "external_id": external_id,
        "credentials": credentials or {},
    }


async def test_two_accounts_on_one_platform_each_keep_their_own_progress(monkeypatch):
    """The second account's failure must not erase the first account's entry."""
    status_calls = _stub_account_db(monkeypatch)
    monkeypatch.setattr(sync, "PLATFORMS", {"steam": _StubSteam})
    monkeypatch.setitem(sync._sync_progress, "accounts", {})

    healthy = _account(11, _HEALTHY_EXTERNAL_ID, {"api_key": "STUBSTEAMKEYHEALTHY0001"})
    failing = _account(12, _FAILING_EXTERNAL_ID, {"api_key": _STUB_STEAM_KEY})

    await sync._sync_one_account(_Pool(), healthy)
    await sync._sync_one_account(_Pool(), failing)

    accounts = sync.sync_progress()["accounts"]
    assert set(accounts) == {"11", "12"}, "one entry per account, not one per platform"

    done = accounts["11"]
    assert done["status"] == "done"
    assert done["games_seen"] == 2
    assert done["achievements_synced"] == 5
    assert done["error"] is None
    assert (done["account_id"], done["platform"], done["user_id"]) == (11, "steam", 1)

    failed = accounts["12"]
    assert failed["status"] == "error"
    assert _STUB_STEAM_KEY not in failed["error"]
    assert "key=<redacted>" in failed["error"]
    assert (failed["account_id"], failed["platform"], failed["user_id"]) == (12, "steam", 1)

    # Both entries survive side by side — that is the fix.
    assert accounts["11"]["status"] == "done"

    # Each account's own status write went to its own account.
    assert [(account_id, status) for account_id, status, _ in status_calls] == [
        (11, "connected"),
        (12, "error"),
    ]


def test_progress_key_falls_back_to_platform_and_external_id():
    """Only an id-less account row needs the fallback key."""
    assert sync._progress_key(_account(7, "stub-ext")) == "7"
    assert sync._progress_key({"platform": "steam", "external_id": "stub-ext"}) == "steam:stub-ext"


_OTHER_USER_ERROR = "stub failure: another household member's account"


def _seed_progress(monkeypatch) -> None:
    monkeypatch.setitem(sync._sync_progress, "running", False)
    monkeypatch.setitem(sync._sync_progress, "started_at", "2026-01-02T03:04:05+00:00")
    monkeypatch.setitem(
        sync._sync_progress,
        "accounts",
        {
            "11": {
                "account_id": 11,
                "platform": "steam",
                "user_id": 1,
                "status": "done",
                "games_seen": 2,
                "achievements_synced": 5,
                "error": None,
            },
            "12": {
                "account_id": 12,
                "platform": "gog",
                "user_id": 1,
                "status": "error",
                "games_seen": 0,
                "achievements_synced": 0,
                "error": "stub failure: my own account",
            },
            "21": {
                "account_id": 21,
                "platform": "steam",
                "user_id": 2,
                "status": "error",
                "games_seen": 0,
                "achievements_synced": 0,
                "error": _OTHER_USER_ERROR,
            },
        },
    )


async def test_progress_route_hides_another_users_accounts_and_errors(monkeypatch):
    _seed_progress(monkeypatch)

    body = await ops.sync_progress(user={"id": 1, "is_admin": False})

    assert set(body["accounts"]) == {"11", "12"}
    assert body["accounts"]["12"]["error"] == "stub failure: my own account"
    assert _OTHER_USER_ERROR not in str(body)
    assert "21" not in body["accounts"]
    # The run itself is install-wide, so its state stays global.
    assert body["running"] is False
    assert body["started_at"] == "2026-01-02T03:04:05+00:00"


async def test_progress_route_shows_every_account_to_an_admin(monkeypatch):
    """The admin owns the install-wide view, other members' errors included."""
    _seed_progress(monkeypatch)

    body = await ops.sync_progress(user={"id": 1, "is_admin": True})

    assert set(body["accounts"]) == {"11", "12", "21"}
    assert body["accounts"]["21"]["error"] == _OTHER_USER_ERROR
