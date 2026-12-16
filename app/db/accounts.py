"""Linked platform accounts: credentials, status and sync_run rows.

``credentials`` is the one column here that must never be read or written
loosely: it holds live platform secrets. It is stored as an ``enc:v1:`` Fernet
envelope whenever a key is configured (see app/crypto.py) and this module is
the *only* place that seals or opens it — every read below decrypts, so
callers (platforms, sync, API serialization) keep seeing a plain dict exactly
as before. A row written by a pre-encryption install is plain JSON and still
reads back unchanged.
"""

from psycopg.types.json import Jsonb

from app.crypto import decrypt_credentials, encrypt_credentials
from app.db import _fetch, _fetchrow


def _opened(row: dict | None) -> dict | None:
    """Decrypt one row's credentials in place; None passes through untouched."""
    if row is not None:
        row["credentials"] = decrypt_credentials(row.get("credentials"))
    return row


def _opened_all(rows: list[dict]) -> list[dict]:
    """Decrypt every row's credentials in place."""
    for row in rows:
        row["credentials"] = decrypt_credentials(row.get("credentials"))
    return rows


async def upsert_linked_account(conn, user_id: int, platform: str, external_id: str) -> int:
    row = await _fetchrow(
        conn,
        """
        INSERT INTO linked_accounts (user_id, platform, external_id, display_name)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (user_id, platform, external_id) DO UPDATE SET enabled = TRUE
        RETURNING id
        """,
        user_id, platform, external_id, external_id,
    )
    return row["id"]


async def list_accounts(conn, user_id: int) -> list[dict]:
    """Return this user's connected accounts with their credentials and status."""
    rows = await _fetch(
        conn,
        """
        SELECT id, platform, external_id, display_name, enabled,
               credentials, status, last_error, last_synced_at, created_at
        FROM linked_accounts
        WHERE user_id = %s
        ORDER BY platform, id
        """,
        user_id,
    )
    return _opened_all(rows)


async def list_all_accounts(conn) -> list[dict]:
    """
    Every connected account across every user, including which user owns
    it — used only by the background sync job (scheduled + "sync all"),
    never by a request handler acting on behalf of one logged-in user.
    """
    rows = await _fetch(
        conn,
        """
        SELECT id, user_id, platform, external_id, display_name, enabled,
               credentials, status, last_error, last_synced_at, created_at
        FROM linked_accounts
        ORDER BY platform, id
        """,
    )
    return _opened_all(rows)


async def get_account(conn, account_id: int, user_id: int) -> dict | None:
    """user_id is required so one user can't fetch/act on another's account by guessing its id."""
    return _opened(await _fetchrow(
        conn,
        """
        SELECT id, platform, external_id, display_name, enabled,
               credentials, status, last_error, last_synced_at, created_at
        FROM linked_accounts WHERE id = %s AND user_id = %s
        """,
        account_id, user_id,
    ))


async def get_account_by_key(conn, user_id: int, platform: str, external_id: str) -> dict | None:
    return _opened(await _fetchrow(
        conn,
        "SELECT id, platform, external_id, credentials FROM linked_accounts "
        "WHERE user_id = %s AND platform = %s AND external_id = %s",
        user_id, platform, external_id,
    ))


async def upsert_account(conn, user_id: int, platform: str, external_id: str,
                         credentials: dict, display_name: str | None = None) -> int:
    """Create or update a connected account, storing credentials as JSONB.

    The value is sealed first (app/crypto.py); without a configured key it is
    stored as the plain JSON object it always was.
    """
    row = await _fetchrow(
        conn,
        """
        INSERT INTO linked_accounts (user_id, platform, external_id, display_name, credentials, enabled, status)
        VALUES (%s, %s, %s, %s, %s, TRUE, 'connected')
        ON CONFLICT (user_id, platform, external_id) DO UPDATE
            SET display_name = COALESCE(EXCLUDED.display_name, linked_accounts.display_name),
                credentials  = EXCLUDED.credentials,
                enabled      = TRUE,
                status       = 'connected',
                last_error   = NULL
        RETURNING id
        """,
        user_id, platform, external_id, display_name or external_id,
        Jsonb(encrypt_credentials(credentials)),
    )
    return row["id"]


async def set_account_status(conn, account_id: int, status: str,
                             last_error: str | None = None) -> None:
    await conn.execute(
        """
        UPDATE linked_accounts
           SET status = %s, last_error = %s,
               last_synced_at = CASE WHEN %s = 'connected' THEN now() ELSE last_synced_at END
         WHERE id = %s
        """,
        (status, last_error, status, account_id),
    )


async def delete_other_accounts_for_platform(conn, user_id: int, platform: str, keep_external_id: str) -> None:
    """
    This app supports one account per platform per user. If a reconnect
    resolves to a different external_id than before (e.g. Ubisoft/PSN
    re-resolving a username to a different profile id), drop the other
    row(s) for this platform instead of leaving them as invisible,
    error-counted orphans. Scoped to user_id so this can't touch another
    user's account for the same platform.
    """
    await conn.execute(
        "DELETE FROM linked_accounts WHERE user_id = %s AND platform = %s AND external_id != %s",
        (user_id, platform, keep_external_id),
    )


async def delete_account(conn, account_id: int, user_id: int) -> None:
    """Remove a connected account and its synced data (FK cascade handles children)."""
    await conn.execute("DELETE FROM linked_accounts WHERE id = %s AND user_id = %s", (account_id, user_id))


async def account_exists(conn, user_id: int, platform: str) -> bool:
    row = await _fetchrow(
        conn, "SELECT 1 AS x FROM linked_accounts WHERE user_id = %s AND platform = %s LIMIT 1",
        user_id, platform,
    )
    return row is not None


async def set_account_credentials(conn, account_id: int, credentials: dict) -> None:
    """Replace the stored credentials JSONB (e.g. a rotated OAuth refresh token)."""
    await conn.execute(
        "UPDATE linked_accounts SET credentials = %s WHERE id = %s",
        (Jsonb(encrypt_credentials(credentials)), account_id),
    )


async def start_sync_run(conn, platform: str, linked_account_id: int | None) -> int | None:
    """Open a sync_runs row for this platform account; None when the id is unset."""
    row = await _fetchrow(
        conn,
        "INSERT INTO sync_runs (platform, linked_account_id, started_at, status) "
        "VALUES (%s, %s, now(), 'running') RETURNING id",
        platform, linked_account_id,
    )
    return row["id"] if row else None


async def finish_sync_run(conn, run_id: int, status: str = "ok", detail: str | None = None) -> None:
    """Close a sync_runs row: 'ok' when the worker finished, 'error' with its message."""
    if status == "error":
        await conn.execute(
            "UPDATE sync_runs SET finished_at = now(), status = 'error', detail = %s WHERE id = %s",
            (detail, run_id),
        )
    else:
        await conn.execute(
            "UPDATE sync_runs SET finished_at = now(), status = 'ok' WHERE id = %s",
            (run_id,),
        )
