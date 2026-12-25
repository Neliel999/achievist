"""Database layer, split CQRS-lite into aggregates (writes) and screen reads.

THE RULE: every SQL statement in the app lives in this package. Nothing
outside ``app/db`` may call ``conn.execute``/``conn.cursor``/``fetch``/
``fetchrow`` or hold a SQL string — routers, services, jobs and platform
modules call the named functions below instead (orchestration belongs to
``app/services``, which also never writes SQL).
``tests/test_services.py::test_no_sql_outside_app_db`` guards this on the
AST (call names and SQL-looking string literals), which is stricter than the
old grep — it also catches ``await fetchrow(conn, "SELECT …")``.

The connection pool and the two row-fetching helpers live here. The tables
are split along the write/read line — aggregates live in ``repositories``
(writes and lookups by identity), while per-screen reads live in ``queries``
(read models shaped for the page/API response):

``repositories/`` (aggregate writes and identity lookups):

- ``users``:        users, sessions, the shared display profile
- ``accounts``:     linked platform accounts, credentials, account status,
                    sync_run bookkeeping
- ``games``:        platform_games/user_games catalog writes, IGDB/HLTB/GOG
                    enrichment worklists, game identity lookups
- ``achievements``: achievement/unlock writes, guide links, icon maintenance
- ``canonical``:    canonical games, cross-platform grouping and dismissals
- ``art``:          cover/portrait/icon art overrides and enrichment worklists
- ``admin``:        cross-aggregate admin maintenance writes (clear/reset/delete
                    sweeps; the admin tools' reads live in ``queries/admin``)
- ``repair``:       one-off repairs for legacy/bad rows

``queries/`` (per-screen reads):

- ``games``:        library deck/games page, game detail and achievement reads
- ``achievements``: achievement library search
- ``summary``:      home-page summary tiles
- ``statistics``:   statistics page, milestones, chase list, activity feed
- ``leaderboard``:  Achievist Points, shared games, game comparison
- ``admin``:        admin tooling, Xbox dedupe and diagnostics reads
- ``export``:       self-service user data export

Import from the owning submodule — nothing is re-exported here, so the layout
stays the single source of truth:

    from app.db import get_pool
    from app.db.repositories.games import upsert_platform_game
    from app.db.queries.games import get_games_page
"""

import logging

from pathlib import Path

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app import config

log = logging.getLogger(__name__)


_pool: AsyncConnectionPool | None = None


async def get_pool() -> AsyncConnectionPool:
    global _pool
    if _pool is None:
        _pool = AsyncConnectionPool(
            config.DATABASE_URL,
            min_size=1,
            max_size=5,
            open=False,
            kwargs={"row_factory": dict_row},
        )
        await _pool.open()
    return _pool


async def apply_schema(pool: AsyncConnectionPool) -> None:
    schema = Path("schema.sql").read_text()
    async with pool.connection() as conn:
        await conn.execute(schema)


async def migrate_single_user_to_admin(
    pool: AsyncConnectionPool,
    password: str | None = None,
    deliver_password=None,
) -> str | None:
    """
    One-time migration for deployments that predate multi-user support: if
    there's pre-existing linked_accounts/profile data but no users yet,
    create an admin user, attach all existing data to it, and return the
    password now in effect for that account (only non-None the run this
    actually happens) so the caller can hand it to the operator. A fresh
    install with no prior data returns None — first-run setup handles that
    case via the /api/setup endpoint instead.

    `password` is the operator-supplied one (ADMIN_PASSWORD in app/config.py);
    without it a random one is generated here. The value is a credential: the
    caller owns delivering it (a 0600 file, app/main.py) and must never log it.

    Two lockout guards:

    * A generated password is handed to `deliver_password` BEFORE the admin
      row is inserted. If delivery fails, the migration is left undone and
      None is returned, so the next start retries instead of stranding an
      account whose password nobody can receive.
    * When users already exist, a supplied `password` is re-applied to the
      admin account (and returned) only if the stored hash does not already
      verify against it: while ADMIN_PASSWORD stays set it is authoritative
      for admin — the recovery path when the delivered password was lost
      (e.g. /data wiped) — and a WARNING is logged whenever an existing,
      different password is overwritten.
    """
    from app.auth import hash_password, verify_password
    import secrets

    async with pool.connection() as conn:
        existing = await fetchrow(conn, "SELECT COUNT(*) AS n FROM users")
        if existing["n"] > 0:
            if not password:
                return None
            admin = await fetchrow(
                conn,
                "SELECT id, password_hash FROM users WHERE is_admin ORDER BY id LIMIT 1",
            )
            if admin is None:
                log.error(
                    "ADMIN_PASSWORD is set but no admin account exists; "
                    "the password was NOT applied."
                )
                return None
            if verify_password(password, admin["password_hash"]):
                return None  # already in effect — nothing to announce or change
            await conn.execute(
                "UPDATE users SET password_hash = %s WHERE id = %s",
                (hash_password(password), admin["id"]),
            )
            log.warning(
                "ADMIN_PASSWORD is set and did not match the stored admin password; "
                "it was re-applied (overwriting the previous one). Unset ADMIN_PASSWORD "
                "after changing the password in the UI."
            )
            return password

        has_data = await fetchrow(
            conn,
            "SELECT (EXISTS (SELECT 1 FROM linked_accounts) OR "
            "EXISTS (SELECT 1 FROM profile WHERE display_name IS NOT NULL OR avatar_url IS NOT NULL)) AS has_data"
        )
        if not has_data["has_data"]:
            return None

        profile_row = await fetchrow(conn, "SELECT display_name, avatar_url FROM profile WHERE id = 1")
        # An empty ADMIN_PASSWORD means "unset", same as the env default.
        if not password:
            generated = secrets.token_urlsafe(12)
            if deliver_password is not None and not deliver_password(generated):
                log.error(
                    "Could not deliver the generated admin password; the migration was "
                    "left undone. Set ADMIN_PASSWORD and restart."
                )
                return None
            password = generated
        user = await fetchrow(
            conn,
            "INSERT INTO users (username, password_hash, display_name, avatar_url, is_admin) "
            "VALUES ('admin', %s, %s, %s, TRUE) RETURNING id",
            hash_password(password),
            profile_row["display_name"] if profile_row else None,
            profile_row["avatar_url"] if profile_row else None,
        )
        await conn.execute("UPDATE linked_accounts SET user_id = %s WHERE user_id IS NULL", (user["id"],))
        return password


async def fetchrow(conn, query: str, *args):
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, args)
        return await cur.fetchone()


async def fetch(conn, query: str, *args):
    async with conn.cursor(row_factory=dict_row) as cur:
        await cur.execute(query, args)
        return await cur.fetchall()
