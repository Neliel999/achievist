"""
Xbox sign-in failures must not carry token material into the HTTP response.

The routers hand ``str(RuntimeError)`` back verbatim as the 400 ``detail``
(app/routers/setup.py), and both endpoints the flow talks to are Microsoft
*token* endpoints: a successful body is the credential itself. ``poll_device_
flow`` used to raise ``f"No refresh_token in response: {data}"`` — printing the
whole payload, access_token included, into a response an admin browser (and
anything logging response bodies) could read. ``start_device_flow`` and
``_get_ms_access_token`` echoed ``resp.text`` the same way.

Outbound HTTP is faked by passing a MockTransport-backed ``HttpClientFactory``
(as ``client_factory=``) to the xbox_auth calls under test (see
tests/conftest.py mock_client_factory). Every credential below is a throwaway stub.
"""

import httpx
import pytest

from app import auth, xbox_auth
from app.db.users import create_user
from app.main import app
from tests.conftest import mock_client_factory, requires_db

_DEVICE_CODE = "stub-device-code"
_STUB_ACCESS_TOKEN = "stub-access-token-do-not-leak"
_STUB_REFRESH_TOKEN = "stub-refresh-token-do-not-leak"


def mock_token_endpoint(monkeypatch, status_code: int, payload: dict):
    """Serve one canned response for every outbound call; return (factory, requests)."""
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json=payload)

    factory, calls = mock_client_factory(handler)
    return factory, calls


def _token_error_payload() -> dict:
    """An OAuth error body that also (needlessly) carries live-looking tokens."""
    return {
        "error": "invalid_grant",
        "error_description": "AADSTS70000: The provided value for 'device_code' is not valid.",
        "access_token": _STUB_ACCESS_TOKEN,
        "refresh_token": _STUB_REFRESH_TOKEN,
    }


def _assert_no_token_material(message: str) -> None:
    for leak in (_STUB_ACCESS_TOKEN, _STUB_REFRESH_TOKEN, "access_token", "refresh_token"):
        assert leak not in message, f"{leak!r} leaked into: {message}"


# --- poll_device_flow unit tests ---------------------------------------------

async def test_token_error_keeps_the_payload_out_of_the_message(monkeypatch):
    factory, calls = mock_token_endpoint(monkeypatch, 400, _token_error_payload())

    with pytest.raises(RuntimeError) as excinfo:
        await xbox_auth.poll_device_flow(_DEVICE_CODE, client_factory=factory)

    message = str(excinfo.value)
    # The actionable fields survive: the modal shows this string.
    assert "invalid_grant" in message
    assert "AADSTS70000" in message
    _assert_no_token_material(message)
    assert len(calls) == 1


async def test_missing_refresh_token_does_not_echo_the_access_token(monkeypatch):
    """Success-shaped body, no refresh_token: the old message printed it all."""
    factory, _ = mock_token_endpoint(
        monkeypatch,
        200,
        {"access_token": _STUB_ACCESS_TOKEN, "token_type": "Bearer", "expires_in": 3599},
    )

    with pytest.raises(RuntimeError) as excinfo:
        await xbox_auth.poll_device_flow(_DEVICE_CODE, client_factory=factory)

    message = str(excinfo.value)
    assert "refresh token" in message.lower()
    _assert_no_token_material(message)


@pytest.mark.parametrize("error", ["authorization_pending", "slow_down"])
async def test_intermediate_answers_stay_pending(monkeypatch, error):
    """Not errors: the caller keeps polling."""
    factory, _ = mock_token_endpoint(monkeypatch, 400, {"error": error})

    assert await xbox_auth.poll_device_flow(_DEVICE_CODE, client_factory=factory) is None


async def test_get_tokens_threads_the_injected_factory_through_every_hop(monkeypatch):
    """DI contract: the factory passed to get_tokens must serve ALL token hops
    (MS -> XBL -> XSTS) — none may fall back to a real client."""
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if "login.microsoftonline.com" in host:
            return httpx.Response(200, json={"access_token": "ms-tok", "refresh_token": _STUB_REFRESH_TOKEN})
        if "user.auth.xboxlive.com" in host:
            return httpx.Response(200, json={"Token": "xbl-tok", "DisplayClaims": {"xui": [{"uhs": "uhs"}]}})
        if "xsts.auth.xboxlive.com" in host:
            return httpx.Response(200, json={"Token": "xsts-tok", "DisplayClaims": {"xui": [{"uhs": "uhs", "xid": "123"}]}})
        raise AssertionError(f"unexpected request: {request.url}")

    factory, seen = mock_client_factory(handler)
    tokens = await xbox_auth.get_tokens(_STUB_REFRESH_TOKEN, client_factory=factory)
    assert tokens.xuid == "123"
    assert len(seen) == 3
    assert [r.url.host for r in seen] == [
        "login.microsoftonline.com", "user.auth.xboxlive.com", "xsts.auth.xboxlive.com",
    ]


# --- the other payload-embedding raises -------------------------------------

async def test_device_code_failure_reports_only_the_oauth_error(monkeypatch):
    monkeypatch.setattr(xbox_auth, "_CLIENT_ID", "stub-client-id")
    factory, _ = mock_token_endpoint(
        monkeypatch,
        400,
        {
            "error": "invalid_client",
            "error_description": "AADSTS700016: Application not found.",
            "access_token": _STUB_ACCESS_TOKEN,
        },
    )

    with pytest.raises(RuntimeError) as excinfo:
        await xbox_auth.start_device_flow(client_factory=factory)

    message = str(excinfo.value)
    assert "invalid_client" in message
    assert "AADSTS700016" in message
    assert _STUB_ACCESS_TOKEN not in message


async def test_token_refresh_failure_reports_only_the_oauth_error(monkeypatch):
    factory, _ = mock_token_endpoint(
        monkeypatch,
        400,
        {
            "error": "invalid_grant",
            "error_description": "AADSTS70000: refresh token is not valid.",
            "access_token": _STUB_ACCESS_TOKEN,
            "refresh_token": _STUB_REFRESH_TOKEN,
        },
    )

    with pytest.raises(RuntimeError) as excinfo:
        await xbox_auth._get_ms_access_token(_STUB_REFRESH_TOKEN, client_factory=factory)

    message = str(excinfo.value)
    assert "invalid_grant" in message
    _assert_no_token_material(message)


# --- the user-visible half ---------------------------------------------------

@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


# Two ways the poll endpoint can fail on the token exchange: an OAuth error
# body that happens to carry tokens too, and a success-shaped body with
# access_token but no refresh_token. The second is the one that used to print
# the whole payload (access_token included) into the 400 detail.
_ROUTER_CASES = [
    pytest.param(400, _token_error_payload(), "invalid_grant", id="token-error-body"),
    pytest.param(
        200,
        {"access_token": _STUB_ACCESS_TOKEN, "token_type": "Bearer", "expires_in": 3599},
        "refresh token",
        id="no-refresh-token",
    ),
]


@requires_db
@pytest.mark.parametrize("status_code,payload,expected", _ROUTER_CASES)
async def test_poll_endpoint_returns_400_without_token_material(
    db_conn, client, monkeypatch, status_code, payload, expected
):
    """A 400 detail is what the connect modal now renders, so it has to
    explain the failure without handing the token payload to the browser."""
    factory, _ = mock_token_endpoint(monkeypatch, status_code, payload)
    monkeypatch.setattr(app.state, "client_factory", factory, raising=False)

    await create_user(db_conn, "admin", auth.hash_password("stubpassword1"), is_admin=True)
    await db_conn.commit()
    login = await client.post("/api/auth/login", json={"username": "admin", "password": "stubpassword1"})
    assert login.status_code == 200

    resp = await client.get("/api/xbox-setup-poll", params={"device_code": _DEVICE_CODE})

    assert resp.status_code == 400
    detail = resp.json()["detail"]
    assert expected in detail
    _assert_no_token_material(detail)
