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
    # have them (store_id: epic/gog; xbox_pfn/is_360: xbox; psn_console: psn).
    store_id: str | None = None
    xbox_pfn: str | None = None
    is_360: bool | None = None
    psn_console: str | None = None
    achievements: list[SyncedAchievement] = field(default_factory=list)


@dataclass
class SyncResult:
    """Everything one platform fetch produced for one account (issue #102)."""
    games: list[SyncedGame] = field(default_factory=list)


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

    async def fetch(self, account: dict, known: dict[str, dict],
                    progress: ProgressReporter) -> SyncResult:
        """Pull data for `account` from the platform. No DB, no SQL.

        `known` is the account's stored earned-count snapshot
        ({platform_app_id: {earned, stored}}, app/db/achievements.get_earned_counts)
        — the input to the skip-unchanged-games optimization, so the fetch can
        skip per-game detail round-trips without touching the database.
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
        from app.db.repositories.achievements import get_earned_counts
        from app.db.repositories.accounts import upsert_linked_account
        from app.db.repositories.sync import persist_sync_result

        external_id = self.external_id_for(account)
        linked_id = await upsert_linked_account(conn, account["user_id"], self.KEY, external_id)
        known = await get_earned_counts(conn, linked_id)
        result = await self.fetch(account, known, ProgressReporter(self._progress))
        await persist_sync_result(conn, self.KEY, linked_id, result)
