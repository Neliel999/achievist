"""
Contract tests for the ops response models (app/schemas/ops.py). DB-free,
like the other model tests (#96): they pin the wire contract — pre-formatted
timestamp strings (sync tracker, backup listing, unlock events) stay plain
strings so their bytes don't move, while the export's DB datetimes serialize
via the model (Z suffix), and NUMERIC coerces to float.
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.ops import (
    BackupInfo,
    BackupsResponse,
    CreateBackupResponse,
    RecentUnlocksResponse,
    SyncProgress,
    SyncTriggerResponse,
    UserExport,
)


def test_sync_progress_keeps_iso_string_timestamps():
    p = SyncProgress.model_validate({
        "running": True,
        "started_at": "2026-12-18T10:00:00+00:00",
        "accounts": {
            "1": {
                "account_id": 1, "platform": "steam", "display_name": "Steam User",
                "user_id": 1, "status": "running", "games_seen": 3,
                "achievements_synced": 0, "error": None,
            },
        },
    })
    dumped = p.model_dump(mode="json")
    # pre-formatted by app/sync.py — must not be rewritten to "Z"
    assert dumped["started_at"] == "2026-12-18T10:00:00+00:00"
    assert dumped["accounts"]["1"]["error"] is None
    assert set(dumped["accounts"]["1"]) == {
        "account_id", "platform", "display_name", "user_id",
        "status", "games_seen", "achievements_synced", "error",
    }


def test_recent_unlocks_events():
    r = RecentUnlocksResponse.model_validate({
        "events": [{
            "user_id": 1, "unlocked_at": "2026-01-01T12:00:00+00:00",
            "game_name": "Some Game", "platform": "steam", "platform_game_id": 1,
            "achievement_name": None, "icon_url": None, "points": None,
        }],
    })
    assert r.events[0].model_dump(mode="json")["unlocked_at"] == "2026-01-01T12:00:00+00:00"


def test_sync_trigger_and_backup_shapes():
    assert SyncTriggerResponse(status="started").status == "started"
    with pytest.raises(ValidationError):
        SyncTriggerResponse(status="ok")
    b = BackupsResponse.model_validate({
        "backups": [{"filename": "pantheon-20260101-000000.dump", "size_bytes": 1234,
                     "created_at": "2026-01-01T00:00:00+00:00"}],
        "keep_count": 14,
        "interval_hours": 24,
    })
    assert b.backups[0].model_dump()["created_at"] == "2026-01-01T00:00:00+00:00"
    assert isinstance(b.backups[0], BackupInfo)
    assert CreateBackupResponse(filename="x.dump").filename == "x.dump"


def test_user_export_serializes_db_datetimes_and_numeric():
    e = UserExport.model_validate({
        "exported_at": datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc),
        "username": "parent",
        "display_name": None,
        "accounts": [{
            "platform": "steam", "external_id": "111", "display_name": None,
            "status": "connected", "last_synced_at": datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc),
            "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc),
        }],
        "games": [{
            "platform": "steam", "name": "Borderlands", "playtime_minutes": 120,
            "earned_achievements": 2, "total_achievements": 3,
            "completion_pct": Decimal("66.7"), "last_played_at": None,
        }],
        "achievements": [{
            "platform": "steam", "game_name": "Borderlands", "achievement_name": "First Blood",
            "points": 10, "rarity_pct": Decimal("5"), "unlocked_at": datetime(2026, 12, 11, 9, tzinfo=timezone.utc),
        }],
    })
    dumped = e.model_dump(mode="json")
    # DB datetimes serialize with Z for UTC (same disclosed delta as #152+)
    assert dumped["exported_at"] == "2026-12-18T10:00:00Z"
    assert dumped["accounts"][0]["last_synced_at"] == "2026-12-10T08:30:00Z"
    assert dumped["achievements"][0]["unlocked_at"] == "2026-12-11T09:00:00Z"
    # NUMERIC -> float
    assert dumped["games"][0]["completion_pct"] == 66.7
    assert dumped["achievements"][0]["rarity_pct"] == 5.0
    # nullable stays None
    assert dumped["games"][0]["last_played_at"] is None
