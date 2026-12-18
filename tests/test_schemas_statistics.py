"""
Contract tests for the statistics/milestones/chase-list/activity response
models (app/schemas/statistics.py). DB-free, like the summary/leaderboard/
users model tests: they pin the wire contract directly (#96) — the None -> 0
coercion on the SUM/ROUND aggregates, NUMERIC Decimal -> float, and
date/datetime serialization are owned by the models now, not by the handlers.
"""

from datetime import date, datetime, timezone
from decimal import Decimal

from app.schemas.statistics import (
    Activity,
    ChaseListItem,
    FamilyUnlockEvent,
    GeneralStats,
    MasteredMilestoneTrack,
    MilestonesResponse,
    OnThisDayEntry,
    ProgressionPoint,
    Stats,
)


def _general(**overrides) -> dict:
    base = {
        "unlocked": None,  # SUM() over zero rows is NULL -> 0
        "locked": None,
        "games_total": None,
        "mastered": None,
        "finished": None,
        "avg_completion": None,  # ROUND(AVG(...)) over zero rows -> 0.0
        "absolute_completion": Decimal("57.58"),
        "active_games": None,
        "untouched_games": None,
        "daily_max": 3,
        "monthly_max": 5,
        "best_day": date(2024, 2, 10),
        "best_month": None,
        "best_month_cnt": 5,
        "best_streak_days": 3,
        "best_streak_start": date(2024, 3, 1),
        "best_streak_end": date(2024, 3, 3),
    }
    return {**base, **overrides}


def test_general_null_aggregates_coerce_to_zero_and_dates_serialize():
    g = GeneralStats.model_validate(_general())
    assert g.unlocked == 0
    assert g.avg_completion == 0.0
    assert isinstance(g.avg_completion, float)
    assert g.absolute_completion == 57.58 and isinstance(g.absolute_completion, float)
    # nullable by contract — stays None, not 0
    assert g.best_month is None
    dumped = g.model_dump(mode="json")
    assert dumped["best_day"] == "2024-02-10"
    assert dumped["best_streak_start"] == "2024-03-01"
    assert dumped["best_month"] is None


def test_progression_and_on_this_day_dates():
    p = ProgressionPoint(month=date(2024, 1, 1), cnt=2, total=2)
    assert p.model_dump(mode="json")["month"] == "2024-01-01"
    o = OnThisDayEntry(
        years_ago=2,
        unlocked_at=datetime(2024, 6, 1, 12, tzinfo=timezone.utc),
        achievement_name=None,
        icon_url=None,
        game_name="Anniversary",
        platform="steam",
    )
    # datetimes serialize with Z for UTC (same disclosed delta as #152/#156/#158)
    assert o.model_dump(mode="json")["unlocked_at"] == "2024-06-01T12:00:00Z"
    assert o.achievement_name is None


def test_stats_top_level_shape():
    s = Stats.model_validate({
        "general": _general(),
        "rarity": [{"tier": "Epic", "cnt": 1}],
        "completion_dist": [{"bracket": "0%", "cnt": 0}],
        "platforms": [{"platform": "steam", "earned": None}],
        "progression": [{"month": date(2024, 1, 1), "cnt": 2, "total": 2}],
        "points_progression": [],
        "progression_years": [2024],
        "on_this_day": [],
    })
    assert s.platforms[0].earned == 0
    assert set(s.model_dump()["general"]) == set(GeneralStats.model_fields)


def test_milestone_tracks_keep_their_distinct_entry_shapes():
    # Achievement milestones carry achievement_name; mastered ones must NOT
    # gain the key (response_model drops unknown keys, and a shared model with
    # an optional field would emit "achievement_name": null on the wire).
    resp = MilestonesResponse.model_validate({
        "achievements": {
            "reached": [{
                "threshold": 1, "tier": "bronze", "points": 1,
                "reached_at": datetime(2026, 1, 1, 12, tzinfo=timezone.utc),
                "game_name": "Some Game", "platform": "steam", "icon_url": None,
                "achievement_name": "First",
            }],
            "next": {"threshold": 5, "current": 1, "remaining": 4, "tier": "bronze", "points": 5},
            "points_earned": 1,
        },
        "mastered": {
            "reached": [{
                "threshold": 1, "tier": "bronze", "points": 100,
                "reached_at": None, "game_name": None, "platform": None, "icon_url": None,
            }],
            "next": None,
            "points_earned": 100,
        },
    })
    ach = resp.achievements.reached[0]
    assert ach.achievement_name == "First"
    assert ach.model_dump(mode="json")["reached_at"] == "2026-01-01T12:00:00Z"
    dumped = resp.mastered.model_dump(mode="json")
    assert "achievement_name" not in dumped["reached"][0]
    assert resp.mastered.reached[0].reached_at is None
    # the mastered track validates standalone too
    MasteredMilestoneTrack.model_validate(dumped)


def test_chase_list_decimal_rarity_becomes_float():
    item = ChaseListItem.model_validate({
        "platform_game_id": 1, "game_name": "Some Game", "platform": "steam",
        "platform_ach_id": "a1", "name": None, "icon_url": None,
        "rarity_pct": Decimal("0.5"),
    })
    assert item.rarity_pct == 0.5 and isinstance(item.rarity_pct, float)
    assert item.model_dump(mode="json")["rarity_pct"] == 0.5


def test_activity_and_family_event_shapes():
    a = Activity.model_validate({
        "heatmap": [{"day": date(2026, 1, 1), "count": 2}],
        "current_streak": 1,
        "longest_streak": 3,
        "total_playtime_minutes": None,  # SUM over no games -> 0
        "feed": [{
            "platform_game_id": 1, "name": "Some Game", "platform": "steam",
            "cover_url": None, "day": date(2026, 1, 1), "count": 2, "icons": [],
        }],
    })
    assert a.total_playtime_minutes == 0
    assert a.model_dump(mode="json")["heatmap"][0]["day"] == "2026-01-01"

    # family events keep user_id (the handler spreads the stored event) and
    # unlocked_at stays the exact string the event store holds — no Z rewrite
    e = FamilyUnlockEvent.model_validate({
        "user_id": 2, "unlocked_at": "2026-01-01T12:00:00+00:00",
        "game_name": "Some Game", "platform": "steam", "platform_game_id": 1,
        "achievement_name": None, "icon_url": None, "points": None,
        "username": "kid", "display_name": "Kiddo", "avatar_url": None, "is_you": False,
    })
    dumped = e.model_dump(mode="json")
    assert dumped["user_id"] == 2
    assert dumped["unlocked_at"] == "2026-01-01T12:00:00+00:00"
    assert dumped["points"] is None
