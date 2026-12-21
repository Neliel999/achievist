import logging
import time

from app import config
from app.http import HttpClientFactory
from app.platforms import PLATFORMS

log = logging.getLogger(__name__)

_token: str | None = None
_token_expires: float = 0.0

_AUTH_URL = "https://id.twitch.tv/oauth2/token"
_BASE = "https://api.igdb.com/v4"


async def _get_token(client_factory: HttpClientFactory | None = None) -> str | None:
    global _token, _token_expires
    if _token and time.time() < _token_expires - 60:
        return _token
    if not config.IGDB_CLIENT_ID or not config.IGDB_CLIENT_SECRET:
        return None
    http = client_factory or HttpClientFactory()
    async with http.create() as client:
        resp = await client.post(_AUTH_URL, params={
            "client_id": config.IGDB_CLIENT_ID,
            "client_secret": config.IGDB_CLIENT_SECRET,
            "grant_type": "client_credentials",
        })
    if resp.status_code != 200:
        log.warning("IGDB auth failed: %s", resp.text)
        return None
    data = resp.json()
    _token = data["access_token"]
    _token_expires = time.time() + data.get("expires_in", 3600)
    return _token


import re


_CLEAN_RE = re.compile(r'[®™©]')


async def search_cover(name: str, platform: str = "", client_factory: HttpClientFactory | None = None) -> tuple[int, str] | None:
    """Return (igdb_id, cover_url) for the best match, or None."""
    token = await _get_token(client_factory)
    if not token:
        return None
    headers = {
        "Client-ID": config.IGDB_CLIENT_ID,
        "Authorization": f"Bearer {token}",
    }
    clean_name = _CLEAN_RE.sub('', name).strip()
    cls = PLATFORMS.get(platform)
    platform_ids = cls.IGDB_PLATFORM_IDS if cls else ()
    if platform_ids:
        plat_filter = " | ".join(f"platforms = ({pid})" for pid in platform_ids)
        body = f'search "{clean_name}"; fields id,name,cover.url; where ({plat_filter}); limit 5;'
    else:
        body = f'search "{clean_name}"; fields id,name,cover.url; limit 5;'
    http = client_factory or HttpClientFactory()
    async with http.create() as client:
        resp = await client.post(f"{_BASE}/games", headers=headers, content=body)
    if resp.status_code != 200:
        log.warning("IGDB search failed for '%s': %s", name, resp.text)
        return None
    results = resp.json()
    if not results:
        return None
    for r in results:
        if r.get("cover", {}).get("url"):
            cover = r["cover"]["url"].replace("//", "https://").replace("t_thumb", "t_cover_big_2x")
            return r["id"], cover
    return None


async def fetch_aliases(igdb_id: int, client_factory: HttpClientFactory | None = None) -> list[str]:
    """Alternative names of one IGDB game.

    Raises on an IGDB error so the caller can leave the game unstamped and
    try again later, instead of caching "no aliases" for a failed call.
    """
    token = await _get_token(client_factory)
    if not token:
        return []
    headers = {
        "Client-ID": config.IGDB_CLIENT_ID,
        "Authorization": f"Bearer {token}",
    }
    body = f"fields name; where game = {int(igdb_id)}; limit 100;"
    http = client_factory or HttpClientFactory()
    async with http.create() as client:
        resp = await client.post(f"{_BASE}/alternative_names", headers=headers, content=body)
    if resp.status_code != 200:
        raise RuntimeError(f"IGDB alternative_names lookup for {igdb_id} failed: {resp.status_code} {resp.text}")
    return [r["name"] for r in resp.json() if r.get("name")]
