"""Response models for the dashboard summary (app/routers/summary.py)."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator

# SUM() over zero rows is NULL; the API has always reported that as 0.
NonNullInt = Annotated[int, BeforeValidator(lambda v: 0 if v is None else v)]


class PlatformSummary(BaseModel):
    platform: str
    games: int
    earned: NonNullInt
    possible: NonNullInt
    pct: float
    total_playtime_minutes: int | None = None
    last_sync: datetime | None = None
    most_played: bool


class Summary(BaseModel):
    total_games: int
    total_earned: NonNullInt
    total_possible: NonNullInt
    overall_pct: float
    perfect_games: int
    by_platform: list[PlatformSummary]
