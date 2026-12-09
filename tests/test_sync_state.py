"""app/sync.py hands out its live state, it never hands out a copy.

The routes in app/routers/ops.py read progress and unlock events through
sync.sync_progress() / sync.unlock_events(), so the invariant that makes that
safe is identity: the objects the accessors return must be the very ones the
sync run mutates in place. An accessor that returned a copy (or a module that
rebound its state) would leave the progress view frozen and silently drop the
unlock toasts — this test pins that down without a database.
"""

from datetime import datetime, timezone

from app import sync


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


def test_unlock_events_accessor_and_recorder_share_one_list():
    events = sync.unlock_events()
    assert events is sync.unlock_events(), "accessor must return the same live buffer"

    try:
        sync._record_unlock_events([_fake_unlock_row()], user_id=1)

        # The recorder appended to the very list the accessor handed out.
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
        assert sync.unlock_events() == events
    finally:
        events.clear()


def test_sync_progress_accessor_returns_the_live_dict():
    progress = sync.sync_progress()
    assert progress is sync.sync_progress(), "accessor must return the same live dict"

    try:
        progress["platforms"]["stub"] = {"status": "running"}
        assert sync.sync_progress()["platforms"]["stub"] == {"status": "running"}
    finally:
        progress["platforms"].pop("stub", None)
