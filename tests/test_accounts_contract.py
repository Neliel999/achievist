"""
DB-backed contract tests for the accounts/platforms routes after their
conversion to response models (issue #96): GET /api/platforms, GET+POST
/api/accounts, POST /api/accounts/{id}/sync, POST /api/xbox-dedup(-games),
GET /api/psn-service-status, POST /api/psn-service-ticket,
GET /api/xbox-service-status. DELETE /api/accounts/{id} (204) stays untyped
under the #110 non-JSON/204 exemption.

Credential masking is pinned end-to-end: a stored secret must come back as
the mask, and the response model must not widen or shrink the credentials
mapping.
"""

from datetime import datetime, timezone

import httpx
import pytest

from app import auth, config, jobs
from app.db.repositories.accounts import upsert_account
from app.db.repositories.games import upsert_platform_game, upsert_user_game
from app.db.repositories.users import create_user
from app.main import app
from app.schemas.accounts import (
    Account,
    ConnectAccountResponse,
    PlatformSchema,
    PsnServiceTicketResponse,
    ServiceStatus,
    XboxDedupGamesResponse,
    XboxDedupResponse,
)
from app.schemas.common import SyncTriggerResponse
from app.sync import SyncService
from tests.conftest import requires_db

pytestmark = requires_db


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(db_conn, client, username="parent", is_admin=True) -> int:
    user = await create_user(db_conn, username, auth.hash_password("parentpassword1"), is_admin=is_admin)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": username, "password": "parentpassword1"})
    return user["id"]


async def test_platforms_body_validates_with_exact_field_keys(db_conn, client):
    await _login(db_conn, client)
    resp = await client.get("/api/platforms")
    assert resp.status_code == 200
    body = resp.json()
    for p in body:
        PlatformSchema.model_validate(p)
    steam = next(p for p in body if p["key"] == "steam")
    api_key_field = next(f for f in steam["fields"] if f["name"] == "api_key")
    assert api_key_field["secret"] is True
    # a platform without options must not gain "options": null on the wire
    assert "options" not in api_key_field or api_key_field["options"] is not None
    assert all(set(p) == set(PlatformSchema.model_fields) for p in body)


async def test_accounts_list_validates_and_stays_redacted(db_conn, client):
    user_id = await _login(db_conn, client)
    await upsert_account(
        db_conn, user_id, "steam", "111",
        {"api_key": "super-secret-value", "username": "someone"},
        display_name="Steam User",
    )
    await db_conn.execute(
        "UPDATE linked_accounts SET last_synced_at = %s WHERE external_id = '111'",
        (datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc),),
    )
    await db_conn.commit()

    resp = await client.get("/api/accounts")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 1
    Account.model_validate(body[0])
    assert set(body[0]) == set(Account.model_fields)
    # masking intact: the secret never comes back, the model carries the mask
    assert body[0]["credentials"]["api_key"] == "••••••"
    assert "super-secret-value" not in resp.text
    assert body[0]["credentials"]["username"] == "someone"
    # DB datetime serializes with Z for UTC (disclosed delta class)
    assert body[0]["last_synced_at"] == "2026-12-10T08:30:00Z"


async def test_accounts_list_validates_with_gog_numeric_credential(db_conn, client):
    # GOG oauth stores token_expires_at as a JSON number; it is not a
    # declared secret, so it passes through — the model must not 500 on it.
    user_id = await _login(db_conn, client)
    await upsert_account(
        db_conn, user_id, "gog", "42",
        {"access_token": "secret-access", "refresh_token": "secret-refresh", "token_expires_at": 1767000000},
        display_name="GogUser",
    )
    await db_conn.commit()
    resp = await client.get("/api/accounts")
    assert resp.status_code == 200
    body = resp.json()
    Account.model_validate(body[0])
    creds = body[0]["credentials"]
    assert creds["token_expires_at"] == 1767000000
    assert creds["access_token"] == "••••••"
    assert creds["refresh_token"] == "••••••"
    assert "secret-access" not in resp.text


async def test_connect_account_201_shape(db_conn, client):
    await _login(db_conn, client)
    resp = await client.post("/api/accounts", json={
        "platform": "steam", "external_id": "999", "credentials": {"api_key": "k"},
    })
    assert resp.status_code == 201
    assert resp.json() == {"id": resp.json()["id"], "status": "connected"}
    ConnectAccountResponse.model_validate(resp.json())


async def test_sync_account_202_shape_and_ownership(db_conn, client, monkeypatch):
    user_id = await _login(db_conn, client)
    acct = await upsert_account(db_conn, user_id, "steam", "111", {})
    other = await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    other_acct = await upsert_account(db_conn, other["id"], "steam", "222", {})
    await db_conn.commit()

    # a fresh, not-running SyncService on app.state — the route's 409 guard
    # reads it instead of a module-level lock
    monkeypatch.setattr(app.state, "sync_service", SyncService())
    monkeypatch.setattr(jobs, "spawn", lambda coro, name=None: coro.close())

    resp = await client.post(f"/api/accounts/{acct}/sync")
    assert resp.status_code == 202
    assert resp.json() == {"status": "started"}
    SyncTriggerResponse.model_validate(resp.json())
    # another user's account id is not found for us
    assert (await client.post(f"/api/accounts/{other_acct}/sync")).status_code == 404
    assert (await client.delete(f"/api/accounts/{other_acct}")).status_code == 404


async def test_xbox_dedup_both_branches(db_conn, client):
    user_id = await _login(db_conn, client)
    resp = await client.post("/api/xbox-dedup")
    assert resp.status_code == 200
    body = resp.json()
    XboxDedupResponse.model_validate(body)
    # no duplicates: exactly status/removed/kept, no kept_games key
    assert body == {"status": "ok", "removed": 0, "kept": None}

    a1 = await upsert_account(db_conn, user_id, "xbox", "111", {})
    a2 = await upsert_account(db_conn, user_id, "xbox", "222", {})
    game = await upsert_platform_game(db_conn, "xbox", "t1", "Halo 3", None, 5)
    await upsert_user_game(db_conn, a1, game, 0, 5, 5)
    await db_conn.commit()
    resp = await client.post("/api/xbox-dedup")
    body = resp.json()
    XboxDedupResponse.model_validate(body)
    assert body["status"] == "ok"
    assert body["kept"] == "111"
    assert body["kept_games"] == 1
    assert body["removed"] == ["222"]


async def test_xbox_dedup_games_shape(db_conn, client):
    await _login(db_conn, client)
    resp = await client.post("/api/xbox-dedup-games")
    assert resp.status_code == 200
    body = resp.json()
    XboxDedupGamesResponse.model_validate(body)
    assert body == {"status": "ok", "merged": []}


async def test_service_status_and_ticket(db_conn, client, monkeypatch):
    await _login(db_conn, client)

    async def fake_valid():
        return True

    import app.platforms.psn_auth as psn_auth
    monkeypatch.setattr(psn_auth, "service_ticket_valid", fake_valid)
    resp = await client.get("/api/psn-service-status")
    assert resp.status_code == 200
    assert resp.json() == {"signed_in": True}
    ServiceStatus.model_validate(resp.json())

    monkeypatch.setattr(config, "XBOX_REFRESH_TOKEN", "stub")
    import app.platforms.xbox_auth as xbox_auth
    monkeypatch.setattr(xbox_auth, "load_refresh_token", lambda: None)
    resp = await client.get("/api/xbox-service-status")
    assert resp.json() == {"signed_in": True}
    ServiceStatus.model_validate(resp.json())

    async def fake_exchange(npsso):
        assert npsso == "a" * 64

    monkeypatch.setattr(psn_auth, "exchange_npsso", fake_exchange)
    resp = await client.post("/api/psn-service-ticket", json={"npsso": "a" * 64})
    assert resp.status_code == 200
    body = resp.json()
    PsnServiceTicketResponse.model_validate(body)
    # the submitted npsso must not be echoed back
    assert "a" * 64 not in resp.text
    assert body["status"] == "ok"


async def test_accounts_routes_require_auth(db_conn, client):
    assert (await client.get("/api/platforms")).status_code == 401
    assert (await client.get("/api/accounts")).status_code == 401
    assert (await client.post("/api/accounts", json={})).status_code == 401
    assert (await client.post("/api/accounts/1/sync")).status_code == 401
    assert (await client.post("/api/xbox-dedup")).status_code == 401
    assert (await client.post("/api/xbox-dedup-games")).status_code == 401
    assert (await client.get("/api/psn-service-status")).status_code == 401
    assert (await client.post("/api/psn-service-ticket", json={"npsso": "x"})).status_code == 401
    assert (await client.get("/api/xbox-service-status")).status_code == 401
    # xbox-dedup-games and psn-service-ticket are admin-only
    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})
    assert (await client.post("/api/xbox-dedup-games")).status_code == 403
    assert (await client.post("/api/psn-service-ticket", json={"npsso": "x"})).status_code == 403
