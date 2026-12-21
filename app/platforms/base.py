from abc import ABC, abstractmethod

import httpx

from app.http import HttpClientFactory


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

    def __init__(self, client_factory: HttpClientFactory | None = None):
        # The outbound-HTTP factory is injected here; tests pass a
        # MockTransport-backed one, production gets the app.state instance.
        self._factory = client_factory or HttpClientFactory()
        self._progress: dict | None = None

    def _http(self, **kw) -> httpx.AsyncClient:
        """Build an outbound client through the injected factory."""
        return self._factory.create(**kw)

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

    @abstractmethod
    async def sync(self, account: dict, conn) -> None:
        """Pull data for `account` and upsert into DB via `conn`."""
