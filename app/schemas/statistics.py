"""Response models for the statistics, milestones, chase-list and activity
routes (app/routers/statistics.py).

Shapes mirror frontend/src/types.ts (Stats, MilestonesResponse, ChaseListItem,
Activity, FamilyActivityResponse). The handlers keep the real logic (running
totals, streak arithmetic, bracket fill, milestone thresholds); the models
own coercion — None -> 0 on the SUM/ROUND aggregates (NonNullInt/NonNullFloat),
NUMERIC -> float (rarity_pct, completion_pct), and date/datetime serialization.

Two asymmetries worth knowing, both pinned by tests:
- Milestone entries differ per track: achievement milestones carry
  achievement_name, mastered ones don't — so they are separate models, and
  response_model's key filtering must not invent the key on the mastered track.
- Family-activity events keep user_id (the handler spreads the stored event,
  which includes it) and unlocked_at stays a plain string: the in-memory event
  store (app/sync.py) already isoformat()s it, so the wire bytes don't move.
"""

from datetime import date, datetime

from pydantic import BaseModel

from app.schemas.common import NonNullFloat, NonNullInt


class GeneralStats(BaseModel):
    unlocked: NonNullInt
    locked: NonNullInt
    games_total: NonNullInt
    mastered: NonNullInt
    finished: NonNullInt
    avg_completion: NonNullFloat
    absolute_completion: NonNullFloat
    active_games: NonNullInt
    untouched_games: NonNullInt
    daily_max: int
    monthly_max: int
    best_day: date | None
    best_month: date | None
    best_month_cnt: int
    best_streak_days: int
    best_streak_start: date | None
    best_streak_end: date | None


class RarityCount(BaseModel):
    tier: str
    cnt: int


class CompletionBracket(BaseModel):
    bracket: str
    cnt: int


class PlatformEarned(BaseModel):
    platform: str
    earned: NonNullInt


class ProgressionPoint(BaseModel):
    month: date
    cnt: int
    total: int


class OnThisDayEntry(BaseModel):
    years_ago: int
    unlocked_at: datetime
    achievement_name: str | None
    icon_url: str | None
    game_name: str
    platform: str


class Stats(BaseModel):
    general: GeneralStats
    rarity: list[RarityCount]
    completion_dist: list[CompletionBracket]
    platforms: list[PlatformEarned]
    progression: list[ProgressionPoint]
    points_progression: list[ProgressionPoint]
    progression_years: list[int]
    on_this_day: list[OnThisDayEntry]


class MilestoneEntryBase(BaseModel):
    threshold: int
    tier: str
    points: int
    reached_at: datetime | None
    game_name: str | None
    platform: str | None
    icon_url: str | None


class AchievementMilestoneEntry(MilestoneEntryBase):
    achievement_name: str | None


class MasteredMilestoneEntry(MilestoneEntryBase):
    pass


class MilestoneNext(BaseModel):
    threshold: int
    current: int
    remaining: int
    tier: str
    points: int


class AchievementMilestoneTrack(BaseModel):
    reached: list[AchievementMilestoneEntry]
    next: MilestoneNext | None
    points_earned: int


class MasteredMilestoneTrack(BaseModel):
    reached: list[MasteredMilestoneEntry]
    next: MilestoneNext | None
    points_earned: int


class MilestonesResponse(BaseModel):
    achievements: AchievementMilestoneTrack
    mastered: MasteredMilestoneTrack


class ChaseListItem(BaseModel):
    platform_game_id: int
    game_name: str
    platform: str
    platform_ach_id: str
    name: str | None
    icon_url: str | None
    rarity_pct: float


class HeatmapDay(BaseModel):
    day: date
    count: int


class ActivityFeedItem(BaseModel):
    platform_game_id: int
    name: str
    platform: str
    cover_url: str | None
    day: date
    count: int
    icons: list[str]


class Activity(BaseModel):
    heatmap: list[HeatmapDay]
    current_streak: int
    longest_streak: int
    total_playtime_minutes: NonNullInt
    feed: list[ActivityFeedItem]


class PlatformGameStats(BaseModel):
    platform_game_id: int
    name: str
    icon_url: str | None
    igdb_cover_url: str | None
    platform_app_id: str
    earned_achievements: int | None
    total_achievements: int | None
    completion_pct: float | None


class UnlockEvent(BaseModel):
    user_id: int
    # Already an ISO-8601 string in the in-memory event store (app/sync.py) —
    # kept a plain string so the wire bytes don't move.
    unlocked_at: str
    game_name: str
    platform: str
    platform_game_id: int
    achievement_name: str | None
    icon_url: str | None
    points: int | None


class FamilyUnlockEvent(UnlockEvent):
    username: str
    display_name: str | None
    avatar_url: str | None
    is_you: bool


class FamilyActivityResponse(BaseModel):
    events: list[FamilyUnlockEvent]
    you_share: bool
