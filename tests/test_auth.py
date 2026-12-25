"""
Tests for app/auth.py (password hashing) and the auth/user-management
endpoints in app/main.py — Phase 1 of multi-user support: login/setup/session
handling works, though most other endpoints don't scope by user yet (that's
a separate follow-up).
"""

import logging
import os
import stat

import httpx
import pytest

from app import auth, config
from app.db import fetchrow, get_pool, migrate_single_user_to_admin
from app.db.repositories.accounts import upsert_account
from app.db.repositories.users import create_user, get_user_by_username
from app.main import app
from app.schemas.auth import AuthLoginResponse, AuthSetupResponse, AuthStatus, SessionUser
from app.schemas.common import StatusOk
from tests.conftest import requires_db

pytestmark = requires_db


def test_hash_and_verify_password_roundtrip():
    h = auth.hash_password("correct horse battery staple")
    assert auth.verify_password("correct horse battery staple", h)
    assert not auth.verify_password("wrong password", h)


def test_hash_is_salted_differently_each_time():
    a = auth.hash_password("same password")
    b = auth.hash_password("same password")
    assert a != b
    assert auth.verify_password("same password", a)
    assert auth.verify_password("same password", b)


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def test_setup_creates_admin_and_blocks_second_call(db_conn, client):
    resp = await client.post("/api/auth/setup", json={"username": "parent", "password": "hunter22222"})
    assert resp.status_code == 200
    # The served body validates against the declared contract.
    AuthSetupResponse.model_validate(resp.json())
    assert set(resp.json()) == set(AuthSetupResponse.model_fields)
    assert resp.json()["is_admin"] is True
    assert "achievist_session" in resp.cookies

    resp2 = await client.post("/api/auth/setup", json={"username": "someone_else", "password": "hunter22222"})
    assert resp2.status_code == 400


async def test_login_wrong_password_rejected(db_conn):
    async with db_conn:
        await create_user(db_conn, "parent", auth.hash_password("correctpassword"), is_admin=True)
        await db_conn.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        resp = await c.post("/api/auth/login", json={"username": "parent", "password": "wrongpassword"})
        assert resp.status_code == 401


async def test_login_logout_flow(db_conn):
    await create_user(db_conn, "parent", auth.hash_password("correctpassword"), is_admin=True)
    await db_conn.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        login = await c.post("/api/auth/login", json={"username": "parent", "password": "correctpassword"})
        assert login.status_code == 200
        AuthLoginResponse.model_validate(login.json())
        assert set(login.json()) == set(AuthLoginResponse.model_fields)
        assert "achievist_session" in c.cookies

        status = await c.get("/api/auth/status")
        status_body = status.json()
        AuthStatus.model_validate(status_body)
        assert status_body["logged_in"] is True
        assert status_body["user"]["username"] == "parent"
        # the session user carries exactly the session-row keys
        assert set(status_body["user"]) == set(SessionUser.model_fields)

        logout = await c.post("/api/auth/logout")
        assert logout.status_code == 200
        assert logout.json() == {"status": "ok"}
        StatusOk.model_validate(logout.json())

        status2 = await c.get("/api/auth/status")
        status2_body = status2.json()
        AuthStatus.model_validate(status2_body)
        assert status2_body["logged_in"] is False
        assert status2_body["user"] is None


async def test_non_admin_cannot_create_users(db_conn):
    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        await c.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})
        resp = await c.post("/api/users", json={"username": "sibling", "password": "siblingpassword1"})
        assert resp.status_code == 403


async def test_admin_can_create_and_delete_child_account(db_conn):
    admin = await create_user(db_conn, "parent", auth.hash_password("parentpassword1"), is_admin=True)
    await db_conn.commit()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        await c.post("/api/auth/login", json={"username": "parent", "password": "parentpassword1"})

        created = await c.post("/api/users", json={"username": "kid1", "password": "kidpassword1"})
        assert created.status_code == 200
        kid_id = created.json()["id"]

        listed = await c.get("/api/users")
        assert {u["username"] for u in listed.json()} == {"parent", "kid1"}

        deleted = await c.delete(f"/api/users/{kid_id}")
        assert deleted.status_code == 200

        listed2 = await c.get("/api/users")
        assert {u["username"] for u in listed2.json()} == {"parent"}


async def test_migrate_single_user_to_admin_attaches_existing_data(db_conn):
    pool = await get_pool()
    # Simulates a pre-multi-user row (no user_id yet) — can't use
    # upsert_account() here since it now always requires a real user_id.
    row = await fetchrow(
        db_conn,
        "INSERT INTO linked_accounts (platform, external_id, display_name) "
        "VALUES ('steam', '111', 'Old Profile Name') RETURNING id",
    )
    account_id = row["id"]
    await db_conn.commit()

    password = await migrate_single_user_to_admin(pool)
    assert password is not None

    admin = await get_user_by_username(db_conn, "admin")
    assert admin is not None
    assert admin["is_admin"] is True

    row = await fetchrow(db_conn, "SELECT user_id FROM linked_accounts WHERE id = %s", account_id)
    assert row["user_id"] == admin["id"]

    # Second call is a no-op — a user already exists.
    assert await migrate_single_user_to_admin(pool) is None


async def test_migrate_single_user_to_admin_noop_on_fresh_install(db_conn):
    pool = await get_pool()
    assert await migrate_single_user_to_admin(pool) is None


async def _seed_legacy_row(db_conn) -> None:
    """Pre-multi-user data: a linked account with no user_id, nothing else."""
    await fetchrow(
        db_conn,
        "INSERT INTO linked_accounts (platform, external_id, display_name) "
        "VALUES ('steam', '111', 'Old Profile Name') RETURNING id",
    )
    await db_conn.commit()


async def test_migrate_single_user_to_admin_uses_the_supplied_password(db_conn):
    """ADMIN_PASSWORD (config.ADMIN_PASSWORD) wins over a generated one."""
    await _seed_legacy_row(db_conn)
    supplied = "supplied-by-the-operator"
    assert await migrate_single_user_to_admin(await get_pool(), password=supplied) == supplied

    admin = await get_user_by_username(db_conn, "admin")
    assert auth.verify_password(supplied, admin["password_hash"])


async def test_migrate_single_user_to_admin_generates_when_the_password_is_empty(db_conn):
    """An unset ADMIN_PASSWORD arrives as "" — that must mean "generate one",
    not "the admin's password is the empty string"."""
    await _seed_legacy_row(db_conn)
    password = await migrate_single_user_to_admin(await get_pool(), password="")
    assert password
    admin = await get_user_by_username(db_conn, "admin")
    assert auth.verify_password(password, admin["password_hash"])
    assert not auth.verify_password("", admin["password_hash"])


async def test_migrate_single_user_to_admin_undone_when_delivery_fails(db_conn):
    """Lockout guard: if the generated password cannot be delivered (0600 file
    unwritable), NO admin row may be created — otherwise a restart would see
    a user, skip the migration, and leave nobody able to log in."""
    await _seed_legacy_row(db_conn)
    pool = await get_pool()

    calls = []

    def failing_deliver(pw: str) -> bool:
        calls.append(pw)
        return False

    assert await migrate_single_user_to_admin(pool, deliver_password=failing_deliver) is None
    assert len(calls) == 1  # a password was generated and the delivery was attempted
    assert await get_user_by_username(db_conn, "admin") is None

    # Next start, operator set ADMIN_PASSWORD: migration runs and succeeds.
    supplied = "recovery-password-from-env"
    assert await migrate_single_user_to_admin(pool, password=supplied) == supplied
    admin = await get_user_by_username(db_conn, "admin")
    assert admin is not None
    assert auth.verify_password(supplied, admin["password_hash"])


async def test_migrate_single_user_to_admin_delivers_before_creating_the_user(db_conn):
    """On the happy path the deliver callback runs and the admin row exists
    afterwards; the returned password verifies against the stored hash."""
    await _seed_legacy_row(db_conn)
    pool = await get_pool()

    delivered = []

    password = await migrate_single_user_to_admin(
        pool, deliver_password=lambda pw: delivered.append(pw) or True
    )

    assert password is not None
    assert delivered == [password]
    admin = await get_user_by_username(db_conn, "admin")
    assert auth.verify_password(password, admin["password_hash"])


async def test_migrate_single_user_to_admin_reapplies_env_password_on_restart(db_conn):
    """Recovery path: users exist (e.g. /data with the password file was lost)
    and ADMIN_PASSWORD is set — it is re-applied to the admin account instead
    of being ignored, so the account can never be permanently locked out."""
    await _seed_legacy_row(db_conn)
    pool = await get_pool()
    first = await migrate_single_user_to_admin(pool)
    assert first is not None

    # Admin changed the password in the UI; a restart with ADMIN_PASSWORD
    # still set re-applies the env value.
    await db_conn.execute(
        "UPDATE users SET password_hash = %s WHERE id = %s",
        (auth.hash_password("changed-in-ui"), (await get_user_by_username(db_conn, "admin"))["id"]),
    )
    await db_conn.commit()

    supplied = "env-password-again-99"
    assert await migrate_single_user_to_admin(pool, password=supplied) == supplied
    admin = await get_user_by_username(db_conn, "admin")
    assert auth.verify_password(supplied, admin["password_hash"])
    assert not auth.verify_password("changed-in-ui", admin["password_hash"])


async def test_migrate_single_user_to_admin_noop_when_env_password_already_in_effect(db_conn):
    """If the stored admin hash already verifies against ADMIN_PASSWORD, a
    restart must not rewrite it (and must not announce a migration)."""
    await _seed_legacy_row(db_conn)
    pool = await get_pool()
    supplied = "env-password-in-effect-7"
    assert await migrate_single_user_to_admin(pool, password=supplied) == supplied

    # Second start with the same ADMIN_PASSWORD: already in effect, no-op.
    assert await migrate_single_user_to_admin(pool, password=supplied) is None
    admin = await get_user_by_username(db_conn, "admin")
    assert auth.verify_password(supplied, admin["password_hash"])


async def test_migrate_single_user_to_admin_env_password_applies_to_any_admin(db_conn):
    """A setup-created install whose admin has another username (not
    'admin'): the supplied ADMIN_PASSWORD is applied to the admin row."""
    from app.db.repositories.users import create_user

    await create_user(db_conn, "boss", auth.hash_password("boss-pw-123"), is_admin=True)
    await db_conn.commit()
    pool = await get_pool()

    supplied = "env-password-for-boss-3"
    assert await migrate_single_user_to_admin(pool, password=supplied) == supplied
    boss = await get_user_by_username(db_conn, "boss")
    assert auth.verify_password(supplied, boss["password_hash"])


async def test_migrate_single_user_to_admin_env_password_without_admin_row_is_an_error(
    db_conn, caplog
):
    """Users exist but none is an admin: the migration must NOT report
    success — it logs an error and returns None (announcing a migration that
    changed nothing is how an operator ends up locked out)."""
    import logging

    from app.db.repositories.users import create_user

    await create_user(db_conn, "kid", auth.hash_password("kid-pw-123"), is_admin=False)
    await db_conn.commit()
    pool = await get_pool()

    with caplog.at_level(logging.ERROR):
        assert await migrate_single_user_to_admin(pool, password="env-pw-x-1") is None
    assert "no admin account exists" in caplog.text


def test_admin_migration_announcement_never_logs_the_password(caplog, monkeypatch, tmp_path):
    """The finding this closes: the generated password used to be logged in
    plaintext. It goes to a 0600 file instead, and the log may only name it."""

    password = "generated-Password-do-not-log-4f9a"
    target = tmp_path / "admin_initial_password.txt"
    monkeypatch.setattr(auth, "ADMIN_PASSWORD_FILE", target)

    with caplog.at_level(logging.WARNING):
        auth.announce_admin_migration(password_from_env=False, generated=password)

    assert password not in caplog.text
    assert "admin" in caplog.text
    # The file is the delivery mechanism, so its mode is part of the fix.
    assert target.read_text().rstrip("\n") == password
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert str(target) in caplog.text
    assert "delete it after changing the password" in caplog.text


def test_admin_migration_from_env_logs_no_password_and_writes_no_file(caplog, monkeypatch, tmp_path):

    secret = "env-Admin-Password-do-not-log-1c3e"
    monkeypatch.setattr(config, "ADMIN_PASSWORD", secret)
    target = tmp_path / "admin_initial_password.txt"
    monkeypatch.setattr(auth, "ADMIN_PASSWORD_FILE", target)

    with caplog.at_level(logging.WARNING):
        auth.announce_admin_migration(password_from_env=True)

    assert secret not in caplog.text
    assert "ADMIN_PASSWORD" in caplog.text
    # The operator already has the password; nothing to write out.
    assert not target.exists()


def test_admin_migration_announcement_warns_when_the_file_cannot_be_written(
    caplog, monkeypatch, tmp_path
):
    """Read-only /data (a dev checkout, a locked-down container): say what to
    do instead — still without the password."""

    password = "generated-Password-do-not-log-77bd"
    # A file where a directory must be, so mkdir()/open() cannot work.
    blocker = tmp_path / "blocker"
    blocker.write_text("x")
    monkeypatch.setattr(auth, "ADMIN_PASSWORD_FILE", blocker / "admin_initial_password.txt")

    with caplog.at_level(logging.WARNING):
        auth.announce_admin_migration(password_from_env=False, generated=password)

    assert password not in caplog.text
    assert "ADMIN_PASSWORD" in caplog.text


def test_admin_password_file_tightens_a_preexisting_wider_mode_file(
    monkeypatch, tmp_path
):
    """A pre-existing 0644 file must not hold the plaintext at 0644 even for
    the duration of one write: the descriptor is fchmod'ed before the write."""

    password = "generated-Password-do-not-log-0a7c"
    target = tmp_path / "admin_initial_password.txt"
    target.write_text("stale\n")
    os.chmod(target, 0o644)
    monkeypatch.setattr(auth, "ADMIN_PASSWORD_FILE", target)

    assert auth.write_admin_password_file(password) is True

    assert target.read_text().rstrip("\n") == password
    assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_admin_password_file_refuses_a_symlink(caplog, monkeypatch, tmp_path):
    """O_NOFOLLOW: a symlink at the path is refused rather than followed to a
    file the app cannot chmod — and the password still never reaches the log."""

    password = "generated-Password-do-not-log-5e21"
    elsewhere = tmp_path / "elsewhere.txt"
    elsewhere.write_text("untouched\n")
    link = tmp_path / "admin_initial_password.txt"
    link.symlink_to(elsewhere)
    monkeypatch.setattr(auth, "ADMIN_PASSWORD_FILE", link)

    with caplog.at_level(logging.WARNING):
        assert auth.write_admin_password_file(password) is False

    # The link was refused, so neither the target nor a new file got written.
    assert elsewhere.read_text() == "untouched\n"
    assert link.is_symlink()
    assert password not in caplog.text
