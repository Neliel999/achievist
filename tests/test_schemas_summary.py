"""
Contract tests for the summary response models (app/schemas/summary.py).

The BeforeValidator coercion (NULL SQL sums -> 0, Decimal pct -> float) is
the load-bearing piece of the response_model conversion (#96): the router no
longer does `int(... or 0)` itself, so these pin the wire contract directly —
DB-free, since they exercise the model, not the database.
"""

from datetime import datetime, timezone
from decimal import Decimal

from app.schemas import PlatformSummary, Summary


def test_null_sums_coerce_to_zero_not_null():
    # SUM() over no rows comes back from Postgres as NULL; the API has always
    # reported 0, and frontend/src/types.ts declares these non-nullable.
    s = Summary(
        total_games=0,
        total_earned=None,
        total_possible=None,
        overall_pct=None,
        perfect_games=0,
        by_platform=[],
    )
    assert s.total_earned == 0
    assert s.total_possible == 0
    assert s.overall_pct == 0.0


def test_decimal_pct_coerces_to_float():
    p = PlatformSummary(
        platform="steam",
        games=3,
        earned=None,
        possible=Decimal("10"),
        pct=Decimal("87.5"),
        total_playtime_minutes=None,
        last_sync=None,
        most_played=True,
    )
    assert p.earned == 0
    assert p.possible == 10 and isinstance(p.possible, int)
    assert p.pct == 87.5 and isinstance(p.pct, float)
    # nullable by contract — stays None, not 0
    assert p.total_playtime_minutes is None
    assert p.last_sync is None


def test_last_sync_serializes_as_iso8601():
    p = PlatformSummary(
        platform="psn",
        games=1,
        earned=2,
        possible=2,
        pct=100.0,
        total_playtime_minutes=5,
        last_sync=datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
        most_played=True,
    )
    dumped = p.model_dump(mode="json")
    assert dumped["last_sync"] == "2026-01-02T03:04:05Z"
    assert isinstance(dumped["pct"], float)
