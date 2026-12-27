from abc import ABC
from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class SyncedAchievement:
    """One achievement as fetched from the platform, plus this account's unlock.

    Pure data: no SQL, no ids from our database — persistence turns these into
    `achievements` / `user_achievements` rows (app/db/repositories/sync.py).
    """
    platform_ach_id: str
    name: str
    description: str | None = None
    icon_url: str | None = None
    points: int | None = None
    rarity_pct: float | None = None
    unlocked: bool = False
    unlocked_at: datetime | None = None


@dataclass
class SyncedGame:
    """One game as fetched from the platform, plus this account's progress.

    `achievements` empty means "don't touch stored achievements for this
    game" — the fetch skipped the per-achievement detail round-trip because
    the earned count is unchanged since last sync, so re-upserting would
    add nothing and the platform's detail endpoint gets a rest.
    """
    platform_app_id: str
    name: str
    icon_url: str | None = None
    total_achievements: int = 0
    earned: int = 0
    playtime_minutes: int | None = None
    last_played_at: datetime | None = None
    # Platform-specific platform_games columns, only set by the platforms that
    # have them (store_id: epic/gog; xbox_pfn/is_360: xbox; psn_console: psn;
    # gog_client_id: gog, from gogdb build data or the stored row).
    store_id: str | None = None
    xbox_pfn: str | None = None
    is_360: bool | None = None
    psn_console: str | None = None
    gog_client_id: str | None = None
    achievements: list[SyncedAchievement] = field(default_factory=list)


@dataclass
class KnownSyncState:
    """The DB-known state a fetch() needs before it can decide what to re-read.

    Built by the sync layer (app/db/repositories/sync.py::build_fetch_known)
    so platform modules never touch the database. earned_counts is standard
    for every platform; the two extras are filled in only for the platform
    whose repositories own them (psn, gog) — a fetch() never reads a key its
    platform didn't populate.
    """
    # {platform_app_id: {earned, stored}} — last sync's per-game progress
    earned_counts: dict[str, dict] = field(default_factory=dict)
    # psn: platform_app_ids whose stored achievements still carry placeholder
    # names — those games are re-fetched even when nothing new was earned.
    psn_games_missing_trophy_details: set[str] = field(default_factory=set)
    # gog: {app_id: {gog_client_id, name, icon_url}} for every stored gog
    # platform_game — lets the fetch skip the gogdb round-trips it already did.
    gog_catalog: dict[str, dict] = field(default_factory=dict)


@dataclass
class SyncResult:
    """Everything one platform fetch produced for one account (issue #102)."""
    games: list[SyncedGame] = field(default_factory=list)
    # Games that left the account's library since last sync (wargaming):
    # persist removes their user_games rows.
    removed_platform_app_ids: list[str] = field(default_factory=list)
    # Rotated OAuth credentials (gog's refresh-token flow): the sync layer
    # persists them onto the account row. None = nothing rotated.
    credentials: dict | None = None


class ProgressReporter:
    """The progress handle fetch() gets instead of the private `_progress` dict.

    Wraps the sync service's per-account progress entry; `inc` bumps a counter
    ("games_seen", "achievements_synced") that the frontend polls live.
    """

    def __init__(self, sink: dict | None) -> None:
        self._sink = sink

    def inc(self, key: str, amount: int = 1) -> None:
        if self._sink is not None:
            self._sink[key] = self._sink.get(key, 0) + amount


class Platform(ABC):
    # ── Connection metadata (drives the Settings UI) ─────────────────────────
    # Subclasses override these so the frontend can render connect forms and
    # the backend knows how to validate/store credentials.
    KEY: str = ""            # platform key, e.g. "steam"
    LABEL: str = ""          # display name, e.g. "Steam"
    AUTH_TYPE: str = "form"  # "form" (field inputs) or "oauth" (device flow, e.g. Xbox)
    # Field schema for form-based platforms. Each entry:
    #   {"name", "label", "type": "text"|"password", "required", "help"?, "secret"?}
    # The field named "external_id" (if present) becomes the account's unique id;
    # otherwise a fixed EXTERNAL_ID is used.
    CONNECT_FIELDS: list[dict] = []
    EXTERNAL_ID: str | None = None  # fixed id for single-identity platforms (gw2, xbox, ubisoft)
    # Credential keys masked in /api/accounts responses even when
    # CONNECT_FIELDS is empty (oauth platforms store tokens in credentials JSON).
    SECRET_CRED_KEYS: set = set()

    # ── Platform-specific facts (read through the PLATFORMS registry) ───────
    # Keeping these here means adding a platform only touches its own module
    # and the registry — no edits to unrelated modules (igdb, db, scrapers).
    # Host of the site serving per-achievement guide pages, as used in guide
    # URLs, e.g. "truesteamachievements.com". None = no guide site, so guide
    # links are never fetched for this platform.
    GUIDE_SITE: str | None = None
    # IGDB platform ids used to filter cover search for this platform.
    # Empty = don't filter (multi-platform catalogs like RetroAchievements).
    IGDB_PLATFORM_IDS: tuple[int, ...] = ()
    # Maintenance the sync layer runs around this platform's fetch/persist
    # cycle (issue #102). Named actions, mapped to repository calls — SQL
    # never lives in platform modules. Declared as a class attribute per the
    # #101 platform-facts rule, so adding a platform never edits shared code
    # paths.
    SYNC_MAINTENANCE: tuple[str, ...] = ()
    #   "replace_other_accounts" — delete this user's other linked accounts
    #       for the platform (stale rows from an older account keying);
    #       keeps the current external_id. gog, ea, ubisoft, googleplay.
    #   "repair_legacy_gog_rows" — one-time repair of pre-Exophase gog rows.
    #   "dedupe_achievements" — collapse duplicate achievement rows per
    #       persisted game (leftovers from before dedupe_awards() existed).
    #       exophase-backed platforms.

    def __init__(self):
        self._progress: dict | None = None

    def _inc(self, key: str, amount: int = 1) -> None:
        if self._progress is not None:
            self._progress[key] = self._progress.get(key, 0) + amount

    @staticmethod
    def cred(account: dict, key: str, default=None):
        """Read a credential from the account's stored credentials JSON."""
        creds = account.get("credentials") or {}
        val = creds.get(key)
        return val if val not in (None, "") else default

    @classmethod
    def connect_schema(cls) -> dict:
        """Serializable description of how to connect this platform (for the UI)."""
        return {
            "key": cls.KEY,
            "label": cls.LABEL,
            "auth_type": cls.AUTH_TYPE,
            "fields": cls.CONNECT_FIELDS,
        }

    # ── Sync contract (issue #102) ────────────────────────────────────────────
    # Migrated platforms implement fetch() and inherit sync() below, which
    # persists the SyncResult through the repositories. Platforms still on the
    # old contract override sync() directly and never see fetch(). Once every
    # platform is migrated, sync() is removed and the sync service calls
    # fetch() and persists the result in its own transaction.

    def external_id_for(self, account: dict) -> str:
        """The linked-account identity for `account`.

        Pure credential lookup, no HTTP: the sync service resolves this before
        fetching so the earned-count snapshot ("known") passed to fetch() is
        keyed to the account that will actually be persisted. Fixed-identity
        platforms and most form platforms just use the stored external_id;
        RetroAchievements falls back to the API-key owner's username.
        """
        return account["external_id"]

    async def fetch(self, account: dict, known: KnownSyncState,
                    progress: ProgressReporter) -> SyncResult:
        """Pull data for `account` from the platform. No DB, no SQL.

        `known` is the DB-known state (KnownSyncState, built by
        app/db/repositories/sync.py::build_fetch_known) — the input to the
        skip-unchanged-games optimization, so the fetch can skip per-game
        detail round-trips without touching the database.
        """
        raise NotImplementedError(
            f"{type(self).__name__} implements the legacy sync() contract; "
            "migrate it to fetch() (issue #102)"
        )

    async def sync(self, account: dict, conn) -> None:
        """Legacy entry point kept working during the #102 migration.

        fetch() + persist through the repositories, inside the caller's
        transaction (the sync service's). Unchanged from the pre-#102 behavior
        except that the platform module itself no longer writes SQL.
        """
        from app.db.repositories.accounts import (
            delete_other_accounts_for_platform,
            set_account_credentials,
            upsert_linked_account,
        )
        from app.db.repositories.repair import repair_legacy_gog_exophase_rows
        from app.db.repositories.sync import build_fetch_known, persist_sync_result

        external_id = self.external_id_for(account)
        linked_id = await upsert_linked_account(conn, account["user_id"], self.KEY, external_id)
        # Maintenance actions, in the order the pre-#102 platform bodies ran
        # them (gog: account cleanup then legacy repair). Everything below
        # shares the caller's transaction, so placement within it cannot
        # change the outcome.
        if "replace_other_accounts" in self.SYNC_MAINTENANCE:
            await delete_other_accounts_for_platform(conn, account["user_id"], self.KEY, external_id)
        if "repair_legacy_gog_rows" in self.SYNC_MAINTENANCE:
            await repair_legacy_gog_exophase_rows(conn, linked_id)
        known = await build_fetch_known(conn, self.KEY, linked_id)
        result = await self.fetch(account, known, ProgressReporter(self._progress))
        if result.credentials and account.get("id"):
            await set_account_credentials(conn, account["id"], result.credentials)
        await persist_sync_result(
            conn, self.KEY, linked_id, result,
            dedupe="dedupe_achievements" in self.SYNC_MAINTENANCE,
        )
