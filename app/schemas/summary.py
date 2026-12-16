"""Typed contract for GET /api/summary (the dashboard tiles).

Pydantic owns the coercion here so the router doesn't: SQL aggregates come
back as Decimal or None, while the API promises plain JSON numbers — a NULL
sum becomes 0, a Decimal pct becomes a float, and last_sync stays a real
datetime that serializes to ISO 8601. Keeping that in the model rather than in
`int(... or 0)` calls in the handler is what stops the hand-maintained
frontend/src/types.ts from drifting away from the real response.
"""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator


def _none_to_zero(value: object) -> object:
    """SUM() over no matching rows is NULL; the API has always reported 0."""
    return 0 if value is None else value


# Aggregate columns that may be NULL (SUM) or Decimal (ROUND(...::numeric)):
# coerced by Pydantic via BeforeValidator instead of in the handler.
Count = Annotated[int, BeforeValidator(_none_to_zero)]
Pct = Annotated[float, BeforeValidator(_none_to_zero)]


class PlatformSummary(BaseModel):
    platform: str
    games: int
    earned: Count
    possible: Count
    pct: Pct
    total_playtime_minutes: int | None
    last_sync: datetime | None
    most_played: bool


class Summary(BaseModel):
    total_games: int
    total_earned: Count
    total_possible: Count
    overall_pct: Pct
    perfect_games: int
    by_platform: list[PlatformSummary]
