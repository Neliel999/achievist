"""One-off repairs for legacy or badly-written rows."""

from psycopg.types.json import Jsonb

from app.crypto import encrypt_credentials, is_enabled
from app.db import _fetch


async def encrypt_plaintext_credentials(conn) -> int:
    """
    Encrypt every credentials row still stored as plaintext (one-off, idempotent).

    linked_accounts.credentials predates encryption at rest (app/crypto.py), so
    a database that has been running for a while holds plain JSON objects next
    to the ``enc:v1:`` envelopes this version writes. The two are
    distinguishable in SQL: a sealed row is a JSON *string*, a legacy row is a
    JSON object — hence ``jsonb_typeof``/``#>> '{}'`` rather than a LIKE on
    ``credentials::text``, which keeps the quotes around a JSON string and
    would match nothing.

    Returns how many rows it sealed, for the caller to log. 0 without a
    configured key: encrypting is then pass-through, and re-running the query
    every boot would only rewrite every row to say so.
    """
    if not is_enabled():
        return 0
    rows = await _fetch(
        conn,
        """
        SELECT id, credentials FROM linked_accounts
        WHERE credentials IS NOT NULL                  -- SQL NULL: nothing to seal
          AND jsonb_typeof(credentials) = 'object'     -- only dict rows are sealable
          AND NOT starts_with(credentials #>> '{}', 'enc:v1:')  -- sealed: done
        """,
    )
    for row in rows:
        await conn.execute(
            "UPDATE linked_accounts SET credentials = %s WHERE id = %s",
            (Jsonb(encrypt_credentials(row["credentials"])), row["id"]),
        )
    return len(rows)


async def cleanup_legacy_xbox_achievement_data(conn) -> dict[str, int]:
    """
    One-time (but idempotent — safe to run every boot) repair for three bugs
    found while chasing a "360 achievements not syncing" report, none of
    them in code still running today:

    1. Some now-gone version of the 360 sync stamped achievements with a
       value at or near 1753-01-01T00:00:00 — SQL Server's DATETIME
       minimum, a classic "no real date" placeholder — instead of either
       the real unlock time or no time at all. Today's 360 sync only ever
       creates a row for an achievement Xbox's live API confirms as
       earned in the first place (the legacy v1 API has no "list every
       achievement, locked or not" call), so a numeric-id achievement row
       existing at all is itself evidence the unlock was real; the
       corruption is confined to the *date*, not the completion status.
       An earlier version of this cleanup wrongly treated the whole row as
       fabricated and reset it to locked — that was backwards, and erased
       real progress. This only ever clears the placeholder date now,
       leaving `unlocked` untouched. That value was written by code that
       built a naive (timezone-less) datetime — psycopg/Postgres attaches
       whatever the writing session's timezone happened to be rather than
       assuming UTC, so the exact stored instant can drift by several hours
       from one deployment or historical run to another; matching only the
       one literal UTC instant silently missed rows written under a
       different session timezone. Matched here by a wide "obviously
       centuries before any Xbox existed" threshold instead of an exact
       equality, so drift like that can't hide a corrupted row. Today's
       sync never revisits achievements outside the earned set for 360
       titles, so it never got the chance to correct these — they would
       have sat there forever.

    2. Xbox's public API has no "list every achievement, locked or not" call
       for legacy titles, so a separate Exophase-backed importer
       (POST /api/exophase-import-icons) exists to backfill the full
       catalog + icons. Until just now it attached the rows it created to
       "the first xbox linked_account, whichever that is" rather than the
       account that actually owns the game — silently correct only for a
       single-Xbox-account household. In a multi-account one, this
       backfilled catalog was invisible to the account it was meant for.

    3. Because of (1), a game could carry the *same* achievement twice: once
       under Xbox's own numeric id (the one live syncs actually keep
       correct, but historically with no icon — Xbox's legacy API doesn't
       provide one) and once under a synthetic "exo-<slug>" id from (2)
       (has an icon, but nothing ever writes real unlock status to it).
       Merged here rather than just picking one, so the surviving row is
       both correctly kept up to date *and* has an icon.

    Returns counts for each step, for the caller to log.
    """
    fake_unlocks = await conn.execute(
        """
        UPDATE user_achievements ua
        SET unlocked_at = NULL
        FROM achievements a
        JOIN platform_games pg ON pg.id = a.platform_game_id
        WHERE ua.achievement_id = a.id
          AND pg.platform = 'xbox'
          AND ua.unlocked_at < '1900-01-01T00:00:00+00:00'::timestamptz
        """,
    )

    # Merge: keep the numeric/native row (only kind a live sync ever
    # revisits), take the exo- row's icon if the numeric one doesn't have
    # one yet, then drop the exo- row. DISTINCT ON keeps this 1:1 even in
    # the unlikely case two numeric achievements normalize to the same name.
    await conn.execute(
        """
        WITH pairs AS (
            SELECT DISTINCT ON (exo.id)
                num.id AS keep_id, exo.id AS drop_id, exo.icon_url AS drop_icon
            FROM achievements exo
            JOIN achievements num
                ON num.platform_game_id = exo.platform_game_id
               AND regexp_replace(lower(num.name), '[^a-z0-9]+', '', 'g')
                 = regexp_replace(lower(exo.name), '[^a-z0-9]+', '', 'g')
               AND num.platform_ach_id !~ '^exo-'
            JOIN platform_games pg ON pg.id = exo.platform_game_id
            WHERE pg.platform = 'xbox' AND exo.platform_ach_id LIKE 'exo-%%'
            ORDER BY exo.id, num.id
        )
        UPDATE achievements SET icon_url = pairs.drop_icon
        FROM pairs
        WHERE achievements.id = pairs.keep_id
          AND achievements.icon_url IS NULL
          AND pairs.drop_icon IS NOT NULL
        """,
    )
    merged = await conn.execute(
        """
        WITH pairs AS (
            SELECT DISTINCT ON (exo.id) exo.id AS drop_id
            FROM achievements exo
            JOIN achievements num
                ON num.platform_game_id = exo.platform_game_id
               AND regexp_replace(lower(num.name), '[^a-z0-9]+', '', 'g')
                 = regexp_replace(lower(exo.name), '[^a-z0-9]+', '', 'g')
               AND num.platform_ach_id !~ '^exo-'
            JOIN platform_games pg ON pg.id = exo.platform_game_id
            WHERE pg.platform = 'xbox' AND exo.platform_ach_id LIKE 'exo-%%'
            ORDER BY exo.id, num.id
        )
        DELETE FROM achievements WHERE id IN (SELECT drop_id FROM pairs)
        """,
    )

    # Any exo- row still attached to an account that never actually owned
    # the game (bug 2, before today's fix). These only ever carry
    # unlocked=NULL placeholders — nothing real is lost by dropping them —
    # and re-running the icon import now attaches fresh ones correctly.
    reattach = await conn.execute(
        """
        DELETE FROM user_achievements ua
        USING achievements a, platform_games pg
        WHERE ua.achievement_id = a.id
          AND a.platform_game_id = pg.id
          AND pg.platform = 'xbox'
          AND a.platform_ach_id LIKE 'exo-%%'
          AND NOT EXISTS (
              SELECT 1 FROM user_games ug
              WHERE ug.linked_account_id = ua.linked_account_id
                AND ug.platform_game_id = pg.id
          )
        """,
    )

    return {
        "fake_dates_cleared": fake_unlocks.rowcount,
        "duplicate_achievements_merged": merged.rowcount,
        "misattributed_rows_removed": reattach.rowcount,
    }


async def repair_wrongly_locked_xbox_360_achievements(conn) -> int:
    """
    One-time (but idempotent) repair for a mistake in an earlier version of
    cleanup_legacy_xbox_achievement_data: it treated the 1753-dated rows as
    entirely fabricated and reset them to locked, when in fact only the
    *date* was corrupted — a numeric-id achievement row for a 360 title only
    ever gets created when Xbox's live API confirmed it as earned (the
    legacy API has no "list everything, locked or not" call), so the row
    existing at all is itself evidence the unlock was real.

    Undoing that blindly is unsafe: a locked, date-less, numeric-id
    achievement is completely normal for a *modern* Xbox title (contract v2
    returns the full catalog, locked included), so "numeric id + locked +
    no date" alone can't tell a wrongly-reset 360 achievement apart from a
    real "never played it" one. Only act where platform_games.is_360 is
    confirmed true by a live sync — for those titles specifically, a locked
    numeric-id row could only ever have come from this mistake.

    Call this after a sync has had a chance to populate is_360 (it's NULL
    until then), not at boot before any sync has run — a title not yet
    resynced under the new code is simply left alone until it is.

    Returns the number of achievements restored, for the caller to log.
    """
    restored = await conn.execute(
        """
        UPDATE user_achievements ua
        SET unlocked = TRUE
        FROM achievements a
        JOIN platform_games pg ON pg.id = a.platform_game_id
        WHERE ua.achievement_id = a.id
          AND pg.platform = 'xbox'
          AND pg.is_360 = TRUE
          AND a.platform_ach_id !~ '^exo-'
          AND ua.unlocked = FALSE
          AND ua.unlocked_at IS NULL
        """,
    )
    return restored.rowcount
async def repair_legacy_gog_exophase_rows(conn, linked_account_id: int) -> None:
    """
    Idempotent cleanup for GOG rows synced through Exophase before the direct
    GOG API sync existed: those platform_games are keyed by the Exophase slug
    ("dredge-gog") while the direct sync keys by numeric product id, so without
    this the library would show every game twice. Drops this account's
    non-numeric user_games rows, then any gog platform_games rows no user_games
    still reference (their achievements cascade with the game row).
    """
    await conn.execute(
        """
        DELETE FROM user_games ug
        USING platform_games pg
        WHERE ug.platform_game_id = pg.id
          AND ug.linked_account_id = %s
          AND pg.platform = 'gog'
          AND pg.platform_app_id !~ '^[0-9]+$'
        """,
        (linked_account_id,),
    )
    await conn.execute(
        """
        DELETE FROM platform_games pg
        WHERE pg.platform = 'gog'
          AND pg.platform_app_id !~ '^[0-9]+$'
          AND NOT EXISTS (SELECT 1 FROM user_games ug WHERE ug.platform_game_id = pg.id)
        """
    )
