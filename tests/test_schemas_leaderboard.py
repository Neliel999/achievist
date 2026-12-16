"""
Contract tests for the leaderboard response models (app/schemas/leaderboard.py).

DB-free, like the summary model tests: they pin the wire contract directly.
The coercion the routes used to get from jsonable_encoder (Decimal NUMERIC ->
number, TIMESTAMPTZ -> ISO-8601 string) is now owned by the response models
(#96), so these exercise the models, not the database.
"""

from datetime import datetime, timezone
from decimal import Decimal

from app.schemas.leaderboard import (
    GameComparison,
    LeaderboardEntry,
    LeaderboardResponse,
    SharedGamesResponse,
)


def test_leaderboard_entry_shape():
    r = LeaderboardResponse.model_validate({
        "entries": [{
            "user_id": 1,
            "username": "parent",
            "display_name": None,
            "avatar_url": None,
            "achievist_points": 30,
            "milestone_points": 0,
            "achievements_unlocked": 2,
            "games_played": 1,
            "games_completed": 1,
        }],
        "you_share": False,
    })
    assert r.entries[0] == LeaderboardEntry(
        user_id=1, username="parent", display_name=None, avatar_url=None,
        achievist_points=30, milestone_points=0, achievements_unlocked=2,
        games_played=1, games_completed=1,
    )
    dumped = r.model_dump(mode="json")
    assert dumped == {
        "entries": [{
            "user_id": 1, "username": "parent", "display_name": None,
            "avatar_url": None, "achievist_points": 30, "milestone_points": 0,
            "achievements_unlocked": 2, "games_played": 1, "games_completed": 1,
        }],
        "you_share": False,
    }


def test_shared_games_decimal_pct_and_timestamps():
    # NUMERIC columns arrive from psycopg as Decimal; json_agg-built values
    # arrive as int when integral. completion_pct is `float` on the wire
    # contract either way (frontend/src/types.ts: number), and the
    # timestamps serialize as ISO-8601 with a Z for UTC.
    r = SharedGamesResponse.model_validate({
        "games": [{
            "platform_game_id": 1,
            "platform": "steam",
            "name": "Some Game",
            "icon_url": None,
            "sgdb_cover_url": None,
            "last_activity": "2025-06-01T00:00:00+00:00",
            "players": [
                {
                    "user_id": 1, "username": "parent", "display_name": None,
                    "avatar_url": None, "earned": 2, "total": 10,
                    "completion_pct": Decimal("20.0"),
                    "last_played_at": "2025-06-01T00:00:00+00:00",
                },
                {
                    "user_id": 2, "username": "kid", "display_name": None,
                    "avatar_url": None, "earned": 0, "total": 10,
                    "completion_pct": 0,
                    "last_played_at": None,
                },
            ],
        }],
        "you_share": True,
    })
    game = r.games[0]
    assert game.last_activity == datetime(2025, 6, 1, tzinfo=timezone.utc)
    assert game.players[0].completion_pct == 20.0
    assert isinstance(game.players[0].completion_pct, float)
    assert game.players[1].completion_pct == 0.0
    # nullable by contract — stays None, not 0
    assert game.players[1].last_played_at is None
    dumped = r.model_dump(mode="json")
    assert dumped["games"][0]["last_activity"] == "2025-06-01T00:00:00Z"
    assert dumped["games"][0]["players"][0]["last_played_at"] == "2025-06-01T00:00:00Z"
    assert dumped["games"][0]["players"][0]["completion_pct"] == 20.0
    assert dumped["games"][0]["players"][1]["completion_pct"] == 0.0
    assert dumped["games"][0]["players"][1]["last_played_at"] is None


def test_game_comparison_decimal_rarity_and_per_user_timestamps():
    c = GameComparison.model_validate({
        "game": {
            "id": 5, "platform": "steam", "name": "Some Game",
            "icon_url": None, "sgdb_cover_url": None, "guide_url": None,
        },
        "owners": [
            {"user_id": 1, "username": "parent", "display_name": None, "avatar_url": None},
        ],
        "achievements": [{
            "id": 9,
            "platform_ach_id": "a1",
            "name": "First",
            "description": "",
            "icon_url": None,
            "points": 10,
            "rarity_pct": Decimal("5"),
            "guide_url": None,
            "per_user": [
                {"user_id": 1, "unlocked": True, "unlocked_at": "2026-01-01T10:00:00+00:00"},
                {"user_id": 2, "unlocked": False, "unlocked_at": None},
            ],
        }],
    })
    ach = c.achievements[0]
    # NUMERIC rarity_pct arrives as Decimal and is a float on the wire
    assert ach.rarity_pct == 5.0 and isinstance(ach.rarity_pct, float)
    # nullable contract fields stay None, not 0
    assert c.game.guide_url is None
    assert ach.per_user[1].unlocked_at is None
    dumped = c.model_dump(mode="json")
    assert dumped["achievements"][0]["rarity_pct"] == 5.0
    assert dumped["achievements"][0]["per_user"][0]["unlocked_at"] == "2026-01-01T10:00:00Z"
    assert dumped["achievements"][0]["per_user"][1]["unlocked_at"] is None
