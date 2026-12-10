"""
HowLongToBeat lookups.

Two halves:

- clean_name(): store listings (Xbox in particular) often carry trademark
  symbols, a platform tag, and an edition suffix that HowLongToBeat's own
  catalog doesn't use — e.g. "Call of Duty®: Vanguard - Standard Edition" or
  "Call of Duty®: Modern Warfare® - Digital Standard Edition (Windows)".
  Left as-is, the library's fuzzy search either finds nothing or a
  low-confidence match. Stripping the noise (but not edition words like
  "Remastered"/"GOTY"/"Deluxe" that can denote a genuinely distinct release
  HLTB tracks separately) gives the search a much closer shot at the real
  title.

- HLTBClient: a minimal async client for howlongtobeat.com's private search
  API. It is self-contained on purpose: howlongtobeatpy's endpoint discovery
  broke when HLTB moved its search API — the legacy /api/s/init token route
  now answers with an HTML anti-bot challenge instead of JSON, and scraping
  the homepage JS chunks no longer finds the POST endpoint — so every lookup
  raised before any search was made. The endpoint pairs below are the ones
  the site itself uses, newest first with the legacy routes kept as fallback.
  The auth token is fetched once per client and cached, because HLTB
  rate-limits the init endpoint on bursts.
"""

import json
import logging
import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher

import httpx

from app.http import make_client

log = logging.getLogger(__name__)

_TRADEMARK_RE = re.compile(r"[®™©]")

_PLATFORM_TAG_RE = re.compile(
    r"\s*\((?:Windows|PC|Xbox(?: One| Series X\|S| 360)?|PS[345]?|PlayStation(?: \d)?)\)\s*$",
    re.IGNORECASE,
)

_STANDARD_EDITION_RE = re.compile(
    r"\s*-\s*(?:Digital )?Standard Edition\s*$",
    re.IGNORECASE,
)


def clean_name(name: str) -> str:
    name = _TRADEMARK_RE.sub("", name)
    name = _PLATFORM_TAG_RE.sub("", name)
    name = _STANDARD_EDITION_RE.sub("", name)
    return name.strip()


_BASE_URL = "https://howlongtobeat.com"

# (token init path, search path) pairs, newest first. HLTB has moved this API
# before (/api/bleed -> /api/s -> /api/search/site), so older routes stay as
# fallback; ones that now serve a challenge page are skipped because their
# response isn't JSON.
_ENDPOINTS = [
    ("/api/search/site/init", "/api/search/site"),
    ("/api/bleed/init", "/api/bleed"),
    ("/api/s/init", "/api/s"),
]

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


@dataclass
class HLTBResult:
    """One search hit. Times are hours (float), None when HLTB has no figure."""

    game_id: int | None
    game_name: str | None
    game_alias: str | None
    similarity: float
    main_story: float | None
    main_extra: float | None
    completionist: float | None


def _base_headers() -> dict:
    return {
        "User-Agent": _USER_AGENT,
        "Accept": "*/*",
        "Referer": _BASE_URL + "/",
    }


def _hours(seconds) -> float | None:
    # HLTB reports times in seconds; 0/None means "no figure".
    return round(seconds / 3600, 2) if seconds else None


def _similarity(a: str | None, b: str | None) -> float:
    """SequenceMatcher ratio, with a small penalty when a number in the query
    (e.g. the "2" in "Silent Hill 2") is missing from the candidate name."""
    if not a or not b:
        return 0.0
    sim = SequenceMatcher(None, a, b).ratio()
    numbers = [w for w in a.split() if w.isdigit()]
    if numbers:
        cleaned = re.sub(r"([^\s\w]|_)+", "", b)
        candidate_numbers = {w for w in cleaned.split() if w.isdigit()}
        if not any(str(n) in candidate_numbers for n in numbers):
            sim -= 0.1
    return sim


class HLTBClient:
    """Async search client. One instance per enrichment run; caches the auth
    token so N lookups cost one init request, not N."""

    def __init__(self) -> None:
        # (search_path, token, hp_key, hp_val) once fetched
        self._auth: tuple[str, str, str | None, str | None] | None = None

    async def search(self, name: str) -> list[HLTBResult] | None:
        """Search HLTB by game name.

        Returns None when the request itself failed (site changed, blocked,
        offline) and a list — possibly empty — when HLTB answered. Callers
        must treat None as retryable and only [] as a permanent no-match.
        """
        if not name:
            return None
        for attempt in (0, 1):
            if self._auth is None:
                self._auth = await self._fetch_auth()
            if self._auth is None:
                return None
            status, data = await self._post_search(name)
            if status == 200 and data is not None:
                return self._parse(name, data)
            if status == 403 and attempt == 0:
                # Token expired or was rejected: refetch once and retry.
                self._auth = None
                continue
            log.warning("HLTB search request failed for %r (status=%s)", name, status)
            return None
        return None

    async def _fetch_auth(self) -> tuple[str, str, str | None, str | None] | None:
        for init_path, search_path in _ENDPOINTS:
            url = f"{_BASE_URL}{init_path}"
            try:
                async with make_client(timeout=30) as http:
                    resp = await http.get(url, params={"t": int(time.time() * 1000)}, headers=_base_headers())
            except httpx.HTTPError as e:
                log.warning("HLTB init %s unreachable: %s", url, e)
                continue
            if resp.status_code != 200:
                log.warning("HLTB init %s returned %s", url, resp.status_code)
                continue
            try:
                data = resp.json()
            except ValueError:
                # Not JSON — the route now serves an HTML challenge page.
                log.warning("HLTB init %s returned non-JSON (challenge page?), trying next endpoint", url)
                continue
            token = data.get("token")
            if not token:
                continue
            # The init response may also carry an extra key/value pair the
            # search must echo back (header + payload field).
            hp_key = next((v for k, v in data.items() if "key" in k.lower()), None)
            hp_val = next((v for k, v in data.items() if "val" in k.lower()), None)
            return (search_path, str(token), hp_key, hp_val)
        return None

    async def _post_search(self, name: str) -> tuple[int | None, dict | None]:
        search_path, token, hp_key, hp_val = self._auth
        headers = _base_headers() | {
            "Content-Type": "application/json",
            "Origin": _BASE_URL,
            "x-auth-token": token,
        }
        payload = {
            "searchType": "games",
            "searchTerms": name.split(),
            "searchPage": 1,
            "size": 20,
            "searchOptions": {
                "games": {
                    "userId": 0,
                    "platform": "",
                    "sortCategory": "popular",
                    "rangeCategory": "main",
                    "rangeTime": {"min": 0, "max": 0},
                    "gameplay": {"perspective": "", "flow": "", "genre": "", "difficulty": ""},
                    "rangeYear": {"max": "", "min": ""},
                    "year": "",
                    "modifier": "",
                },
                "users": {"sortCategory": "postcount"},
                "lists": {"sortCategory": "follows"},
                "filter": "",
                "sort": 0,
                "randomizer": 0,
            },
            "useCache": True,
        }
        if hp_key is not None:
            headers["x-hp-key"] = str(hp_key)
            headers["x-hp-val"] = str(hp_val)
            payload[hp_key] = hp_val
        try:
            async with make_client(timeout=60) as http:
                resp = await http.post(
                    f"{_BASE_URL}{search_path}",
                    headers=headers,
                    content=json.dumps(payload),
                )
        except httpx.HTTPError as e:
            log.warning("HLTB search POST %s unreachable: %s", search_path, e)
            return None, None
        if resp.status_code != 200:
            return resp.status_code, None
        try:
            return 200, resp.json()
        except ValueError:
            return resp.status_code, None

    @staticmethod
    def _parse(query: str, data: dict) -> list[HLTBResult]:
        results = []
        for item in data.get("data") or []:
            results.append(
                HLTBResult(
                    game_id=item.get("game_id"),
                    game_name=item.get("game_name"),
                    game_alias=item.get("game_alias"),
                    similarity=max(
                        _similarity(query, item.get("game_name")),
                        _similarity(query, item.get("game_alias")),
                    ),
                    main_story=_hours(item.get("comp_main")),
                    main_extra=_hours(item.get("comp_plus")),
                    completionist=_hours(item.get("comp_100")),
                )
            )
        return results
