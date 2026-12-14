"""
Tests for app/hltb.py: the store-listing name cleanup, and the self-contained
HLTBClient that talks to howlongtobeat.com's private search API directly
(howlongtobeatpy's endpoint discovery broke when HLTB moved to /api/search/site
and the legacy /api/s/init route started serving an HTML challenge page).

Plus the enrichment job's failure handling: HLTBClient.search returns None when
the request itself failed and [] when it genuinely matched nothing. Both used
to be stamped as "no match" (-1 in hltb_main), which is a permanent verdict —
the enrichment only re-queries hltb_main IS NULL rows — so a transient outage
or a site-side API change silently retired every game. Only [] may write -1.
"""

import contextlib
import json
import logging
from types import SimpleNamespace

import httpx
import pytest

from app import config, hltb, jobs
from app.hltb import HLTBClient, clean_name


@pytest.mark.parametrize("raw,expected", [
    ("Call of Duty®: Modern Warfare® III", "Call of Duty: Modern Warfare III"),
    (
        "Call of Duty®: Modern Warfare® - Digital Standard Edition (Windows)",
        "Call of Duty: Modern Warfare",
    ),
    ("Call of Duty®: Vanguard - Standard Edition", "Call of Duty: Vanguard"),
    ("Halo 5: Guardians", "Halo 5: Guardians"),
    ("Halo: The Master Chief Collection", "Halo: The Master Chief Collection"),
    ("Some Game (Xbox One)", "Some Game"),
    ("Some Game (PC)", "Some Game"),
])
def test_clean_name(raw, expected):
    assert clean_name(raw) == expected


@pytest.mark.parametrize("raw", [
    "Borderlands GOTY Enhanced",
    "BioShock Remastered",
    "Some Game Deluxe Edition",
])
def test_clean_name_leaves_edition_words_that_may_denote_a_distinct_release(raw):
    # These aren't store-listing noise — HLTB may track them as their own
    # entries, so stripping them could match the wrong game entirely.
    assert clean_name(raw) == raw


# --------------------------------------------------------------------------
# HLTBClient against a mocked transport
# --------------------------------------------------------------------------


def _install_transport(monkeypatch, handler):
    """Route every make_client() through httpx.MockTransport(handler), and keep
    the headless-browser fallback off unless a test opts in."""
    real_async_client = httpx.AsyncClient

    def _factory(**kw):
        kw.pop("timeout", None)
        return real_async_client(transport=httpx.MockTransport(handler), **kw)

    monkeypatch.setattr(httpx, "AsyncClient", _factory)
    monkeypatch.setattr(hltb, "_browser_available", lambda: False)


def _html_challenge(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, text="<!doctype html><html>challenge</html>")


def _token(token="tok", **extra) -> httpx.Response:
    return httpx.Response(200, json={"token": token, **extra})


def _search_payload(data) -> httpx.Response:
    return httpx.Response(200, json={"data": data, "count": len(data), "pageTotal": 1})


async def test_search_parses_results_and_converts_seconds_to_hours(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path == "/api/search/site/init":
            return _token()
        if request.url.path == "/api/search/site":
            return _search_payload([
                {"game_id": 1, "game_name": "Some Game", "game_alias": "",
                 "comp_main": 5 * 3600, "comp_plus": int(6.5 * 3600), "comp_100": 7 * 3600},
                {"game_id": 2, "game_name": "Some Game: Definitive Edition", "game_alias": "",
                 "comp_main": 10 * 3600, "comp_plus": None, "comp_100": 0},
            ])
        return httpx.Response(404)

    _install_transport(monkeypatch, handler)
    results = await HLTBClient().search("Some Game")

    assert [r.game_id for r in results] == [1, 2]
    first, second = results
    assert first.main_story == 5.0 and first.main_extra == 6.5 and first.completionist == 7.0
    assert second.main_extra is None and second.completionist is None
    # Similarity ranks the exact name above the edition suffix.
    assert first.similarity > second.similarity
    best = max(results, key=lambda r: r.similarity)
    assert best.game_name == "Some Game"
    # The search POST carried the token header and the split search terms.
    search_req = seen[-1]
    assert search_req.headers["x-auth-token"] == "tok"
    body = json.loads(search_req.content)
    assert body["searchType"] == "games"
    assert body["searchTerms"] == ["Some", "Game"]


async def test_init_skips_non_json_challenge_page_and_falls_back_to_legacy(monkeypatch):
    paths = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/api/search/site/init":
            return _html_challenge(request)  # current behavior of the newest route
        if request.url.path == "/api/bleed/init":
            return _token("legacy-tok")
        if request.url.path == "/api/bleed":
            return _search_payload([{"game_id": 9, "game_name": "Some Game", "comp_main": 3600}])
        return httpx.Response(404)

    _install_transport(monkeypatch, handler)
    results = await HLTBClient().search("Some Game")

    assert paths == ["/api/search/site/init", "/api/bleed/init", "/api/bleed"]
    assert results is not None and results[0].game_id == 9


async def test_search_returns_none_when_every_init_endpoint_fails(monkeypatch):
    posted = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            posted.append(request.url.path)
        return _html_challenge(request)

    _install_transport(monkeypatch, handler)
    assert await HLTBClient().search("Some Game") is None
    assert posted == [], "no search POST may be made without a token"


async def test_search_returns_none_on_error_status_and_empty_list_on_no_match(monkeypatch):
    state = {"fail": True}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/init"):
            return _token()
        if state["fail"]:
            return httpx.Response(500)
        return _search_payload([])

    _install_transport(monkeypatch, handler)
    client = HLTBClient()
    assert await client.search("Some Game") is None, "HTTP 500 = request failed, retryable"
    state["fail"] = False
    assert await client.search("Some Game") == [], "200 with empty data = genuine no-match"


async def test_auth_token_is_fetched_once_and_cached_across_searches(monkeypatch):
    init_calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/init"):
            init_calls.append(request.url.path)
            return _token()
        return _search_payload([])

    _install_transport(monkeypatch, handler)
    client = HLTBClient()
    await client.search("Game One")
    await client.search("Game Two")
    assert init_calls == ["/api/search/site/init"], "init is rate-limited; one token per client"


async def test_403_refetches_token_once_then_retries(monkeypatch):
    inits = []
    searches = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/init"):
            inits.append(request.url.path)
            return _token(f"tok-{len(inits)}")
        searches.append(request)
        if len(searches) == 1:
            return httpx.Response(403)
        return _search_payload([{"game_id": 3, "game_name": "Some Game", "comp_main": 7200}])

    _install_transport(monkeypatch, handler)
    results = await HLTBClient().search("Some Game")

    assert len(inits) == 2 and len(searches) == 2
    assert searches[0].headers["x-auth-token"] == "tok-1"
    assert searches[1].headers["x-auth-token"] == "tok-2"
    assert results is not None and results[0].main_story == 2.0


async def test_persistent_403_gives_up_as_a_failed_request(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/init"):
            return _token()
        return httpx.Response(403)

    _install_transport(monkeypatch, handler)
    assert await HLTBClient().search("Some Game") is None


async def test_hp_key_val_pair_is_echoed_in_header_and_payload(monkeypatch):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/init"):
            return _token("tok", hpKey="hp", hpVal="secret")
        seen.append(request)
        return _search_payload([])

    _install_transport(monkeypatch, handler)
    assert await HLTBClient().search("Some Game") == []
    req = seen[0]
    assert req.headers["x-hp-key"] == "hp"
    assert req.headers["x-hp-val"] == "secret"
    assert json.loads(req.content)["hp"] == "secret"


async def test_empty_name_is_a_failed_request(monkeypatch):
    _install_transport(monkeypatch, lambda request: httpx.Response(500))
    assert await HLTBClient().search("") is None


class _FakeBrowserTransport:
    """Stand-in for the headless-Chromium transport: answers JSON like the
    real site does once the browser session has passed the Fastly challenge."""

    def __init__(self, data):
        self.data = data
        self.gets = []
        self.posts = []

    async def get(self, path, params, headers):
        self.gets.append(path)
        if path == "/api/search/site/init":
            return 200, json.dumps({"token": "browser-tok"})
        return 404, ""

    async def post(self, path, headers, payload):
        self.posts.append((path, headers, payload))
        return 200, json.dumps({"data": self.data, "count": len(self.data)})


def _install_browser(monkeypatch, transport):
    monkeypatch.setattr(hltb, "_browser_available", lambda: True)

    async def _get():
        return transport

    monkeypatch.setattr(hltb, "_get_browser_transport", _get)


async def test_challenge_on_httpx_falls_back_to_browser_transport(monkeypatch):
    # Plain HTTP only ever sees the Fastly challenge page (200 text/html);
    # the client must switch to the headless browser and succeed there.
    _install_transport(monkeypatch, _html_challenge)
    fake = _FakeBrowserTransport([{"game_id": 5, "game_name": "Some Game", "comp_main": 3600}])
    _install_browser(monkeypatch, fake)

    results = await HLTBClient().search("Some Game")

    assert fake.gets == ["/api/search/site/init"]
    assert len(fake.posts) == 1
    path, headers, payload = fake.posts[0]
    assert path == "/api/search/site"
    assert headers["x-auth-token"] == "browser-tok"
    assert payload["searchTerms"] == ["Some", "Game"]
    assert results is not None and results[0].game_id == 5 and results[0].main_story == 1.0


async def test_challenge_on_search_post_switches_transport_and_retries(monkeypatch):
    # httpx gets a token fine, but the search POST comes back as the challenge
    # page: the client must redo auth+search over the browser transport.
    state = {"posts": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/init"):
            return _token("httpx-tok")
        state["posts"] += 1
        return _html_challenge(request)

    _install_transport(monkeypatch, handler)
    fake = _FakeBrowserTransport([{"game_id": 7, "game_name": "Some Game", "comp_100": 7200}])
    _install_browser(monkeypatch, fake)

    results = await HLTBClient().search("Some Game")

    assert state["posts"] == 1, "httpx POST is tried once before switching"
    assert fake.posts and fake.posts[0][1]["x-auth-token"] == "browser-tok"
    assert results is not None and results[0].completionist == 2.0


async def test_no_fallback_when_browser_unavailable(monkeypatch, caplog):
    # Playwright missing (e.g. slim local install): challenge everywhere -> None.
    _install_transport(monkeypatch, _html_challenge)
    with caplog.at_level(logging.WARNING, logger="app.hltb"):
        assert await HLTBClient().search("Some Game") is None


# --------------------------------------------------------------------------
# Enrichment job failure handling (client faked, DB faked)
# --------------------------------------------------------------------------


def _entry(name, similarity, main=None, extra=None, complete=None):
    """One search result (only the fields the job reads)."""
    return SimpleNamespace(
        game_name=name,
        similarity=similarity,
        main_story=main,
        main_extra=extra,
        completionist=complete,
    )


def _patch_client(monkeypatch, results):
    """Replace HLTBClient with a canned-response fake; returns the queries it saw."""
    searches = []

    class _FakeClient:
        async def search(self, name):
            searches.append(name)
            return results

    monkeypatch.setattr("app.hltb.HLTBClient", _FakeClient)
    return searches


def _fake_pool():
    """Pool stand-in whose connection() is an async context manager."""
    pool = SimpleNamespace(checkouts=0)

    @contextlib.asynccontextmanager
    async def connection():
        pool.checkouts += 1
        yield SimpleNamespace()  # fake connection: _fetch/update_hltb are stubbed

    pool.connection = connection
    return pool


def _install(monkeypatch, results, rows=None):
    """Point _enrich_hltb at fakes; returns the queries searched and the writes made."""
    searches = _patch_client(monkeypatch, results)
    updates = []
    pool = _fake_pool()
    if rows is None:
        rows = [{"id": 1, "name": "Some Game", "canonical_game_id": None}]

    async def fake_get_pool():
        return pool

    async def fake_fetch(conn, sql, *args):
        return rows

    async def fake_update_hltb(conn, game_id, main, extra, complete):
        updates.append((game_id, main, extra, complete))

    async def fake_copy(conn):
        return None

    monkeypatch.setattr(jobs, "get_pool", fake_get_pool)
    monkeypatch.setattr(jobs, "_fetch", fake_fetch)
    monkeypatch.setattr(jobs, "update_hltb", fake_update_hltb)
    monkeypatch.setattr(jobs, "copy_hltb_within_decks", fake_copy)
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    return searches, updates, pool


async def test_failed_request_leaves_the_row_null_so_the_next_run_retries(monkeypatch, caplog):
    # None is how the client reports "the request failed" (site changed,
    # blocked, offline). Stamping -1 would retire the game for good.
    searches, updates, pool = _install(monkeypatch, None)

    with caplog.at_level(logging.WARNING, logger="app.jobs"):
        await jobs._enrich_hltb()

    assert searches == ["Some Game"]
    assert updates == [], "a failed request must not write a no-match verdict"
    assert pool.checkouts == 1, "only the SELECT may reach the database"
    assert "left NULL" in caplog.text


async def test_genuine_no_match_still_stamps_minus_one(monkeypatch):
    # [] means HLTB answered and had nothing: that verdict is meant to stick,
    # otherwise every unmatched game is re-queried on every run.
    searches, updates, _ = _install(monkeypatch, [])

    await jobs._enrich_hltb()

    assert searches == ["Some Game"]
    assert updates == [(1, -1, None, None)]


async def test_best_similarity_match_is_stored_as_float_hours(monkeypatch):
    _, updates, _ = _install(monkeypatch, [
        _entry("Some Game", 0.42, main=5, extra=6, complete=7),
        _entry("Some Game: Definitive Edition", 0.97, main=10, extra=20.5, complete=30),
    ])

    await jobs._enrich_hltb()

    assert updates == [(1, 10.0, 20.5, 30.0)]
    game_id, main, extra, complete = updates[0]
    assert game_id == 1
    assert all(isinstance(v, float) for v in (main, extra, complete))


@pytest.mark.parametrize("main_story", [None, 0])
async def test_match_without_a_main_story_stamps_minus_one_and_keeps_the_rest(monkeypatch, main_story):
    _, updates, _ = _install(monkeypatch, [
        _entry("Some Game", 0.9, main=main_story, extra=12, complete=18),
    ])

    await jobs._enrich_hltb()

    assert updates == [(1, -1, 12.0, 18.0)]


async def test_one_lookup_per_deck_writes_every_member_row(monkeypatch):
    # Two platform entries of the same canonical game: one search, both rows written.
    searches, updates, _ = _install(
        monkeypatch,
        [_entry("Some Game", 0.9, main=10, extra=15, complete=20)],
        rows=[
            {"id": 1, "name": "Some Game", "canonical_game_id": 7},
            {"id": 2, "name": "Some Game", "canonical_game_id": 7},
        ],
    )

    await jobs._enrich_hltb()

    assert searches == ["Some Game"]
    assert sorted(u[0] for u in updates) == [1, 2]
    assert all(u[1:] == (10.0, 15.0, 20.0) for u in updates)


async def test_a_failed_deck_lookup_leaves_every_member_null(monkeypatch):
    searches, updates, _ = _install(
        monkeypatch,
        None,
        rows=[
            {"id": 1, "name": "Some Game", "canonical_game_id": 7},
            {"id": 2, "name": "Some Game", "canonical_game_id": 7},
        ],
    )

    await jobs._enrich_hltb()

    assert searches == ["Some Game"]
    assert updates == []


async def test_admin_hltb_test_reports_a_failed_request_separately_from_no_match(monkeypatch):
    from app.routers.admin import hltb_test

    _patch_client(monkeypatch, None)
    failed = await hltb_test(name="Some Game (PC)", admin={})
    assert failed == {"error": "request failed", "name": "Some Game (PC)", "searched": "Some Game"}

    _patch_client(monkeypatch, [])
    empty = await hltb_test(name="Some Game (PC)", admin={})
    assert empty == {"error": "no results", "name": "Some Game (PC)", "searched": "Some Game"}

    _patch_client(monkeypatch, [_entry("Some Game", 0.9, main=10, extra=15, complete=20)])
    hit = await hltb_test(name="Some Game (PC)", admin={})
    assert hit["matched"] == "Some Game"
    assert hit["main_story"] == 10
