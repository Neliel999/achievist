"""
Unit tests for the accounts service — no HTTP, no database.

connect_account resolves the platform and credentials from the payload and
persists the linked account through the app.db modules, so these tests
monkeypatch a fake pool into the service module plus canned DB functions at
their definition site. They complement the DB-backed contract tests
(tests/test_accounts_contract.py), which exercise the endpoint end to end.
"""

import pytest

from app.db.repositories import accounts as accounts_db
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
