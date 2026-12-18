"""Response models for the library routes (app/routers/games.py).

Shapes mirror frontend/src/types.ts (Game, GameDeck, GameDetail,
GroupingSuggestionsResponse, AchievementSearchResponse, ...) and the SELECT
lists in app/db/games.py, app/db/achievements.py and app/db/canonical.py. The
models must list exactly the keys each handler returns — response_model drops
unknown keys.

GET /api/games rows and deck members share Game; the detail route selects a
different column set (guide_url / hltb_* / portrait_cover_url /
linked_account_id instead of hltb_remaining / canonical_* / deck), so
GameDetail is standalone rather than a subclass.

DB timestamps (last_played_at, unlocked_at) are real datetimes and
serialize via the model; NUMERIC columns (completion_pct, rarity_pct,
hltb_*) coerce Decimal to float.
"""

from datetime import datetime

from pydantic import BaseModel


class DeckProgress(BaseModel):
    """Merged achievement progress of a deck (app/grouping.py merge_progress)."""

    earned: int
    total: int
    pct: float


class Game(BaseModel):
    """One library row (GET /api/games) — also a deck member row."""

    platform_game_id: int
    platform: str
    platform_app_id: str
    name: str
    icon_url: str | None
    store_id: str | None
    psn_console: str | None
    sgdb_cover_url: str | None
    igdb_cover_url: str | None
    playtime_minutes: int | None
    earned_achievements: int
    total_achievements: int
    completion_pct: float
    last_played_at: datetime | None
    hltb_remaining: float | None
    canonical_game_id: int | None
    canonical_name: str | None
    deck: "GameDeck | None"


class GameDeck(BaseModel):
    playtime_minutes: int
    cover_url: str | None
    progress: DeckProgress | None
    members: list[Game]


Game.model_rebuild()


class GamesResponse(BaseModel):
    total: int
    page: int
    page_size: int
    games: list[Game]


class PsnConsolesResponse(BaseModel):
    consoles: list[str]


class AchievementBase(BaseModel):
    """Columns shared by the per-game and library-wide achievement SELECTs.

    unlocked/unlocked_at come from a LEFT JOIN on user_achievements, so both
    are null for achievements the account has no row for.
    """

    platform_ach_id: str
    name: str | None
    description: str | None
    icon_url: str | None
    points: int | None
    rarity_pct: float | None
    unlocked: bool | None
    unlocked_at: datetime | None


class GameAchievement(AchievementBase):
    """One row of GET /api/games/{platform_game_id}/achievements."""

    guide_url: str | None


class AchievementSearchResult(AchievementBase):
    """A library-wide achievement hit (GET /api/achievements/search) — that
    SELECT has no guide_url column, unlike the per-game one (the TS interface
    extends Achievement, but the wire never carried it here)."""

    platform_game_id: int
    game_name: str
    platform: str
    sgdb_cover_url: str | None
    game_icon_url: str | None


class AchievementSearchResponse(BaseModel):
    total: int
    page: int
    page_size: int
    achievements: list[AchievementSearchResult]


class GroupResponse(BaseModel):
    canonical_game_id: int


class UngroupResponse(BaseModel):
    ungrouped: int


class DismissGroupingResponse(BaseModel):
    dismissed: int


class GroupingSuggestionGame(BaseModel):
    """One candidate entry of a suggestion: the full
    get_grouping_suggestion_rows row goes on the wire, even though the TS
    Pick<> only names five of its keys."""

    platform_game_id: int
    platform: str
    psn_console: str | None
    name: str
    completion_pct: float
    canonical_game_id: int | None
    igdb_id: int | None
    igdb_name: str | None
    aliases: list[str]


class GroupingSuggestion(BaseModel):
    games: list[GroupingSuggestionGame]


class GroupingSuggestionsResponse(BaseModel):
    suggestions: list[GroupingSuggestion]


class RarityTierCount(BaseModel):
    tier: str
    cnt: int


class GameDetail(BaseModel):
    """GET /api/games/{platform_game_id}: the detail SELECT plus the two
    aggregates the handler attaches (rarity_summary, total_points)."""

    platform_game_id: int
    platform: str
    platform_app_id: str
    name: str
    icon_url: str | None
    store_id: str | None
    psn_console: str | None
    sgdb_cover_url: str | None
    guide_url: str | None
    hltb_main: float | None
    hltb_extra: float | None
    hltb_complete: float | None
    portrait_cover_url: str | None
    igdb_cover_url: str | None
    linked_account_id: int
    playtime_minutes: int | None
    earned_achievements: int
    total_achievements: int
    completion_pct: float
    last_played_at: datetime | None
    rarity_summary: list[RarityTierCount]
    total_points: int


class RefreshGuideLinksResponse(BaseModel):
    guide_url: str | None


class ImportExophaseCatalogResponse(BaseModel):
    game_name: str
    exo_slug: str
    awards_found: int
    achievements_created: int
