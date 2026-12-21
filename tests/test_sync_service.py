"""SyncService behavior tests that need no database.

A SyncService is constructed directly (the acceptance criterion for #97:
no monkeypatching of module-level sync state); the pool, the account
listing and the 360 repair are stubbed at the module boundary the service
calls them through, which is dependency stubbing, not state patching.
"""

import asyncio

from app import sync
from app.sync import SyncService


class _Conn:
    async def commit(self):
        return None


class _Pool:
    """A pool whose connections commit/rollback to nothing."""

    def connection(self):
        class _Ctx:
            async def __aenter__(self):
                return _Conn()

            async def __aexit__(self, *exc_info):
                return False

        return _Ctx()


def _stub_empty_db(monkeypatch, list_all_accounts=None):
    """Keep run() off the database: empty pool, empty account list, no repair."""

    async def fake_get_pool():
        return _Pool()

    async def fake_list_all_accounts(conn):
        if list_all_accounts is not None:
            return await list_all_accounts(conn)
        return []

    async def fake_repair(conn):
        return 0

    monkeypatch.setattr(sync, "get_pool", fake_get_pool)
    monkeypatch.setattr(sync, "list_all_accounts", fake_list_all_accounts)
    monkeypatch.setattr(sync, "repair_wrongly_locked_xbox_360_achievements", fake_repair)


async def test_run_fires_on_finished_once_and_clears_running(monkeypatch):
    service = SyncService()
    _stub_empty_db(monkeypatch)
    fired = []
    service.on_finished.append(lambda: fired.append("kick"))

    await service.run()

    assert fired == ["kick"], "the post-run hook fires exactly once per run"
    view = service.progress_for({"id": 1, "is_admin": True})
    assert view["running"] is False
    assert view["started_at"] is not None
    assert view["accounts"] == {}
    assert service.is_running() is False


async def test_a_second_run_while_one_is_running_is_skipped(monkeypatch):
    service = SyncService()
    gate = asyncio.Event()

    async def blocked_listing(conn):
        await gate.wait()
        return []

    _stub_empty_db(monkeypatch, list_all_accounts=blocked_listing)
    fired = []
    service.on_finished.append(lambda: fired.append("kick"))

    first = asyncio.create_task(service.run())
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    assert service.is_running() is True, "the first run holds the lock"

    await service.run()  # must return immediately, not queue behind the lock
    assert service.is_running() is True

    gate.set()
    await first
    assert fired == ["kick"], "the skipped run fired no hook"
    assert service.is_running() is False


async def test_run_scopes_accounts_to_user_id(monkeypatch):
    service = SyncService()

    def account(account_id, user_id):
        return {
            "id": account_id,
            "user_id": user_id,
            "platform": "steam",
            "external_id": f"ext-{account_id}",
            "credentials": {},
        }

    async def fake_listing(conn):
        return [account(1, 10), account(2, 20)]

    _stub_empty_db(monkeypatch, list_all_accounts=fake_listing)

    synced: list[int] = []

    async def fake_sync_one_account(pool, acct):
        synced.append(acct["id"])

    monkeypatch.setattr(service, "sync_one_account", fake_sync_one_account)

    await service.run(user_id=20)
    assert synced == [2]

    await service.run(account_id=1)
    assert synced == [2, 1]
