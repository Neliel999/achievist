"""Response models for the dashboard summary (app/routers/summary.py)."""

from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import NonNullInt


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
