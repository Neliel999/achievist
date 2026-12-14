"""Users, sessions and the shared display profile."""

from psycopg.types.json import Jsonb

from app.db import _fetch, _fetchrow


async def count_users(conn) -> int:
    row = await _fetchrow(conn, "SELECT COUNT(*) AS n FROM users")
    return row["n"]


async def create_user(
    conn, username: str, password_hash: str, display_name: str | None = None,
    avatar_url: str | None = None, is_admin: bool = False,
) -> dict:
    return await _fetchrow(
        conn,
        "INSERT INTO users (username, password_hash, display_name, avatar_url, is_admin) "
        "VALUES (%s, %s, %s, %s, %s) "
        "RETURNING id, username, display_name, avatar_url, is_admin, created_at",
        username, password_hash, display_name, avatar_url, is_admin,
    )


async def get_user_by_username(conn, username: str) -> dict | None:
    return await _fetchrow(conn, "SELECT * FROM users WHERE username = %s", username)


async def get_user_by_id(conn, user_id: int) -> dict | None:
    return await _fetchrow(conn, "SELECT * FROM users WHERE id = %s", user_id)


async def list_users(conn) -> list[dict]:
    return await _fetch(
        conn,
        "SELECT id, username, display_name, avatar_url, is_admin, share_stats, created_at FROM users ORDER BY id",
    )


async def list_visible_users(conn, requesting_user_id: int) -> list[dict]:
    """Users whose activity requesting_user_id may see: opted-in via share_stats, plus always themself."""
    return await _fetch(
        conn,
        "SELECT id, username, display_name, avatar_url FROM users WHERE share_stats = true OR id = %s",
        requesting_user_id,
    )


async def update_user_profile(
    conn, user_id: int, display_name: str | None, avatar_url: str | None, share_stats: bool,
    background_url: str | None = None, home_layout: dict | None = None,
) -> None:
    # home_layout is COALESCEd rather than assigned: the profile form doesn't
    # carry it, so saving your name or background must leave the Home
    # dashboard alone. Passing a layout is an explicit write (see
    # set_user_home_layout for the customize path).
    await conn.execute(
        """
        UPDATE users
        SET display_name = %s, avatar_url = %s, share_stats = %s, background_url = %s,
            home_layout = COALESCE(%s, home_layout)
        WHERE id = %s
        """,
        (display_name, avatar_url, share_stats, background_url,
         Jsonb(home_layout) if home_layout is not None else None, user_id),
    )


async def set_user_home_layout(conn, user_id: int, home_layout: dict) -> None:
    """Replace one user's Home dashboard layout. The caller validates the
    widget ids against the server-side allowlist first — this only writes."""
    await conn.execute(
        "UPDATE users SET home_layout = %s WHERE id = %s",
        (Jsonb(home_layout), user_id),
    )


async def update_user_password(conn, user_id: int, password_hash: str) -> None:
    await conn.execute("UPDATE users SET password_hash = %s WHERE id = %s", (password_hash, user_id))


async def delete_user(conn, user_id: int) -> None:
    await conn.execute("DELETE FROM users WHERE id = %s", (user_id,))


async def create_session(conn, token: str, user_id: int, expires_at) -> None:
    await conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at) VALUES (%s, %s, %s)",
        (token, user_id, expires_at),
    )


async def get_session_user(conn, token: str) -> dict | None:
    return await _fetchrow(
        conn,
        "SELECT u.id, u.username, u.display_name, u.avatar_url, u.background_url, u.is_admin, u.share_stats, "
        "u.home_layout "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token = %s AND s.expires_at > now()",
        token,
    )


async def delete_session(conn, token: str) -> None:
    await conn.execute("DELETE FROM sessions WHERE token = %s", (token,))


async def delete_expired_sessions(conn) -> int:
    """Purge sessions past their expiry, returning how many went.

    Nothing swept these before: rows were only ever deleted on an explicit
    logout, so every session that quietly expired stayed forever. Lookups
    already filter on expires_at, so the stale rows were harmless — just
    permanent. idx_sessions_expires makes this cheap.
    """
    async with conn.cursor() as cur:
        await cur.execute("DELETE FROM sessions WHERE expires_at <= now()")
        return cur.rowcount


async def get_profile(conn) -> dict:
    row = await _fetchrow(conn, "SELECT display_name, avatar_url FROM profile WHERE id = 1")
    return dict(row) if row else {"display_name": None, "avatar_url": None}


async def update_profile(conn, display_name: str | None, avatar_url: str | None) -> dict:
    """Overwrites both fields (not a partial patch) — pass None to clear a field
    back to its default, since the caller always submits the whole form."""
    row = await _fetchrow(
        conn,
        """
        UPDATE profile SET display_name = %s, avatar_url = %s
        WHERE id = 1
        RETURNING display_name, avatar_url
        """,
        display_name, avatar_url,
    )
    return dict(row)


async def get_first_admin_id(conn) -> int | None:
    """Id of the oldest admin account, or None on a brand-new install.

    The lifespan env-seed migration attaches server-level .env credentials to
    this account (see config.env_seed_accounts), and skips seeding entirely
    while no admin exists yet.
    """
    row = await _fetchrow(conn, "SELECT id FROM users WHERE is_admin ORDER BY id LIMIT 1")
    return row["id"] if row else None
