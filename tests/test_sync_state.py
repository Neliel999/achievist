"""SyncService hands out its live state, it never hands out a copy.

The routes in app/routers/ops.py read progress and unlock events through the
injected SyncService (progress_for() / events_for()), so the invariant that
makes that safe is identity: the objects the service holds must be the very
ones a sync run mutates in place. A service that rebound its state would
leave the progress view frozen and silently drop the unlock toasts — these
tests pin that down without a database, constructing the service directly
(no module-level globals involved).
"""

from datetime import datetime, timezone

from app.sync import SyncService


def _fake_unlock_row() -> dict:
    return {
        "unlocked_at": datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc),
        "game_name": "Stub Game",
        "platform": "steam",
        "platform_game_id": 4242,
        "achievement_name": "Stub Achievement",
        "icon_url": "https://example.invalid/icon.png",
        "points": 10,
    }


def test_events_for_and_recorder_share_one_buffer():
    service = SyncService()

    service.record_unlock_events([_fake_unlock_row()], user_id=1)

    events = service.events_for([1])
    assert len(events) == 1
    assert events[0] == {
        "user_id": 1,
        "unlocked_at": "2026-01-02T03:04:05+00:00",
        "game_name": "Stub Game",
        "platform": "steam",
        "platform_game_id": 4242,
        "achievement_name": "Stub Achievement",
        "icon_url": "https://example.invalid/icon.png",
        "points": 10,
    }
    # The accessor hands out the very entries the buffer holds, so a later
    # record is visible through a previously returned view too.
    assert events[0] is service.events_for([1])[0]
    service.record_unlock_events([_fake_unlock_row()], user_id=2)
    assert len(service.events_for([1])) == 1
    assert len(service.events_for([1, 2])) == 2
    assert service.events_for([3]) == []


def test_progress_entries_are_mutated_in_place_and_scoped_per_user():
    service = SyncService()
    admin_view = service.progress_for({"id": 1, "is_admin": True})
    # The admin view's accounts mapping IS the live one.
    admin_view["accounts"]["stub"] = {"status": "running", "user_id": 1}
    assert service.progress_for({"id": 1, "is_admin": True})["accounts"]["stub"] == {"status": "running", "user_id": 1}

    # A non-admin gets a filtered copy of the mapping — but the entries in it
    # are the same live objects, and only their own accounts show up.
    other = {"status": "error", "user_id": 2, "error": "not yours"}
    service.progress_for({"id": 1, "is_admin": True})["accounts"]["other"] = other
    user_view = service.progress_for({"id": 1, "is_admin": False})
    assert set(user_view["accounts"]) == {"stub"}
    # Mutating the entry through one view is visible through the other.
    other["status"] = "done"
    assert service.progress_for({"id": 1, "is_admin": True})["accounts"]["other"]["status"] == "done"
    # running/started_at describe the run itself and stay global.
    assert user_view["running"] is False
    assert user_view["started_at"] is None


def test_is_running_reflects_the_lock():
    service = SyncService()
    assert service.is_running() is False
