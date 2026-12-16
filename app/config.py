import logging
import os
import re

from dotenv import load_dotenv

load_dotenv()

log = logging.getLogger(__name__)

# What GET /api/diagnostics reports as the version, so a copied bug report
# names the build it came from. The release image can pin it at build time
# (docker build --build-arg APP_VERSION=...); a dev checkout reports "dev".
APP_VERSION = os.getenv("APP_VERSION", "dev")

STEAM_API_KEY = os.getenv("STEAM_API_KEY", "")
STEAM_ID = os.getenv("STEAM_ID", "")

RA_USERNAME = os.getenv("RA_USERNAME", "")
RA_API_KEY = os.getenv("RA_API_KEY", "")
RA_TARGET_USER = os.getenv("RA_TARGET_USER", "") or RA_USERNAME

XBOX_CLIENT_ID = os.getenv("XBOX_CLIENT_ID", "")
XBOX_REFRESH_TOKEN = os.getenv("XBOX_REFRESH_TOKEN", "")

# GOG "Galaxy client" OAuth app — effectively public (hardcoded in
# lgogdownloader, Minigalaxy, Heroic and other open-source GOG clients; stable
# for 10+ years). Used for the per-user login flow in app/gog_auth.py.
# Read-only API access (library + achievements) needs no per-game secrets;
# those are only required for writes, which achievist never performs.
GOG_CLIENT_ID = os.getenv("GOG_CLIENT_ID", "46899977096215655")
GOG_CLIENT_SECRET = os.getenv(
    "GOG_CLIENT_SECRET",
    "9d85c43b1482497dbbce61f6e4aa173a433796eeae2ca8c5f6129f2dc4de46d9",
)

# Whether the session cookie carries the Secure flag, which stops the browser
# ever sending it over plain http.
#
#   auto  (default) - set it when the request arrived over https
#   true            - always set it; correct for an https-only deployment
#   false           - never set it
#
# "auto" exists because a deployment can be reachable both ways: https from
# outside and plain http on the LAN. Hard-coding true would silently break
# every http login, since the browser would accept the cookie and then refuse
# to send it back.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "auto").strip().lower()

SYNC_INTERVAL_HOURS = int(os.getenv("SYNC_INTERVAL_HOURS", "12"))
REQUEST_DELAY_SECONDS = float(os.getenv("REQUEST_DELAY_SECONDS", "0.4"))

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://pantheon:pantheon@db:5432/pantheon",
)

# Optional password for the admin account created by the legacy single-user
# migration (app.db.migrate_single_user_to_admin). When unset, a random
# password is generated and written to a 0600 file in the container's data
# dir instead. Neither path logs the value. While ADMIN_PASSWORD stays set it
# is authoritative: on every startup it is (re)applied to the admin account,
# which is the recovery path if the generated password was lost — unset it
# after changing the password in the UI, or the change is overwritten on the
# next restart.
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")

IGDB_CLIENT_ID = os.getenv("IGDB_CLIENT_ID", "")
IGDB_CLIENT_SECRET = os.getenv("IGDB_CLIENT_SECRET", "")

SGDB_API_KEY = os.getenv("SGDB_API_KEY", "")

WARGAMING_APP_ID = os.getenv("WARGAMING_APP_ID", "")
WARGAMING_NICKNAME = os.getenv("WARGAMING_NICKNAME", "")
WARGAMING_REGION = os.getenv("WARGAMING_REGION", "eu")

GW2_API_KEY = os.getenv("GW2_API_KEY", "")

BACKUP_KEEP_COUNT = int(os.getenv("BACKUP_KEEP_COUNT", "14"))
BACKUP_INTERVAL_HOURS = int(os.getenv("BACKUP_INTERVAL_HOURS", "24"))

EXOPHASE_PLAYER_ID = os.getenv("EXOPHASE_PLAYER_ID", "")
EXOPHASE_REMEMBERME = os.getenv("EXOPHASE_REMEMBERME", "")
EXOPHASE_XF_USER = os.getenv("EXOPHASE_XF_USER", "")
EXOPHASE_ACCESS_TOKEN = os.getenv("EXOPHASE_ACCESS_TOKEN", "")

# Optional: Google Custom Search JSON API, used to find exact
# TrueAchievements/TrueSteamAchievements achievement URLs (their site blocks
# direct server-side scraping — see app/platforms/trueachievements.py).
# Free tier is 100 queries/day. Get a key at
# https://developers.google.com/custom-search/v1/introduction and create a
# search engine at https://programmablesearchengine.google.com/ (restrict it
# to trueachievements.com + truesteamachievements.com, or enable "search the
# entire web").
GOOGLE_SEARCH_API_KEY = os.getenv("GOOGLE_SEARCH_API_KEY", "")
GOOGLE_SEARCH_ENGINE_ID = os.getenv("GOOGLE_SEARCH_ENGINE_ID", "")

# Same-origin image proxy (GET /api/img, app/imgproxy.py). EXTRA_HOSTS is a
# comma-separated list of additional hosts to allow beyond the built-in CDN
# list (e.g. a self-hosted Nextcloud) — also add them to KNOWN_HOSTS in
# frontend/src/lib/imgUrl.ts or the frontend will not rewrite their URLs.
# Entries must look like real registrable hosts (valid DNS labels, at least
# one dot): a bare suffix such as "com" would suffix-match every .com site
# and turn the proxy into an open fetcher.
_HOST_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST_RE = re.compile(rf"{_HOST_LABEL}(?:\.{_HOST_LABEL})+")


def _parse_extra_hosts(raw: str) -> list[str]:
    out = []
    for h in raw.split(","):
        h = h.strip().lower().rstrip(".")
        if not h:
            continue
        if not _HOST_RE.fullmatch(h) or re.fullmatch(r"[0-9.]+", h):
            # Rejects malformed labels, bare suffixes ("com") and IPv4 literals.
            log.warning("imgproxy: ignoring invalid IMG_PROXY_EXTRA_HOSTS entry %r", h)
            continue
        if h.count(".") == 1:
            # Two-label entries are often public suffixes (co.uk), which would
            # suffix-match a huge swath of the internet — allowed for homelab
            # names like nas.local, but loudly flagged.
            log.warning("imgproxy: IMG_PROXY_EXTRA_HOSTS entry %r has only two labels; "
                        "if it is a public suffix it will allowlist many unrelated hosts", h)
        out.append(h)
    return out


IMG_PROXY_EXTRA_HOSTS = _parse_extra_hosts(os.getenv("IMG_PROXY_EXTRA_HOSTS", ""))
IMG_PROXY_CACHE_DIR = os.getenv("IMG_PROXY_CACHE_DIR", "/data/img_cache")
IMG_PROXY_TTL_SECONDS = int(os.getenv("IMG_PROXY_TTL_SECONDS", str(30 * 24 * 3600)))
IMG_PROXY_MAX_MB = int(os.getenv("IMG_PROXY_MAX_MB", "512"))
IMG_PROXY_TIMEOUT_SECONDS = float(os.getenv("IMG_PROXY_TIMEOUT_SECONDS", "15"))
# Largest single upstream response to buffer (streamed, then cached). SGDB
# 4K PNG heroes reach 15-30 MiB (e.g. the Granblue Fantasy: Relink hero), so
# the default sits at 32 MiB; the cap exists so a misbehaving upstream cannot
# OOM the process. Memory stays bounded: imgproxy reserves this much per
# in-flight fetch and IMG_PROXY_MAX_INFLIGHT_MB gates concurrency.
IMG_PROXY_MAX_IMAGE_MB = int(os.getenv("IMG_PROXY_MAX_IMAGE_MB", "32"))
# Aggregate in-flight upstream bytes across all concurrent /api/img requests,
# and the max number of concurrent upstream fetches. Requests beyond the cap
# wait briefly, then get a 503.
IMG_PROXY_MAX_INFLIGHT_MB = int(os.getenv("IMG_PROXY_MAX_INFLIGHT_MB", "64"))
IMG_PROXY_MAX_INFLIGHT = int(os.getenv("IMG_PROXY_MAX_INFLIGHT", "16"))
if IMG_PROXY_MAX_INFLIGHT_MB < IMG_PROXY_MAX_IMAGE_MB:
    raise ValueError(
        f"IMG_PROXY_MAX_INFLIGHT_MB ({IMG_PROXY_MAX_INFLIGHT_MB}) must be >= "
        f"IMG_PROXY_MAX_IMAGE_MB ({IMG_PROXY_MAX_IMAGE_MB}), or every image fetch is refused"
    )
# Per-IP request budget for the public endpoint (sliding window, in-memory —
# single-process assumption, same as app/ratelimit.py).
IMG_PROXY_RATE_LIMIT = int(os.getenv("IMG_PROXY_RATE_LIMIT", "120"))
IMG_PROXY_RATE_WINDOW_SECONDS = int(os.getenv("IMG_PROXY_RATE_WINDOW_SECONDS", "60"))


def enabled_accounts() -> list[dict]:
    from app.xbox_auth import load_refresh_token
    accounts = []
    if STEAM_API_KEY and STEAM_ID:
        accounts.append({"platform": "steam", "external_id": STEAM_ID})
    if RA_USERNAME and RA_API_KEY:
        accounts.append({"platform": "retroachievements", "external_id": RA_TARGET_USER})
    if XBOX_REFRESH_TOKEN or load_refresh_token():
        accounts.append({"platform": "xbox", "external_id": "xbox"})
    if WARGAMING_APP_ID and WARGAMING_NICKNAME:
        accounts.append({"platform": "wargaming", "external_id": WARGAMING_NICKNAME})
    if GW2_API_KEY:
        accounts.append({"platform": "guildwars2", "external_id": "gw2"})
    return accounts


def env_seed_accounts() -> list[dict]:
    """
    Build full account records (with credentials) from environment variables.
    Used once on startup to migrate a legacy .env setup into the DB-backed
    account model. Only platforms with complete env config are included.
    """
    from app.xbox_auth import load_refresh_token

    seeds: list[dict] = []
    if STEAM_API_KEY and STEAM_ID:
        seeds.append({"platform": "steam", "external_id": STEAM_ID,
                      "credentials": {"api_key": STEAM_API_KEY}})
    if RA_USERNAME and RA_API_KEY:
        seeds.append({"platform": "retroachievements", "external_id": RA_TARGET_USER,
                      "credentials": {"username": RA_USERNAME, "api_key": RA_API_KEY}})
    xbox_token = XBOX_REFRESH_TOKEN or load_refresh_token()
    if xbox_token:
        seeds.append({"platform": "xbox", "external_id": "xbox",
                      "credentials": {"refresh_token": xbox_token}})
    if WARGAMING_APP_ID and WARGAMING_NICKNAME:
        seeds.append({"platform": "wargaming", "external_id": WARGAMING_NICKNAME,
                      "credentials": {"app_id": WARGAMING_APP_ID, "region": WARGAMING_REGION}})
    if GW2_API_KEY:
        seeds.append({"platform": "guildwars2", "external_id": "gw2",
                      "credentials": {"api_key": GW2_API_KEY}})
    return seeds
