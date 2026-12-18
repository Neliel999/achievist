"""Response models for the sync / backup / data-export routes (app/routers/ops.py).

Shapes mirror frontend/src/types.ts (SyncProgress, RecentUnlocksResponse,
BackupsResponse, BackupInfo). The sync tracker and the backup listing
pre-format their timestamps as ISO strings — kept plain strings so the wire
bytes don't move; the export's DB timestamps are real datetimes and
serialize via the model.

The binary routes in this router (GET /api/backups/{filename} returns a
FileResponse, DELETE returns 204) stay untyped until the non-JSON exemption
lands in tests/test_route_inventory.py (tracked under epic #110).
"""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from app.schemas.common import UnlockEvent


class SyncAccountProgress(BaseModel):
    account_id: int | None
    platform: str
    display_name: str | None
    user_id: int | None
    status: str
    games_seen: int
    achievements_synced: int
    error: str | None


class SyncProgress(BaseModel):
    running: bool
    # already an ISO string in the in-memory tracker (app/sync.py)
    started_at: str | None
    accounts: dict[str, SyncAccountProgress]


class RecentUnlocksResponse(BaseModel):
    events: list[UnlockEvent]


class SyncTriggerResponse(BaseModel):
    status: Literal["started"]


class BackupInfo(BaseModel):
    filename: str
    size_bytes: int
    # pre-formatted ISO string from app/backup.py — kept plain
    created_at: str


class BackupsResponse(BaseModel):
    backups: list[BackupInfo]
    keep_count: int
    interval_hours: int


class CreateBackupResponse(BaseModel):
    filename: str


class ExportAccount(BaseModel):
    platform: str
    external_id: str
    display_name: str | None
    status: str | None
    last_synced_at: datetime | None
    created_at: datetime | None


class ExportGame(BaseModel):
    platform: str
    name: str
    playtime_minutes: int | None
    earned_achievements: int | None
    total_achievements: int | None
    completion_pct: float | None
    last_played_at: datetime | None


class ExportAchievement(BaseModel):
    platform: str
    game_name: str
    achievement_name: str | None
    points: int | None
    rarity_pct: float | None
    unlocked_at: datetime | None


class UserExport(BaseModel):
    exported_at: datetime
    username: str
    display_name: str | None
    accounts: list[ExportAccount]
    games: list[ExportGame]
    achievements: list[ExportAchievement]
