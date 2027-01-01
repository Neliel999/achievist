"""
DB-backed contract tests for the four sign-in flow routes after their
conversion to response models (issue #96): /api/xbox-setup,
/api/xbox-setup-poll, GET+POST /api/gog-setup. Outbound OAuth calls are
monkeypatched at the app.platforms.xbox_auth / app.platforms.gog_auth module level (the handlers
import them lazily), so no network. The served bodies validate against the
declared models in app/schemas/setup.py, and the poll route's two wire shapes
(pending = exactly one key; done = all five) are pinned.
"""

import httpx
import pytest

from app import auth
from app.platforms import gog_auth, xbox_auth
from app.db.repositories.users import create_user
from app.main import app
from app.schemas.setup import (
    GogSetupResponse,
    GogSetupSubmitResponse,
    XboxSetupPollResponse,
    XboxSetupResponse,
)
from tests.conftest import requires_db

pytestmark = requires_db

_DEVICE_CODE = "stub-device-code"
_STUB_REFRESH_TOKEN = "stub-refresh-token-do-not-leak"


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login_admin(db_conn, client) -> int:
    user = await create_user(db_conn, "parent", auth.hash_password("parentpassword1"), is_admin=True)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "parent", "password": "parentpassword1"})
    return user["id"]


def _mock_xbox_flow(monkeypatch, *, refresh_token):
    async def fake_start():
        return {
            "user_code": "ABCD-1234",
            "verification_uri": "https://microsoft.com/devicelogin",
            "device_code": _DEVICE_CODE,
            "expires_in": 900,
            "interval": 5,
        }

    async def fake_poll(device_code):
        assert device_code == _DEVICE_CODE
        return refresh_token

    class _Tokens:
        xuid = "2533274790396104"

    async def fake_get_tokens(rt):
        assert rt == refresh_token
        return _Tokens()

    monkeypatch.setattr(xbox_auth, "start_device_flow", fake_start)
    monkeypatch.setattr(xbox_auth, "poll_device_flow", fake_poll)
    monkeypatch.setattr(xbox_auth, "get_tokens", fake_get_tokens)


def _mock_gog(monkeypatch):
    monkeypatch.setattr(gog_auth, "authorize_url", lambda: "https://embed.gog.com/auth?client_id=stub")
    monkeypatch.setattr(gog_auth, "extract_code", lambda raw: "stub-code")

    async def fake_exchange(code):
        assert code == "stub-code"
        return {"user_id": "123456789", "access_token": "stub-access", "refresh_token": "stub-refresh"}

    def fake_creds(tokens):
        return {"access_token": tokens["access_token"], "refresh_token": tokens["refresh_token"]}

    async def fake_user_data(access_token):
        return {"username": "GogUser"}

    monkeypatch.setattr(gog_auth, "exchange_code", fake_exchange)
    monkeypatch.setattr(gog_auth, "creds_from_token_response", fake_creds)
    monkeypatch.setattr(gog_auth, "fetch_user_data", fake_user_data)


async def test_xbox_setup_body_validates(db_conn, client, monkeypatch):
    await _login_admin(db_conn, client)
    _mock_xbox_flow(monkeypatch, refresh_token=None)
    resp = await client.get("/api/xbox-setup")
    assert resp.status_code == 200
    body = resp.json()
    XboxSetupResponse.model_validate(body)
    assert set(body) == set(XboxSetupResponse.model_fields)
    assert body["user_code"] == "ABCD-1234"
    assert body["interval"] == 5


async def test_xbox_setup_fails_fast_when_device_flow_response_is_incomplete(
    db_conn, client, monkeypatch
):
    await _login_admin(db_conn, client)
    _mock_xbox_flow(monkeypatch, refresh_token=None)

    async def incomplete_start():
        return {"user_code": "ABCD-1234", "interval": 5}

    monkeypatch.setattr(xbox_auth, "start_device_flow", incomplete_start)
    resp = await client.get("/api/xbox-setup")
    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert "verification_uri" in detail and "device_code" in detail


async def test_xbox_setup_poll_pending_shape(db_conn, client, monkeypatch):
    await _login_admin(db_conn, client)
    _mock_xbox_flow(monkeypatch, refresh_token=None)
    resp = await client.get("/api/xbox-setup-poll", params={"device_code": _DEVICE_CODE})
    assert resp.status_code == 200
    body = resp.json()
    XboxSetupPollResponse.model_validate(body)
    # pending is exactly one key — no null xuid/message/env_hint invented
    assert body == {"status": "pending"}


async def test_xbox_setup_poll_done_shape(db_conn, client, monkeypatch):
    await _login_admin(db_conn, client)
    _mock_xbox_flow(monkeypatch, refresh_token=_STUB_REFRESH_TOKEN)
    resp = await client.get("/api/xbox-setup-poll", params={"device_code": _DEVICE_CODE})
    assert resp.status_code == 200
    body = resp.json()
    XboxSetupPollResponse.model_validate(body)
    assert set(body) == {"status", "xuid", "message", "env_hint"}
    assert body["status"] == "done"
    assert body["xuid"] == "2533274790396104"
    # the done response deliberately echoes the refresh token in env_hint
    # (admin-only route) — the model must not filter it
    assert _STUB_REFRESH_TOKEN in body["env_hint"]


async def test_gog_setup_get_and_post_bodies_validate(db_conn, client, monkeypatch):
    await _login_admin(db_conn, client)
    _mock_gog(monkeypatch)

    resp = await client.get("/api/gog-setup")
    assert resp.status_code == 200
    body = resp.json()
    GogSetupResponse.model_validate(body)
    assert body == {"authorize_url": "https://embed.gog.com/auth?client_id=stub"}

    resp = await client.post("/api/gog-setup", json={"code": "https://embed.gog.com/on_login_success?code=stub-code"})
    assert resp.status_code == 200
    body = resp.json()
    GogSetupSubmitResponse.model_validate(body)
    assert set(body) == set(GogSetupSubmitResponse.model_fields)
    assert body == {"status": "connected", "id": body["id"], "external_id": "123456789", "username": "GogUser"}
    assert isinstance(body["id"], int)


async def test_setup_routes_still_require_auth(db_conn, client, monkeypatch):
    # unauthenticated: 401 on all four
    assert (await client.get("/api/xbox-setup")).status_code == 401
    assert (await client.get("/api/xbox-setup-poll", params={"device_code": "x"})).status_code == 401
    assert (await client.get("/api/gog-setup")).status_code == 401
    assert (await client.post("/api/gog-setup", json={"code": "x"})).status_code == 401
    # xbox flow is admin-only; gog flow is any logged-in user
    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})
    assert (await client.get("/api/xbox-setup")).status_code == 403
    assert (await client.get("/api/xbox-setup-poll", params={"device_code": "x"})).status_code == 403
    _mock_gog(monkeypatch)
    assert (await client.get("/api/gog-setup")).status_code == 200
