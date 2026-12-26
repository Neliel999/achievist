"""
Unit tests for the accounts service — no HTTP, no database.

connect_account resolves the platform and credentials from the payload and
persists the linked account through the app.db modules; sync_account, the
Xbox dedupe loops and psn_service_ticket own the remaining account handlers'
logic. These tests monkeypatch a fake pool into the service module plus canned
DB functions at their definition site, and stub jobs.spawn / the PSN auth
module. They complement the DB-backed contract tests
(tests/test_accounts_contract.py), which exercise the endpoints end to end.
"""

import pytest

from app import jobs
from app.db.queries import admin as admin_db
from app.db.repositories import accounts as accounts_db
from app.db.repositories import admin as admin_repo
from app.platforms import psn_auth
from app.services import ServiceError
from app.services import accounts as accounts_service


class _FakeConn:
    """Stand-in connection: the patched query functions never touch it."""


class _FakePool:
    def connection(self):
        class _CM:
            async def __aenter__(self):
                return _FakeConn()

            async def __aexit__(self, *exc):
                return False

        return _CM()


_USER = {"id": 1}


class _FakeSyncService:
    """Stand-in for app.sync.SyncService: records run() calls, toggles is_running()."""

    def __init__(self, running: bool = False):
        self.running = running
        self.run_calls: list[dict] = []

    def is_running(self) -> bool:
        return self.running

    def run(self, **kwargs):
        self.run_calls.append(kwargs)
        return ("run", kwargs)


@pytest.fixture
def accounts_pool(monkeypatch):
    async def _get_pool():
        return _FakePool()

    monkeypatch.setattr(accounts_service, "get_pool", _get_pool)


def returning(value):
    """An async callable that ignores its arguments and returns `value`."""
    async def _coro(*_a, **_k):
        return value

    return _coro


async def test_connect_account_merges_credentials_and_persists(accounts_pool, monkeypatch):
    events = []

    async def fake_get(conn, user_id, platform, external_id):
        events.append(("get", user_id, platform, external_id))
        return {"id": 9, "credentials": {"api_key": "old-key", "kept": "yes"}}

    async def fake_delete(conn, user_id, platform, external_id):
        events.append(("delete", user_id, platform, external_id))

    async def fake_upsert(conn, user_id, platform, external_id, credentials):
        events.append(("upsert", user_id, platform, external_id, credentials))
        return 7

    monkeypatch.setattr(accounts_db, "get_account_by_key", fake_get)
    monkeypatch.setattr(accounts_db, "delete_other_accounts_for_platform", fake_delete)
    monkeypatch.setattr(accounts_db, "upsert_account", fake_upsert)

    result = await accounts_service.connect_account(
        {
            "platform": "steam",
            "external_id": "7656119",
            "credentials": {"api_key": "••••••", "extra": "new", "blank": "  "},
        },
        _USER,
    )

    assert result == {"id": 7, "status": "connected"}
    # masked/blank values are dropped so the existing secret survives; edits
    # merge with stored credentials, and the DB calls happen in this order.
    assert events == [
        ("get", 1, "steam", "7656119"),
        ("delete", 1, "steam", "7656119"),
        ("upsert", 1, "steam", "7656119", {"api_key": "old-key", "kept": "yes", "extra": "new"}),
    ]


@pytest.mark.parametrize(
    "payload, platform",
    [
        ({"platform": "nope"}, "nope"),
        ({}, ""),
    ],
)
async def test_connect_account_unknown_platform(payload, platform):
    with pytest.raises(ServiceError) as err:
        await accounts_service.connect_account(payload, _USER)
    assert err.value.status_code == 400
    assert err.value.detail == f"Unknown platform '{platform}'"


async def test_connect_account_missing_external_id():
    with pytest.raises(ServiceError) as err:
        await accounts_service.connect_account(
            {"platform": "steam", "credentials": {"api_key": "k"}}, _USER,
        )
    assert err.value.status_code == 400
    assert err.value.detail == "external_id is required for this platform"


async def test_connect_account_missing_required_field(accounts_pool, monkeypatch):
    events = []
    monkeypatch.setattr(accounts_db, "get_account_by_key", returning(None))

    async def fake_delete(conn, *args):
        events.append("delete")

    async def fake_upsert(conn, *args):
        events.append("upsert")

    monkeypatch.setattr(accounts_db, "delete_other_accounts_for_platform", fake_delete)
    monkeypatch.setattr(accounts_db, "upsert_account", fake_upsert)

    with pytest.raises(ServiceError) as err:
        await accounts_service.connect_account(
            {"platform": "steam", "external_id": "7656119", "credentials": {}}, _USER,
        )
    assert err.value.status_code == 400
    assert err.value.detail == "Missing required field: API Key"
    assert events == []


@pytest.mark.parametrize(
    "payload, external_id",
    [
        ({"platform": "guildwars2", "credentials": {"api_key": "gw2-key"}}, "gw2"),
        (
            {"platform": "steam", "credentials": {"external_id": "123", "api_key": "k"}},
            "123",
        ),
        (
            {"platform": "retroachievements", "credentials": {"username": "alice", "api_key": "ra-key"}},
            "alice",
        ),
    ],
)
async def test_connect_account_resolves_external_id(
    accounts_pool, monkeypatch, payload, external_id,
):
    upserted = []

    async def fake_upsert(conn, user_id, platform, resolved_id, credentials):
        upserted.append((platform, resolved_id, credentials))
        return 1

    monkeypatch.setattr(accounts_db, "get_account_by_key", returning(None))
    monkeypatch.setattr(accounts_db, "delete_other_accounts_for_platform", returning(None))
    monkeypatch.setattr(accounts_db, "upsert_account", fake_upsert)

    result = await accounts_service.connect_account(payload, _USER)

    assert result == {"id": 1, "status": "connected"}
    assert len(upserted) == 1
    platform, resolved_id, credentials = upserted[0]
    assert platform == payload["platform"]
    assert resolved_id == external_id
    assert "external_id" not in credentials
    assert credentials == {
        k: v for k, v in (payload.get("credentials") or {}).items()
        if isinstance(v, str) and v.strip() and k != "external_id"
    }


# ── sync_account ────────────────────────────────────────────────────────────

async def test_sync_account_rejects_when_sync_running(monkeypatch):
    service = _FakeSyncService(running=True)
    spawned = []

    async def boom():
        raise AssertionError("pool should not be opened when a sync is already running")

    monkeypatch.setattr(accounts_service, "get_pool", boom)
    monkeypatch.setattr(jobs, "spawn", lambda *a, **k: spawned.append((a, k)))

    with pytest.raises(ServiceError) as err:
        await accounts_service.sync_account(service, 5, 1)

    assert (err.value.status_code, err.value.detail) == (409, "Sync already in progress")
    assert service.run_calls == []
    assert spawned == []


async def test_sync_account_missing_account_is_404(accounts_pool, monkeypatch):
    service = _FakeSyncService()
    seen, spawned = [], []

    async def fake_get(conn, account_id, user_id):
        seen.append((account_id, user_id))
        return None

    def fake_spawn(coro, name=None):
        spawned.append((coro, name))

    monkeypatch.setattr(accounts_db, "get_account", fake_get)
    monkeypatch.setattr(jobs, "spawn", fake_spawn)

    with pytest.raises(ServiceError) as err:
        await accounts_service.sync_account(service, 5, 1)

    assert (err.value.status_code, err.value.detail) == (404, "Account not found")
    assert seen == [(5, 1)]
    assert service.run_calls == []
    assert spawned == []


async def test_sync_account_spawns_background_sync(accounts_pool, monkeypatch):
    service = _FakeSyncService()
    seen, spawned = [], []

    async def fake_get(conn, account_id, user_id):
        seen.append((account_id, user_id))
        return {"id": account_id, "platform": "steam", "external_id": "7656119"}

    def fake_spawn(coro, name=None):
        spawned.append((coro, name))

    monkeypatch.setattr(accounts_db, "get_account", fake_get)
    monkeypatch.setattr(jobs, "spawn", fake_spawn)

    result = await accounts_service.sync_account(service, 5, 1)

    assert result == {"status": "started"}
    assert seen == [(5, 1)]
    assert service.run_calls == [{"account_id": 5}]
    assert spawned == [(("run", {"account_id": 5}), "sync:account")]


# ── xbox_dedup ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "rows, kept",
    [
        ([], None),
        ([{"id": 3, "external_id": "111", "games": 4}], "111"),
    ],
)
async def test_xbox_dedup_no_duplicates_returns_early(accounts_pool, monkeypatch, rows, kept):
    listed, deleted = [], []

    async def fake_list(conn, user_id):
        listed.append(user_id)
        return rows

    async def fake_delete(conn, account_id, user_id):
        deleted.append((account_id, user_id))

    monkeypatch.setattr(admin_db, "list_xbox_accounts_by_game_count", fake_list)
    monkeypatch.setattr(accounts_db, "delete_account", fake_delete)

    result = await accounts_service.xbox_dedup(1)

    assert result == {"status": "ok", "removed": 0, "kept": kept}
    assert listed == [1]
    assert deleted == []


async def test_xbox_dedup_merges_keeping_largest_and_deletes_rest(accounts_pool, monkeypatch):
    events = []

    async def fake_list(conn, user_id):
        events.append(("list", user_id))
        return [
            {"id": 3, "external_id": "keep", "games": 9},
            {"id": 1, "external_id": "old", "games": 2},
            {"id": 2, "external_id": "older", "games": 0},
        ]

    async def fake_delete(conn, account_id, user_id):
        events.append(("delete", account_id, user_id))

    monkeypatch.setattr(admin_db, "list_xbox_accounts_by_game_count", fake_list)
    monkeypatch.setattr(accounts_db, "delete_account", fake_delete)

    result = await accounts_service.xbox_dedup(1)

    assert result == {"status": "ok", "kept": "keep", "kept_games": 9, "removed": ["old", "older"]}
    assert events == [("list", 1), ("delete", 1, 1), ("delete", 2, 1)]


# ── xbox_dedup_games ────────────────────────────────────────────────────────

async def test_xbox_dedup_games_merges_each_group_and_deletes_dupes(accounts_pool, monkeypatch):
    events = []
    groups = [
        {"key": "halo", "ids": [11, 12], "names": ["Halo", "Halo"]},
        {"key": "fable", "ids": [21, 22, 23], "names": ["Fable", "Fable", "Fable"]},
        {"key": "odd", "ids": [31, 32], "names": ["Odd", "Odd"]},
    ]
    rows_by_ids = {
        (11, 12): [
            {"id": 12, "earned": 7, "total": 10},
            {"id": 11, "earned": 2, "total": 10},
        ],
        (21, 22, 23): [
            {"id": 23, "earned": 5, "total": 5},
            {"id": 21, "earned": 4, "total": 5},
            {"id": 22, "earned": 1, "total": 5},
        ],
        (31, 32): [
            {"id": 32, "earned": 0, "total": 0},
        ],
    }

    async def fake_groups(conn):
        events.append(("groups",))
        return groups

    async def fake_rows(conn, ids):
        events.append(("rows", tuple(ids)))
        return rows_by_ids[tuple(ids)]

    async def fake_delete(conn, ids):
        events.append(("delete", list(ids)))

    monkeypatch.setattr(admin_db, "list_duplicate_xbox_game_groups", fake_groups)
    monkeypatch.setattr(admin_db, "list_duplicate_xbox_game_rows", fake_rows)
    monkeypatch.setattr(admin_repo, "delete_platform_games", fake_delete)

    result = await accounts_service.xbox_dedup_games()

    assert result == {
        "status": "ok",
        "merged": [
            {"name": "Halo", "kept": 12, "removed": [11]},
            {"name": "Fable", "kept": 23, "removed": [21, 22]},
            {"name": "Odd", "kept": 32, "removed": []},
        ],
    }
    # rows for each group are read before its delete; a group with nothing to
    # remove skips delete_platform_games entirely
    assert events == [
        ("groups",),
        ("rows", (11, 12)),
        ("delete", [11]),
        ("rows", (21, 22, 23)),
        ("delete", [21, 22]),
        ("rows", (31, 32)),
    ]


# ── psn_service_ticket ──────────────────────────────────────────────────────

@pytest.mark.parametrize("npsso", ["", "   ", None])
async def test_psn_service_ticket_requires_npsso(npsso):
    with pytest.raises(ServiceError) as err:
        await accounts_service.psn_service_ticket(npsso)

    assert (err.value.status_code, err.value.detail) == (400, "npsso is required")


async def test_psn_service_ticket_exchange_failure_is_400(monkeypatch):
    async def fake_exchange(npsso):
        raise RuntimeError("npsso rejected")

    monkeypatch.setattr(psn_auth, "exchange_npsso", fake_exchange)

    with pytest.raises(ServiceError) as err:
        await accounts_service.psn_service_ticket("a" * 64)

    assert (err.value.status_code, err.value.detail) == (400, "npsso rejected")


async def test_psn_service_ticket_exchanges_stripped_npsso(monkeypatch):
    seen = []

    async def fake_exchange(npsso):
        seen.append(npsso)

    monkeypatch.setattr(psn_auth, "exchange_npsso", fake_exchange)

    result = await accounts_service.psn_service_ticket("  " + "a" * 64 + "  ")

    assert seen == ["a" * 64]
    assert result == {
        "status": "ok",
        "message": "PlayStation session saved. You can now add accounts by Online ID.",
    }


# ── disconnect_account ───────────────────────────────────────────────────────

async def test_disconnect_account_unknown_is_404(monkeypatch):
    async def _get_pool():
        return _FakePool()

    monkeypatch.setattr(accounts_service, "get_pool", _get_pool)
    monkeypatch.setattr(accounts_db, "get_account", returning(None))
    deleted = []

    async def fake_delete(*args):
        deleted.append(args)

    monkeypatch.setattr(accounts_db, "delete_account", fake_delete)

    with pytest.raises(ServiceError) as err:
        await accounts_service.disconnect_account(7, 1)

    assert (err.value.status_code, err.value.detail) == (404, "Account not found")
    assert deleted == []


async def test_disconnect_account_deletes_scoped_to_user(monkeypatch):
    async def _get_pool():
        return _FakePool()

    monkeypatch.setattr(accounts_service, "get_pool", _get_pool)
    monkeypatch.setattr(accounts_db, "get_account", returning({"id": 7, "platform": "steam"}))
    deleted = []

    async def fake_delete(conn, account_id, user_id):
        deleted.append((account_id, user_id))

    monkeypatch.setattr(accounts_db, "delete_account", fake_delete)

    await accounts_service.disconnect_account(7, 3)

    # the delete stays scoped to the requesting user — an IDOR here would pass
    # another user's account_id through with the wrong user_id
    assert deleted == [(7, 3)]
