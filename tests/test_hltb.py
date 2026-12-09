"""
Tests for app/hltb.py's name cleanup — strips noise that store listings
(Xbox in particular) add but HowLongToBeat's own catalog doesn't use, without
touching edition words that can denote a genuinely distinct HLTB entry.

Plus the enrichment job's failure handling: howlongtobeatpy returns None when
the request itself failed and [] when it genuinely matched nothing. Both used
to be stamped as "no match" (-1 in hltb_main), which is a permanent verdict —
the enrichment only re-queries hltb_main IS NULL rows — so a transient outage
or a site-side API change silently retired every game. Only [] may write -1.
"""

import contextlib
import logging
from types import SimpleNamespace

import howlongtobeatpy
import pytest

from app import config, jobs
from app.hltb import clean_name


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


def _entry(name, similarity, main=None, extra=None, complete=None):
    """One howlongtobeatpy search result (only the fields the job reads)."""
    return SimpleNamespace(
        game_name=name,
        similarity=similarity,
        main_story=main,
        main_extra=extra,
        completionist=complete,
    )


def _patch_howlongtobeat(monkeypatch, results):
    """Replace the library with a canned-response fake; returns the queries it saw."""
    searches = []

    class _FakeHowLongToBeat:
        def __init__(self, similarity_threshold=0.0):
            self.similarity_threshold = similarity_threshold

        async def async_search(self, name):
            searches.append(name)
            return results

    monkeypatch.setattr(howlongtobeatpy, "HowLongToBeat", _FakeHowLongToBeat)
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


def _install(monkeypatch, results):
    """Point _enrich_hltb at fakes; returns the queries searched and the writes made."""
    searches = _patch_howlongtobeat(monkeypatch, results)
    updates = []
    pool = _fake_pool()

    async def fake_get_pool():
        return pool

    async def fake_fetch(conn, sql, *args):
        return [{"id": 1, "name": "Some Game"}]

    async def fake_update_hltb(conn, game_id, main, extra, complete):
        updates.append((game_id, main, extra, complete))

    monkeypatch.setattr(jobs, "get_pool", fake_get_pool)
    monkeypatch.setattr(jobs, "_fetch", fake_fetch)
    monkeypatch.setattr(jobs, "update_hltb", fake_update_hltb)
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)
    return searches, updates, pool


async def test_failed_request_leaves_the_row_null_so_the_next_run_retries(monkeypatch, caplog):
    # None is how howlongtobeatpy reports "the request failed" (site changed,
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


async def test_admin_hltb_test_reports_a_failed_request_separately_from_no_match(monkeypatch):
    from app.routers.admin import hltb_test

    _patch_howlongtobeat(monkeypatch, None)
    failed = await hltb_test(name="Some Game (PC)", admin={})
    assert failed == {"error": "request failed", "name": "Some Game (PC)", "searched": "Some Game"}

    _patch_howlongtobeat(monkeypatch, [])
    empty = await hltb_test(name="Some Game (PC)", admin={})
    assert empty == {"error": "no results", "name": "Some Game (PC)", "searched": "Some Game"}

    _patch_howlongtobeat(monkeypatch, [_entry("Some Game", 0.9, main=10, extra=15, complete=20)])
    hit = await hltb_test(name="Some Game (PC)", admin={})
    assert hit["matched"] == "Some Game"
    assert hit["main_story"] == 10
