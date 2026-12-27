"""
Unit tests for the app.services layer — no HTTP, no database.

Services own the pool and call the app.db query functions, so these tests
monkeypatch a fake pool into the service module plus canned results on the
app.db modules, and assert the response shaping. They complement the
DB-backed endpoint tests (tests/test_statistics.py etc.), which exercise the
same services end to end through HTTP.
"""

import ast
import re

from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from app import guide_links
from app import milestones as milestones_def
from app.db.queries import admin as admin_db
from app.db.queries import games as games_db
from app.db.queries import statistics as stat_db
from app.db.repositories import achievements as ach_db
from app.db.repositories import canonical as canonical_repo
from app.db.repositories import games as games_repo
from app.db.repositories import users as users_db
from app.platforms import exophase
from app.services import ServiceError
from app.services import enrichment as enrichment_service
from app.services import games as games_service
from app.services import statistics as stats_service


class _FakeSyncService:
    """Stand-in for app.sync.SyncService carrying pre-recorded unlock events."""

    def __init__(self, events: list[dict]):
        self._events = events

    def events_for(self, user_ids) -> list[dict]:
        ids = set(user_ids)
        return [e for e in self._events if e["user_id"] in ids]


class _FakeConn:
    """Stand-in connection: the patched query functions never touch it."""


class _FakePool:
    def connection(self):
        class _CM:
            async def __aenter__(self):
                return _FakeConn()

            async def __aexit__(self, *exc):
                return False

        return _CM()


def _patch_pool(monkeypatch, module):
    async def _get_pool():
        return _FakePool()

    monkeypatch.setattr(module, "get_pool", _get_pool)


# ── SQL containment (issue #100 acceptance criterion) ────────────────────────

def test_no_sql_outside_app_db():
    """Every SQL statement lives in app/db (the rule in app/db/__init__.py).

    Enforced on the AST, not by grep: a line-based ``conn.execute``/``cursor()``
    pattern missed the regression shape that actually existed before #100 —
    app/guide_links.py called ``await fetchrow(conn, "SELECT …")``. Outside
    app/db there must be no call named execute/fetch/fetchrow/cursor, and no
    string literal that starts like a SQL statement (keyword head plus a
    clause keyword — prose such as "select at least two games" stays legal).
    """
    app_dir = Path(__file__).resolve().parent.parent / "app"
    sql_head = re.compile(
        r"\s*(select|insert|update|delete|create|drop|alter|truncate|grant|revoke)\b",
        re.IGNORECASE,
    )
    sql_clause = re.compile(
        r"\b(from|where|set|values|into|table|join|like|returning)\b",
        re.IGNORECASE,
    )
    db_calls = {"execute", "fetch", "fetchrow", "cursor"}
    offenders = []
    for path in sorted(app_dir.rglob("*.py")):
        if path.relative_to(app_dir).parts[0] == "db":
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.Call):
                func = node.func
                name = (
                    func.attr if isinstance(func, ast.Attribute)
                    else func.id if isinstance(func, ast.Name)
                    else None
                )
                if name in db_calls:
                    if isinstance(func, ast.Attribute) and name in ("fetch", "fetchrow"):
                        receiver = func.value
                        if not (isinstance(receiver, ast.Name) and receiver.id == "db"):
                            # fetch/fetchrow are module-level functions in app.db:
                            # a bare ``fetch(conn, ...)`` or ``db.fetch(...)`` is a
                            # db call, a same-named method on anything else is not —
                            # Platform.fetch() in app/platforms/base.py is the #102
                            # HTTP-fetch seam. execute/cursor are connection/cursor
                            # methods and stay flagged on any receiver.
                            continue
                    offenders.append(f"{path}:{node.lineno}: {name}() call")
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                if sql_head.match(node.value) and sql_clause.search(node.value):
                    offenders.append(f"{path}:{node.lineno}: SQL string literal")
    assert offenders == []


# ── statistics service ───────────────────────────────────────────────────────

_USER = {"id": 1, "share_stats": True}


@pytest.fixture
def stats_pool(monkeypatch):
    _patch_pool(monkeypatch, stats_service)


async def test_get_statistics_shapes_all_panels(stats_pool, monkeypatch):
    monkeypatch.setattr(stat_db, "get_statistics_general", returning({
        "unlocked": 10, "locked": 5, "games_total": 4, "mastered": 1, "finished": 1,
        "avg_completion": 55.5, "absolute_completion": 40.0, "active_games": 2, "untouched_games": 1,
    }))
    monkeypatch.setattr(stat_db, "get_statistics_daily_max", returning({"cnt": 3}))
    monkeypatch.setattr(stat_db, "get_statistics_monthly_max", returning({"cnt": 9}))
    monkeypatch.setattr(stat_db, "get_statistics_rarity", returning([{"tier": "Common", "cnt": 8}]))
    monkeypatch.setattr(stat_db, "get_statistics_completion_dist", returning([{"bracket": "1-25%", "cnt": 2}]))
    monkeypatch.setattr(stat_db, "get_statistics_platform_earned", returning([{"platform": "steam", "earned": 10}]))
    monkeypatch.setattr(stat_db, "get_statistics_progression", returning([
        {"month": date(2026, 1, 1), "cnt": 3}, {"month": date(2026, 2, 1), "cnt": 4},
    ]))
    monkeypatch.setattr(stat_db, "get_statistics_points_progression", returning([
        {"month": date(2026, 1, 1), "pts": 10}, {"month": date(2026, 2, 1), "pts": 20},
    ]))
    monkeypatch.setattr(stat_db, "get_statistics_on_this_day", returning([
        {"unlocked_at": datetime(2020, 6, 15, 12, 0), "ach_name": "Old", "ach_icon": "i",
         "game_name": "G", "platform": "steam"},
    ]))
    monkeypatch.setattr(stat_db, "get_statistics_best_day", returning({"day": date(2026, 1, 2)}))
    monkeypatch.setattr(stat_db, "get_statistics_best_month", returning({"month": date(2026, 1, 1), "cnt": 9}))
    monkeypatch.setattr(stat_db, "get_statistics_streak", returning(
        {"days": 3, "start": date(2026, 1, 1), "finish": date(2026, 1, 3)}))

    result = await stats_service.get_statistics(_USER)

    assert result["general"]["daily_max"] == 3
    assert result["general"]["best_streak_days"] == 3
    assert result["general"]["best_day"] == date(2026, 1, 2)
    # running totals accumulate across months
    assert result["progression"] == [
        {"month": date(2026, 1, 1), "cnt": 3, "total": 3},
        {"month": date(2026, 2, 1), "cnt": 4, "total": 7},
    ]
    assert result["points_progression"][-1]["total"] == 30
    assert result["progression_years"] == [2026]
    # missing brackets are filled with 0, in canonical order
    assert [b["bracket"] for b in result["completion_dist"]] == ["0%", "1-25%", "26-50%", "51-75%", "76-99%", "100%"]
    assert result["completion_dist"][1]["cnt"] == 2
    assert result["completion_dist"][0]["cnt"] == 0
    assert result["on_this_day"][0]["years_ago"] == date.today().year - 2020
    assert result["rarity"] == [{"tier": "Common", "cnt": 8}]
    assert result["platforms"] == [{"platform": "steam", "earned": 10}]


async def test_get_statistics_tolerates_null_aggregates(stats_pool, monkeypatch):
    """Empty library: the SUM/ROUND aggregates come back None and must become 0/None."""
    general = {
        "unlocked": 0, "locked": 0, "games_total": 0, "mastered": 0, "finished": 0,
        "avg_completion": None, "absolute_completion": None, "active_games": 0, "untouched_games": 0,
    }
    monkeypatch.setattr(stat_db, "get_statistics_general", returning(general))
    for name in ("get_statistics_daily_max", "get_statistics_monthly_max", "get_statistics_best_day",
                 "get_statistics_best_month", "get_statistics_streak"):
        monkeypatch.setattr(stat_db, name, returning(None))
    for name in ("get_statistics_rarity", "get_statistics_completion_dist", "get_statistics_platform_earned",
                 "get_statistics_progression", "get_statistics_points_progression", "get_statistics_on_this_day"):
        monkeypatch.setattr(stat_db, name, returning([]))

    result = await stats_service.get_statistics(_USER)

    assert result["general"]["daily_max"] == 0
    assert result["general"]["best_day"] is None
    assert result["general"]["best_streak_days"] == 0
    assert result["progression"] == []
    assert result["progression_years"] == []


async def test_get_milestones_reached_next_and_points(stats_pool, monkeypatch):
    monkeypatch.setattr(stat_db, "get_milestone_totals", returning({"unlocked": 1200, "mastered": 12}))

    # Expectations derive from the milestone tables themselves, so editing
    # app/milestones.py doesn't break this response-shaping test.
    ach_thresholds = [t for t, _ in milestones_def.ACHIEVEMENT_MILESTONES if t <= 1200]
    mas_thresholds = [t for t, _ in milestones_def.MASTERED_MILESTONES if t <= 12]
    ach_tiers = dict(milestones_def.ACHIEVEMENT_MILESTONES)
    mas_tiers = dict(milestones_def.MASTERED_MILESTONES)
    ach_next = next(t for t, _ in milestones_def.ACHIEVEMENT_MILESTONES if t > 1200)
    mas_next = next(t for t, _ in milestones_def.MASTERED_MILESTONES if t > 12)

    async def fake_unlocks(conn, user_id, thresholds):
        assert thresholds == ach_thresholds
        return [
            {"n": ach_thresholds[0], "unlocked_at": datetime(2025, 3, 1), "achievement_name": "A-first",
             "game_name": "G1", "platform": "steam", "icon_url": "i1"},
            {"n": ach_thresholds[-1], "unlocked_at": datetime(2026, 1, 1), "achievement_name": "A-last",
             "game_name": "G2", "platform": "xbox", "icon_url": "i2"},
        ]

    async def fake_mastered(conn, user_id, thresholds):
        assert thresholds == mas_thresholds
        return [
            {"n": n, "reached_at": datetime(2026, 1, 1), "game_name": f"G{n}",
             "platform": "steam", "icon_url": None}
            for n in mas_thresholds
        ]

    monkeypatch.setattr(stat_db, "list_milestone_unlocks", fake_unlocks)
    monkeypatch.setattr(stat_db, "list_milestone_mastered", fake_mastered)

    result = await stats_service.get_milestones(_USER)

    ach = result["achievements"]
    # reached lists newest threshold first; milestones without a timestamped
    # crossing point still appear, just without the detail fields
    assert [m["threshold"] for m in ach["reached"]] == list(reversed(ach_thresholds))
    assert ach["reached"][1]["reached_at"] is None
    assert ach["reached"][1]["achievement_name"] is None
    assert ach["reached"][0]["achievement_name"] == "A-last"
    assert ach["next"] == {
        "threshold": ach_next, "current": 1200, "remaining": ach_next - 1200,
        "tier": ach_tiers[ach_next], "points": milestones_def.achievement_milestone_points(ach_next),
    }
    assert ach["points_earned"] == sum(milestones_def.achievement_milestone_points(t) for t in ach_thresholds)

    mas = result["mastered"]
    assert [m["threshold"] for m in mas["reached"]] == list(reversed(mas_thresholds))
    assert mas["next"] == {
        "threshold": mas_next, "current": 12, "remaining": mas_next - 12,
        "tier": mas_tiers[mas_next], "points": milestones_def.mastered_milestone_points(mas_next),
    }
    assert mas["points_earned"] == sum(milestones_def.mastered_milestone_points(t) for t in mas_thresholds)


async def test_get_chase_list_uses_caps_and_returns_rows(stats_pool, monkeypatch):
    captured = {}

    async def fake_chase(conn, user_id, recent_games, per_game, total):
        captured.update(recent_games=recent_games, per_game=per_game, total=total, user_id=user_id)
        return [{"id": 9, "name": "Rare one"}]

    monkeypatch.setattr(stat_db, "get_chase_list", fake_chase)

    result = await stats_service.get_chase_list(_USER)

    assert result == [{"id": 9, "name": "Rare one"}]
    assert captured == {"recent_games": 5, "per_game": 2, "total": 8, "user_id": 1}


async def test_get_activity_computes_streaks(stats_pool, monkeypatch):
    today = date.today()
    days = [today - timedelta(days=4), today - timedelta(days=2), today - timedelta(days=1), today]
    monkeypatch.setattr(stat_db, "get_activity_heatmap", returning([{"day": d, "cnt": 1} for d in days]))
    monkeypatch.setattr(stat_db, "get_activity_playtime_total", returning({"total": 42}))
    monkeypatch.setattr(stat_db, "get_activity_feed", returning([
        {"platform_game_id": 1, "name": "G1", "platform": "steam",
         "sgdb_cover_url": None, "igdb_cover_url": "igdb.png", "icon_url": "icon.png",
         "day": today, "cnt": 2, "icons": None},
        {"platform_game_id": 2, "name": "G2", "platform": "xbox",
         "sgdb_cover_url": "sgdb.png", "igdb_cover_url": None, "icon_url": None,
         "day": today - timedelta(days=1), "cnt": 1, "icons": ["a.png"]},
    ]))

    result = await stats_service.get_activity(_USER)

    # gap at today-3: longest run is today-2..today, and today counts as "current"
    assert result["longest_streak"] == 3
    assert result["current_streak"] == 3
    assert result["total_playtime_minutes"] == 42
    assert len(result["heatmap"]) == 4
    # cover falls back sgdb -> igdb -> icon; icons defaults to []
    assert result["feed"][0]["cover_url"] == "igdb.png"
    assert result["feed"][0]["icons"] == []
    assert result["feed"][1]["cover_url"] == "sgdb.png"


async def test_get_family_activity_filters_to_visible_and_since(stats_pool, monkeypatch):
    monkeypatch.setattr(users_db, "list_visible_users", returning([
        {"id": 1, "username": "me", "display_name": "Me", "avatar_url": None},
        {"id": 2, "username": "kid", "display_name": "Kiddo", "avatar_url": "a.png"},
    ]))
    sync = _FakeSyncService([
        {"user_id": 1, "unlocked_at": "2026-01-02T00:00:00Z", "achievement_name": "mine"},
        {"user_id": 2, "unlocked_at": "2026-01-01T00:00:00Z", "achievement_name": "theirs"},
        {"user_id": 3, "unlocked_at": "2026-01-03T00:00:00Z", "achievement_name": "hidden"},
    ])

    result = await stats_service.get_family_activity(_USER, sync, since="2026-01-01T12:00:00Z")

    assert result["you_share"] is True
    assert len(result["events"]) == 1
    event = result["events"][0]
    assert event["user_id"] == 1
    assert event["is_you"] is True
    assert event["username"] == "me"
    assert event["achievement_name"] == "mine"


async def test_get_platform_game_stats_passthrough(stats_pool, monkeypatch):
    async def fake_rows(conn, user_id, platform):
        assert (user_id, platform) == (1, "steam")
        return [{"platform_game_id": 5, "name": "G"}]

    monkeypatch.setattr(stat_db, "get_statistics_platform_games", fake_rows)
    assert await stats_service.get_platform_game_stats(_USER, "steam") == [{"platform_game_id": 5, "name": "G"}]


# ── games service ────────────────────────────────────────────────────────────

@pytest.fixture
def games_pool(monkeypatch):
    _patch_pool(monkeypatch, games_service)


async def test_get_games_page_builds_deck_and_game_items(games_pool, monkeypatch):
    deck_row = {
        "gkey": 7, "canonical_game_id": 100, "canonical_name": "Hades", "name": "Hades (Steam)",
        "icon_url": "icon.png", "sgdb_cover_url": "sgdb.png", "g_play": 60, "g_pct": 50.0,
        "rn": 1, "raw_name": "hades",
    }
    game_row = {"gkey": 0, "platform_game_id": 55, "name": "Celeste", "g_pct": 100.0, "rn": 2, "raw_name": "celeste"}

    async def fake_page(conn, user_id, **kw):
        assert kw == {"sort": "recent", "platform": None, "console": None, "search": None,
                      "completion": None, "page": 1, "page_size": 20}
        return 2, [deck_row, game_row]

    async def fake_members(conn, user_id, gkeys):
        assert gkeys == [7]
        return [
            {"gkey": 7, "platform_game_id": 11, "name": "Hades Steam", "sgdb_cover_url": None},
            {"gkey": 7, "platform_game_id": 12, "name": "Hades EGS", "sgdb_cover_url": "cover2.png"},
        ]

    async def fake_progress(conn, user_id, gkeys):
        return [
            {"gkey": 7, "platform_game_id": 11, "achievement_id": 1, "name": "Ach One", "unlocked": True},
            {"gkey": 7, "platform_game_id": 12, "achievement_id": 2, "name": "Ach One", "unlocked": False},
            {"gkey": 7, "platform_game_id": 12, "achievement_id": 3, "name": "Ach Two", "unlocked": False},
        ]

    monkeypatch.setattr(games_db, "get_games_page", fake_page)
    monkeypatch.setattr(games_db, "get_deck_members", fake_members)
    monkeypatch.setattr(games_db, "get_deck_progress_rows", fake_progress)

    result = await games_service.get_games_page(
        _USER, sort="recent", platform=None, console=None, search=None,
        completion=None, page=1, page_size=20,
    )

    assert result["total"] == 2 and result["page"] == 1 and result["page_size"] == 20
    deck, game = result["games"]
    assert deck["type"] == "deck"
    assert deck["canonical_game_id"] == 100
    assert deck["name"] == "Hades"  # canonical name wins over the row's
    assert deck["playtime_minutes"] == 60
    assert deck["completion_pct"] == 50.0
    # a member without its own cover inherits the first cover found
    assert deck["cover_url"] == "cover2.png"
    # merged progress: the duplicate "Ach One" counts once
    assert deck["progress"] == {"earned": 1, "total": 2, "pct": 50.0}
    assert [m["platform_game_id"] for m in deck["members"]] == [11, 12]
    assert all(m["type"] == "game" for m in deck["members"])
    # deck helper columns never leak into member items
    assert all("gkey" not in m and "rn" not in m for m in deck["members"])
    assert "gkey" not in deck and "rn" not in deck

    assert game["type"] == "game"
    assert game["name"] == "Celeste"
    assert "gkey" not in game and "rn" not in game and "raw_name" not in game


async def test_import_exophase_catalog_creates_only_missing(games_pool, monkeypatch):
    monkeypatch.setattr(games_repo, "get_xbox_platform_game", returning({"name": "Guitar Hero Hits"}))
    monkeypatch.setattr(games_repo, "list_raw_achievement_names", returning([{"name": "I Wanna Rock"}]))
    monkeypatch.setattr(games_repo, "list_xbox_owner_ids", returning([11, 12]))

    async def fake_awards(self, exo_slug, page_type="achievements"):
        assert exo_slug == "guitar-hero-hits-xbox-360"
        return [
            {"name": "I Wanna Rock", "description": "d0", "icon": "i0", "points": "5", "rarity_pct": "50.0"},
            {"name": "New Ach!", "description": "d1", "icon": "i1", "points": "15", "rarity_pct": "30.1"},
        ]

    monkeypatch.setattr(exophase.ExophaseService, "fetch_game_page_awards", fake_awards)
    upserts, user_rows = [], []

    async def fake_upsert_ach(conn, pg_id, synth_id, name, desc, icon, points, rarity):
        upserts.append((pg_id, synth_id, name, desc, icon, points, rarity))
        return 99

    async def fake_upsert_user(conn, linked_id, ach_id, unlocked, unlocked_at):
        user_rows.append((linked_id, ach_id, unlocked, unlocked_at))

    monkeypatch.setattr(ach_db, "upsert_achievement", fake_upsert_ach)
    monkeypatch.setattr(ach_db, "upsert_user_achievement", fake_upsert_user)

    result = await games_service.import_exophase_catalog(900)

    assert result == {
        "game_name": "Guitar Hero Hits",
        "exo_slug": "guitar-hero-hits-xbox-360",
        "awards_found": 2,
        "achievements_created": 1,
    }
    # the already-synced "I Wanna Rock" is skipped; only the new one is inserted
    assert upserts == [(900, "exo-new-ach", "New Ach!", "d1", "i1", 15, 30.1)]
    # ...and attached as locked to every real owner
    assert user_rows == [(11, 99, False, None), (12, 99, False, None)]


async def test_import_exophase_catalog_falls_back_to_alt_title(games_pool, monkeypatch):
    monkeypatch.setattr(games_repo, "get_xbox_platform_game", returning({"name": "Halo 3"}))
    monkeypatch.setattr(games_repo, "list_raw_achievement_names", returning([]))
    monkeypatch.setattr(games_repo, "list_xbox_owner_ids", returning([11]))

    tried = []

    async def fake_awards(self, exo_slug, page_type="achievements"):
        tried.append(exo_slug)
        return [{"name": "A", "description": None, "icon": None, "points": None, "rarity_pct": None}] if "alt" in exo_slug else []

    monkeypatch.setattr(exophase.ExophaseService, "fetch_game_page_awards", fake_awards)
    monkeypatch.setattr(ach_db, "upsert_achievement", returning(1))
    monkeypatch.setattr(ach_db, "upsert_user_achievement", returning(None))

    result = await games_service.import_exophase_catalog(900, alt_title="Halo 3: ODST Alt")

    assert tried == ["halo-3-xbox-360", "halo-3-odst-alt-xbox-360"]
    assert result["exo_slug"] == "halo-3-odst-alt-xbox-360"
    assert result["achievements_created"] == 1


async def test_import_exophase_catalog_errors(games_pool, monkeypatch):
    monkeypatch.setattr(games_repo, "get_xbox_platform_game", returning(None))
    with pytest.raises(ServiceError) as err:
        await games_service.import_exophase_catalog(1)
    assert err.value.status_code == 404

    monkeypatch.setattr(games_repo, "get_xbox_platform_game", returning({"name": "G"}))
    monkeypatch.setattr(games_repo, "list_raw_achievement_names", returning([]))
    monkeypatch.setattr(games_repo, "list_xbox_owner_ids", returning([]))
    with pytest.raises(ServiceError) as err:
        await games_service.import_exophase_catalog(1)
    assert err.value.status_code == 409

    monkeypatch.setattr(games_repo, "list_xbox_owner_ids", returning([11]))
    monkeypatch.setattr(exophase.ExophaseService, "fetch_game_page_awards", returning([]))
    with pytest.raises(ServiceError) as err:
        await games_service.import_exophase_catalog(1, alt_title="Alt")
    assert err.value.status_code == 404
    assert "g-xbox-360" in err.value.detail and "alt-xbox-360" in err.value.detail


# ── enrichment service ───────────────────────────────────────────────────────

@pytest.fixture
def enrichment_pool(monkeypatch):
    _patch_pool(monkeypatch, enrichment_service)


async def test_import_exophase_icons_updates_and_creates(enrichment_pool, monkeypatch):
    monkeypatch.setattr(admin_db, "list_achievements_of_xbox_game_name",
                        returning([{"id": 5, "name": "Ach One"}, {"id": 6, "name": "Ach Two"}]))
    monkeypatch.setattr(admin_db, "get_xbox_game_id_by_name", returning({"id": 77}))
    monkeypatch.setattr(games_repo, "list_xbox_owner_ids", returning([11]))
    icons_set, created, user_rows = [], [], []

    async def fake_set_icon(conn, ach_id, url):
        icons_set.append((ach_id, url))

    async def fake_upsert_ach(conn, pg_id, synth_id, name, desc, icon, points, rarity):
        created.append((pg_id, synth_id, name, desc, icon, points, rarity))
        return 88

    async def fake_upsert_user(conn, linked_id, ach_id, unlocked, at):
        user_rows.append((linked_id, ach_id))

    monkeypatch.setattr(ach_db, "set_achievement_icon", fake_set_icon)
    monkeypatch.setattr(ach_db, "upsert_achievement", fake_upsert_ach)
    monkeypatch.setattr(ach_db, "upsert_user_achievement", fake_upsert_user)

    result = await enrichment_service.import_exophase_icons(
        "Some Game", {"Ach One": "http://i/1", "Brand New": "http://i/2"},
    )

    assert result == {"game_name": "Some Game", "achievements_found": 2, "icons_updated": 1, "achievements_created": 1}
    assert icons_set == [(5, "http://i/1")]
    assert created == [(77, "exo-brand-new", "Brand New", None, "http://i/2", None, None)]
    assert user_rows == [(11, 88)]


async def test_import_exophase_icons_unknown_game_404(enrichment_pool, monkeypatch):
    monkeypatch.setattr(admin_db, "list_achievements_of_xbox_game_name", returning([]))
    monkeypatch.setattr(admin_db, "list_xbox_platform_games", returning([{"id": 1, "name": "Other Game"}]))
    with pytest.raises(ServiceError) as err:
        await enrichment_service.import_exophase_icons("Nope", {"A": "http://i"})
    assert err.value.status_code == 404
    assert "Nope" in err.value.detail


# ── helpers ──────────────────────────────────────────────────────────────────

def returning(value):
    """An async callable that ignores its arguments and returns `value`."""
    async def _coro(*_a, **_k):
        return value

    return _coro


# ── games grouping and guide-link services ───────────────────────────────────

class _RecordingConn:
    def __init__(self):
        self.events = []
        self.commits = 0

    async def commit(self):
        self.commits += 1
        self.events.append("commit")


def _patch_pool_conn(monkeypatch, module, conn):
    class _Pool:
        def connection(self):
            class _CM:
                async def __aenter__(self):
                    return conn

                async def __aexit__(self, *exc):
                    return False

            return _CM()

    async def _get_pool():
        return _Pool()

    monkeypatch.setattr(module, "get_pool", _get_pool)


async def test_group_games_validates_and_commits(monkeypatch):
    conn = _RecordingConn()
    _patch_pool_conn(monkeypatch, games_service, conn)

    with pytest.raises(ServiceError) as err:
        await games_service.group_games(1, [5, 5])
    assert err.value.status_code == 400
    assert err.value.detail == "select at least two games"
    assert conn.commits == 0

    monkeypatch.setattr(games_repo, "owned_platform_game_ids", returning({3}))
    with pytest.raises(ServiceError) as err:
        await games_service.group_games(1, [5, 3])
    assert err.value.status_code == 404
    assert err.value.detail == "game not found"
    assert conn.commits == 0

    async def owned(conn_arg, user_id, ids):
        assert (user_id, ids) == (1, [3, 5])
        return {3, 5}

    async def fake_group(conn_arg, user_id, ids):
        assert conn_arg is conn
        assert (user_id, ids) == (1, [3, 5])
        conn.events.append("group")
        return 42

    monkeypatch.setattr(games_repo, "owned_platform_game_ids", owned)
    monkeypatch.setattr(canonical_repo, "group_games", fake_group)
    result = await games_service.group_games(1, [5, 3, 5])
    assert result == {"canonical_game_id": 42}
    assert conn.events == ["group", "commit"]


async def test_ungroup_games_checks_ownership_and_commits(monkeypatch):
    conn = _RecordingConn()
    _patch_pool_conn(monkeypatch, games_service, conn)
    monkeypatch.setattr(games_repo, "owned_platform_game_ids", returning(set()))
    with pytest.raises(ServiceError) as err:
        await games_service.ungroup_games(1, [3, 5])
    assert err.value.status_code == 404
    assert conn.commits == 0

    async def owned(conn_arg, user_id, ids):
        assert (user_id, ids) == (1, [3, 5])
        return {3, 5}

    async def fake_ungroup(conn_arg, ids):
        assert conn_arg is conn
        assert ids == [3, 5]
        conn.events.append("ungroup")

    monkeypatch.setattr(games_repo, "owned_platform_game_ids", owned)
    monkeypatch.setattr(canonical_repo, "ungroup_games", fake_ungroup)
    result = await games_service.ungroup_games(1, [5, 3, 3])
    assert result == {"ungrouped": 2}
    assert conn.events == ["ungroup", "commit"]


async def test_dismiss_grouping_suggestion_pairs_and_commit(monkeypatch):
    conn = _RecordingConn()
    _patch_pool_conn(monkeypatch, games_service, conn)
    monkeypatch.setattr(games_repo, "owned_platform_game_ids", returning(set()))
    with pytest.raises(ServiceError) as err:
        await games_service.dismiss_grouping_suggestion(1, [3, 5])
    assert err.value.status_code == 404
    assert conn.commits == 0

    async def owned_all(conn_arg, user_id, ids):
        assert (user_id, ids) == (1, [1, 2, 3])
        return {1, 2, 3}

    async def fake_dismiss(conn_arg, user_id, pairs):
        assert conn_arg is conn
        assert (user_id, pairs) == (1, [(1, 2), (1, 3), (2, 3)])
        conn.events.append("dismiss")

    monkeypatch.setattr(games_repo, "owned_platform_game_ids", owned_all)
    monkeypatch.setattr(canonical_repo, "dismiss_group_pairs", fake_dismiss)
    result = await games_service.dismiss_grouping_suggestion(1, [3, 1, 2, 1])
    assert result == {"dismissed": 3}
    assert conn.events == ["dismiss", "commit"]

    async def owned_one(conn_arg, user_id, ids):
        assert (user_id, ids) == (1, [1])
        return {1}

    async def unexpected_dismiss(*args):
        raise AssertionError("no pairs should be inserted")

    monkeypatch.setattr(games_repo, "owned_platform_game_ids", owned_one)
    monkeypatch.setattr(canonical_repo, "dismiss_group_pairs", unexpected_dismiss)
    result = await games_service.dismiss_grouping_suggestion(1, [1])
    assert result == {"dismissed": 0}
    assert conn.events == ["dismiss", "commit", "commit"]


async def test_grouping_suggestions_shapes_clusters_and_applies_dismissals(games_pool, monkeypatch):
    rows = [
        {"platform_game_id": 1, "canonical_game_id": None, "name": "Halo Wars", "igdb_id": None,
         "igdb_name": None, "aliases": []},
        {"platform_game_id": 2, "canonical_game_id": None, "name": "Halo Wars", "igdb_id": None,
         "igdb_name": None, "aliases": []},
        {"platform_game_id": 3, "canonical_game_id": None, "name": "Celeste", "igdb_id": None,
         "igdb_name": None, "aliases": []},
    ]
    monkeypatch.setattr(canonical_repo, "get_grouping_suggestion_rows", returning(rows))
    monkeypatch.setattr(canonical_repo, "list_dismissed_group_pairs", returning([]))

    result = await games_service.grouping_suggestions(1)

    assert result == {"suggestions": [{"games": [rows[0], rows[1]]}]}

    monkeypatch.setattr(canonical_repo, "list_dismissed_group_pairs",
                        returning([{"pg_a": 1, "pg_b": 2}]))
    assert await games_service.grouping_suggestions(1) == {"suggestions": []}


async def test_refresh_guide_links_404_and_order(games_pool, monkeypatch):
    events = []

    async def exists_404(conn, platform_game_id):
        events.append(("exists", platform_game_id))
        return False

    async def exists_ok(conn, platform_game_id):
        events.append(("exists", platform_game_id))
        return True

    async def fake_clear(conn, platform_game_id):
        events.append(("clear", platform_game_id))

    async def fake_refresh(platform_game_id):
        events.append(("refresh", platform_game_id))

    async def fake_url(conn, platform_game_id):
        events.append(("url", platform_game_id))
        return "https://example.test/guide"

    monkeypatch.setattr(games_repo, "platform_game_exists", exists_404)
    monkeypatch.setattr(ach_db, "clear_guide_links", fake_clear)
    monkeypatch.setattr(guide_links, "refresh_guide_links", fake_refresh)
    monkeypatch.setattr(ach_db, "get_platform_game_guide_url", fake_url)

    with pytest.raises(ServiceError) as err:
        await games_service.refresh_guide_links(9)
    assert err.value.status_code == 404
    assert err.value.detail == "Game not found"
    assert events == [("exists", 9)]

    events.clear()
    monkeypatch.setattr(games_repo, "platform_game_exists", exists_ok)

    result = await games_service.refresh_guide_links(9)
    assert result == {"guide_url": "https://example.test/guide"}
    assert events == [("exists", 9), ("clear", 9), ("refresh", 9), ("url", 9)]


# ── game detail / achievements ───────────────────────────────────────────────

async def test_game_detail_unknown_is_404(monkeypatch):
    _patch_pool(monkeypatch, games_service)

    async def fake_detail(conn, user_id, platform_game_id):
        return None

    monkeypatch.setattr(games_db, "get_game_detail", fake_detail)

    with pytest.raises(ServiceError) as err:
        await games_service.game_detail(1, 9)
    assert (err.value.status_code, err.value.detail) == (404, "Game not found")


async def test_game_detail_merges_rarity_and_points(monkeypatch):
    _patch_pool(monkeypatch, games_service)

    async def fake_detail(conn, user_id, platform_game_id):
        return {"id": 9, "name": "Halo 3", "linked_account_id": 4}

    rarity = [{"rarity": "Rare", "count": 3}]
    calls = []

    async def fake_rarity(conn, platform_game_id, linked_account_id):
        calls.append(("rarity", platform_game_id, linked_account_id))
        return rarity

    async def fake_points(conn, platform_game_id, linked_account_id):
        calls.append(("points", platform_game_id, linked_account_id))
        return 250

    monkeypatch.setattr(games_db, "get_game_detail", fake_detail)
    monkeypatch.setattr(games_db, "get_game_rarity_summary", fake_rarity)
    monkeypatch.setattr(games_db, "get_game_points_total", fake_points)

    result = await games_service.game_detail(1, 9)

    assert result == {
        "id": 9,
        "name": "Halo 3",
        "linked_account_id": 4,
        "rarity_summary": [{"rarity": "Rare", "count": 3}],
        "total_points": 250,
    }
    # rarity/points are queried with the detail row's linked_account_id
    assert calls == [("rarity", 9, 4), ("points", 9, 4)]


async def test_game_achievements_schedules_refresh_then_lists(monkeypatch):
    _patch_pool(monkeypatch, games_service)
    events = []

    async def fake_schedule(conn, platform_game_id):
        events.append(("schedule", platform_game_id))

    async def fake_list(conn, user_id, platform_game_id):
        events.append(("list", user_id, platform_game_id))
        return [{"name": "Achievement One", "points": 10}]

    monkeypatch.setattr(guide_links, "maybe_schedule_guide_refresh", fake_schedule)
    monkeypatch.setattr(games_db, "list_game_achievements", fake_list)

    result = await games_service.game_achievements(1, 9)

    assert result == [{"name": "Achievement One", "points": 10}]
    # the passive guide refresh is scheduled before the list query runs
    assert events == [("schedule", 9), ("list", 1, 9)]
