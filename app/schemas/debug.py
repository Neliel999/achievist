"""Response models for the admin raw-response debug routes (app/routers/debug.py).

These endpoints dump what the upstream APIs/HTML actually returned, so the
*_sample and titleId fields are deliberately Any — the point is to surface
unexpected upstream shapes, and a strict model would 500 on exactly the
payloads worth seeing.
"""

from typing import Any

from pydantic import BaseModel


class Xbox360OtherTitleId(BaseModel):
    titleId: Any  # raw upstream JSON — number or string, passed through as-is
    currentAchievements: int | None
    totalAchievements: int | None


class Xbox360AccountCheck(BaseModel):
    xuid: str
    account: str | None
    user_v1_status: int
    user_v1_sample: Any
    user_v2_status: int
    user_v2_sample: Any
    other_titleids_same_name: list[Xbox360OtherTitleId]


class Xbox360DebugResponse(BaseModel):
    game_id: int
    xbox_title_id: str
    signed_in_xuid: str
    title_v1_status: int
    title_v1_sample: Any
    title_v2_status: int
    title_v2_sample: Any
    accounts_checked: list[Xbox360AccountCheck]


class ExophaseMissingIconMatch(BaseModel):
    db_game: str
    slug: str
    exo_slug: str | None
    missing_icons: int
    # raw upstream master_id from the JSON API — passed through as-is
    exophase_match: Any
    is_360_match: Any


class ExophaseDebugResponse(BaseModel):
    exophase_total_games: int
    exophase_360_games: int
    exophase_360_titles: list[str]
    db_xbox_games_with_missing_icons: list[ExophaseMissingIconMatch]
