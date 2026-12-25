"""DB-free unit tests for the login/auth service (app/services/auth.py).

The service owns login throttling, credential verification and session
creation; these tests monkeypatch the fake pool and the app.db query
functions (plus a fresh rate limiter) so no HTTP or Postgres is needed.
"""

from datetime import datetime, timedelta, timezone

import pytest

from app import auth, ratelimit
from app.db.repositories import users as users_db
from app.services import ServiceError
from app.services import auth as auth_service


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


@pytest.fixture(autouse=True)
def fresh_limiter(monkeypatch):
    monkeypatch.setattr(ratelimit, "limiter", ratelimit.LoginLimiter())


@pytest.fixture
def auth_pool(monkeypatch):
    async def _get_pool():
        return _FakePool()

    monkeypatch.setattr(auth_service, "get_pool", _get_pool)


_USER = {
    "id": 7,
    "username": "parent",
    "display_name": "Parent",
    "avatar_url": "http://avatar.test/parent.png",
    "is_admin": True,
    "password_hash": auth.hash_password("correctpassword1"),
}


async def test_login_returns_user_and_creates_session(auth_pool, monkeypatch):
    seen_users, sessions = [], []

    async def fake_get_user(conn, username):
        seen_users.append(username)
        return _USER

    async def fake_create_session(conn, token, user_id, expires_at):
        sessions.append({
            "conn": conn, "token": token, "user_id": user_id, "expires_at": expires_at,
        })

    monkeypatch.setattr(users_db, "get_user_by_username", fake_get_user)
    monkeypatch.setattr(users_db, "create_session", fake_create_session)

    before = datetime.now(timezone.utc)
    result = await auth_service.login("  parent  ", "correctpassword1", "10.0.0.1")
    after = datetime.now(timezone.utc)

    assert seen_users == ["parent"]
    assert result["user"] == {
        "id": 7, "username": "parent", "display_name": "Parent",
        "avatar_url": "http://avatar.test/parent.png", "is_admin": True,
    }
    assert result["token"]
    assert len(sessions) == 1
    session = sessions[0]
    assert session["token"] == result["token"]
    assert session["user_id"] == 7
    assert isinstance(session["conn"], _FakeConn)
    assert before + timedelta(days=auth.SESSION_TTL_DAYS) <= session["expires_at"]
    assert session["expires_at"] <= after + timedelta(days=auth.SESSION_TTL_DAYS)


async def test_login_wrong_password_raises_401(auth_pool, monkeypatch):
    sessions = []

    async def fake_create_session(conn, token, user_id, expires_at):
        sessions.append(token)

    monkeypatch.setattr(users_db, "get_user_by_username", returning(_USER))
    monkeypatch.setattr(users_db, "create_session", fake_create_session)

    with pytest.raises(ServiceError) as err:
        await auth_service.login("parent", "wrongpassword", "10.0.0.1")

    assert err.value.status_code == 401
    assert err.value.detail == "Invalid username or password"
    assert sessions == []


async def test_login_unknown_user_raises_same_401(auth_pool, monkeypatch):
    monkeypatch.setattr(users_db, "get_user_by_username", returning(None))
    monkeypatch.setattr(users_db, "create_session", returning(None))

    with pytest.raises(ServiceError) as err:
        await auth_service.login("nobody", "whatever", "10.0.0.1")

    assert err.value.status_code == 401
    assert err.value.detail == "Invalid username or password"


async def test_login_locked_out_raises_429_with_retry_after(auth_pool):
    ukey = ratelimit.user_key("parent")
    ratelimit.limiter.record_failure(
        ukey,
        max_attempts=1,
        window=ratelimit.USER_WINDOW_SECONDS,
        lockout=ratelimit.USER_LOCKOUT_SECONDS,
    )

    with pytest.raises(ServiceError) as err:
        await auth_service.login("parent", "correctpassword1", "10.0.0.1")

    assert err.value.status_code == 429
    assert err.value.detail == "Too many failed attempts. Try again shortly."
    assert int(err.value.headers["Retry-After"]) > 0


def returning(value):
    """An async callable that ignores its arguments and returns `value`."""
    async def _coro(*_a, **_k):
        return value

    return _coro
