"""Response models for the admin enrichment routes (app/routers/admin.py).

The four 202 refresh triggers all answer {"status": "started"} and the two
art-override routes answer {"status": "ok"} — both shapes come from
app.schemas.common (SyncTriggerResponse / StatusOk).

sgdb-search mirrors frontend/src/types.ts (SgdbSearchResult /
SgdbSearchResponse). The handler always sends the games key, so it is
required here even though the TS interface marks it optional.

hltb-test passes a howlongtobeatpy search result through. The library reads
game_name with .get(), and the three completion-time fields stay None
whenever the upstream JSON lacks the comp_* keys, so those are nullable in
the model too; similarity is a float (the library's None-guard returns
int 0, which the model normalizes to 0.0).
"""

from pydantic import BaseModel

from app.schemas.common import StatusOk, SyncTriggerResponse


class HltbTestResult(BaseModel):
    name: str
    searched: str
    matched: str | None
    similarity: float
    main_story: float | None
    main_extra: float | None
    completionist: float | None


class ExophaseImportIconsResponse(BaseModel):
    game_name: str
    achievements_found: int
    icons_updated: int
    achievements_created: int


class SgdbSearchResult(BaseModel):
    id: int
    name: str
    heroes: list[str]
    grids: list[str]
    verticals: list[str]
    icons: list[str]


class SgdbSearchResponse(BaseModel):
    games: list[SgdbSearchResult]
