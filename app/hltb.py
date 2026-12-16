"""
HowLongToBeat lookups.

Two halves:

- clean_name(): store listings (Xbox in particular) often carry trademark
  symbols, a platform tag, and an edition suffix that HowLongToBeat's own
  catalog doesn't use — e.g. "Call of Duty®: Vanguard - Standard Edition" or
  "Call of Duty®: Modern Warfare® - Digital Standard Edition (Windows)".
  Left as-is, the search either finds nothing or a low-confidence match.
  Stripping the noise (but not edition words like "Remastered"/"GOTY"/"Deluxe"
  that can denote a genuinely distinct release HLTB tracks separately) gives
  the search a much closer shot at the real title.

- HLTBClient: a minimal async client for howlongtobeat.com's private search
  API (/api/search/site, token from /api/search/site/init; legacy /api/bleed
  and /api/s kept as fallback). It is self-contained because howlongtobeatpy
  no longer works: its endpoint discovery broke when HLTB moved the API, and
  HLTB now gates /api/* behind a Fastly client challenge (the "/_fs-ch-..."
  page) that plain HTTP clients cannot pass — every request from curl/httpx
  gets a 200 text/html challenge instead of JSON, from any path, while a real
  browser passes once the homepage has loaded. So the client tries plain
  httpx first (free on networks/IPs that aren't challenged) and falls back to
  driving the API through a shared headless-Chromium page when it sees the
  challenge. The auth token is fetched once per client and cached, because
  HLTB rate-limits the init endpoint on bursts.
"""

import asyncio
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

_REQUEST_TIMEOUT = 60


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


class _HttpxTransport:
    """Plain-HTTP transport. Works whenever the egress IP isn't challenged."""

    async def get(self, path: str, params: dict, headers: dict) -> tuple[int, str]:
        async with make_client(timeout=_REQUEST_TIMEOUT) as http:
            resp = await http.get(_BASE_URL + path, params=params, headers=headers)
            return resp.status_code, resp.text

    async def post(self, path: str, headers: dict, payload: dict) -> tuple[int, str]:
        async with make_client(timeout=_REQUEST_TIMEOUT) as http:
            resp = await http.post(_BASE_URL + path, headers=headers, content=json.dumps(payload))
            return resp.status_code, resp.text


class _BrowserTransport:
    """Fetches through a real Chromium page on howlongtobeat.com.

    The /api/* routes sit behind a Fastly client challenge that rejects
    non-browser clients (challenge HTML instead of JSON) even with a browser
    User-Agent; a real browser that has loaded the homepage passes. The fetch
    runs in the page's own context, so origin, cookies and TLS fingerprint are
    all genuine.
    """

    def __init__(self, page) -> None:
        self._page = page

    async def get(self, path: str, params: dict, headers: dict) -> tuple[int, str]:
        return await self._fetch("GET", path, params, headers, None)

    async def post(self, path: str, headers: dict, payload: dict) -> tuple[int, str]:
        return await self._fetch("POST", path, None, headers, payload)

    async def _fetch(self, method: str, path: str, params: dict | None, headers: dict, payload: dict | None) -> tuple[int, str]:
        script = """
        async ([method, path, params, headers, payload]) => {
          let url = path;
          if (params) {
            const q = new URLSearchParams(params).toString();
            url += (url.includes('?') ? '&' : '?') + q;
          }
          const r = await fetch(url, {
            method,
            credentials: 'include',
            headers,
            body: payload ? JSON.stringify(payload) : undefined,
          });
          return { status: r.status, body: await r.text() };
        }
        """
        res = await asyncio.wait_for(
            self._page.evaluate(script, [method, path, params, headers, payload]),
            _REQUEST_TIMEOUT,
        )
        return res["status"], res["body"]


_browser_lock = asyncio.Lock()
_browser_page = None


async def _get_browser_transport() -> _BrowserTransport:
    """One shared headless-Chromium page for the process, started on demand."""
    global _browser_page
    async with _browser_lock:
        if _browser_page is None:
            from playwright.async_api import async_playwright

            pw = await async_playwright().start()
            browser = await pw.chromium.launch(headless=True)
            context = await browser.new_context(user_agent=_USER_AGENT)
            page = await context.new_page()
            # Loading the homepage first is what makes the /api/* challenge
            # pass for this browser session.
            await page.goto(_BASE_URL + "/", wait_until="domcontentloaded", timeout=_REQUEST_TIMEOUT * 1000)
            _browser_page = page
            log.info("HLTB: started headless browser for API access (Fastly challenge)")
        return _BrowserTransport(_browser_page)


def _browser_available() -> bool:
    try:
        import playwright.async_api  # noqa: F401
    except ImportError:
        return False
    return True


@dataclass
class _Auth:
    transport: _HttpxTransport | _BrowserTransport
    search_path: str
    token: str
    hp_key: str | None
    hp_val: str | None


class HLTBClient:
    """Async search client. One instance per enrichment run; caches the auth
    token so N lookups cost one init request, not N."""

    def __init__(self) -> None:
        self._auth: _Auth | None = None
        self._force_browser = False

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
                if self._auth is None and not self._force_browser and _browser_available():
                    # Plain HTTP got challenged (or is unreachable): retry the
                    # whole auth+search flow through the headless browser.
                    self._force_browser = True
                    self._auth = await self._fetch_auth()
            if self._auth is None:
                return None
            auth = self._auth
            try:
                status, text = await auth.transport.post(
                    auth.search_path, self._search_headers(auth), self._search_payload(name, auth)
                )
            except Exception as e:
                log.warning("HLTB search POST %s failed: %s", auth.search_path, e)
                return None
            if status == 200:
                try:
                    data = json.loads(text)
                except ValueError:
                    data = None
                if data is not None:
                    return self._parse(name, data)
                # 200 but HTML = the challenge page came back on the POST.
                # Switch transport once and retry.
                self._auth = None
                if not self._force_browser and _browser_available():
                    self._force_browser = True
                    continue
                log.warning("HLTB search for %r got a non-JSON 200 (challenge page)", name)
                return None
            if status == 403 and attempt == 0:
                # Token expired or was rejected: refetch once and retry.
                self._auth = None
                continue
            log.warning("HLTB search request failed for %r (status=%s)", name, status)
            return None
        return None

    async def _fetch_auth(self) -> _Auth | None:
        transport: _HttpxTransport | _BrowserTransport = (
            await _get_browser_transport() if self._force_browser else _HttpxTransport()
        )
        for init_path, search_path in _ENDPOINTS:
            url_params = {"t": int(time.time() * 1000)}
            try:
                status, text = await transport.get(init_path, url_params, _base_headers())
            except Exception as e:
                log.warning("HLTB init %s unreachable (%s): %s", init_path, type(transport).__name__, e)
                continue
            if status != 200:
                log.warning("HLTB init %s returned %s", init_path, status)
                continue
            try:
                data = json.loads(text)
            except ValueError:
                # Not JSON — the route is serving the Fastly challenge page.
                log.warning("HLTB init %s returned non-JSON (challenge page?), trying next endpoint", init_path)
                continue
            token = data.get("token")
            if not token:
                continue
            # The init response may also carry an extra key/value pair the
            # search must echo back (header + payload field).
            hp_key = next((v for k, v in data.items() if "key" in k.lower()), None)
            hp_val = next((v for k, v in data.items() if "val" in k.lower()), None)
            return _Auth(transport, search_path, str(token), hp_key, hp_val)
        return None

    @staticmethod
    def _search_headers(auth: _Auth) -> dict:
        headers = _base_headers() | {
            "Content-Type": "application/json",
            "Origin": _BASE_URL,
            "x-auth-token": auth.token,
        }
        if auth.hp_key is not None:
            headers["x-hp-key"] = str(auth.hp_key)
            headers["x-hp-val"] = str(auth.hp_val)
        return headers

    @staticmethod
    def _search_payload(name: str, auth: _Auth) -> dict:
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
        if auth.hp_key is not None:
            payload[auth.hp_key] = auth.hp_val
        return payload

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
