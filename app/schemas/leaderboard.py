"""Response models for the leaderboard routes (app/routers/leaderboard.py).

Shapes mirror frontend/src/types.ts (LeaderboardResponse, SharedGamesResponse,
GameComparison). The SQL already COALESCEs the aggregate columns to 0, so the
entry fields are plain ints; what the model owns here is type coercion of the
raw driver values — NUMERIC columns arrive as Decimal (rarity_pct,
completion_pct) and TIMESTAMPTZ as datetime — plus ISO-8601 serialization of
the timestamps.
"""

from datetime import datetime

from pydantic import BaseModel


class LeaderboardEntry(BaseModel):
    user_id: int
    username: str
    display_name: str | None
    avatar_url: str | None
    achievist_points: int
    milestone_points: int
    achievements_unlocked: int
    games_played: int
    games_completed: int


class LeaderboardResponse(BaseModel):
    entries: list[LeaderboardEntry]
    you_share: bool


class SharedGamePlayer(BaseModel):
    user_id: int
    username: str
    display_name: str | None
    avatar_url: str | None
    earned: int
    total: int
    completion_pct: float
    last_played_at: datetime | None


class SharedGame(BaseModel):
    platform_game_id: int
    platform: str
    name: str
    icon_url: str | None
    sgdb_cover_url: str | None
    last_activity: datetime | None
    players: list[SharedGamePlayer]


class SharedGamesResponse(BaseModel):
    games: list[SharedGame]
    you_share: bool


class GameComparisonGame(BaseModel):
    id: int
    platform: str
    name: str
    icon_url: str | None
    sgdb_cover_url: str | None
    guide_url: str | None


class GameComparisonOwner(BaseModel):
    user_id: int
    username: str
    display_name: str | None
    avatar_url: str | None


class GameComparisonUnlock(BaseModel):
    user_id: int
    unlocked: bool
    unlocked_at: datetime | None


class GameComparisonAchievement(BaseModel):
    id: int
    platform_ach_id: str
    name: str | None
    description: str | None
    icon_url: str | None
    points: int | None
    rarity_pct: float | None
    guide_url: str | None
    per_user: list[GameComparisonUnlock]


class GameComparison(BaseModel):
    game: GameComparisonGame
    owners: list[GameComparisonOwner]
    achievements: list[GameComparisonAchievement]
