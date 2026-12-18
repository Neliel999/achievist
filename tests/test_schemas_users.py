"""
Contract tests for the users/profile response models (app/schemas/users.py
and the shared app/schemas/common.py). DB-free, like the summary/leaderboard
model tests: they pin the wire contract directly (#96).
"""

from datetime import datetime, timezone

import pytest
from pydantic import BaseModel, ValidationError

from app.schemas.common import NonNullInt, StatusOk
from app.schemas.users import Profile, User, UserListItem


def test_user_created_at_serializes_as_iso8601_z():
    u = User(
        id=1, username="parent", display_name=None, avatar_url=None,
        is_admin=True, created_at=datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc),
    )
    dumped = u.model_dump(mode="json")
    assert dumped["created_at"] == "2026-12-18T10:00:00Z"
    # nullable by contract — stays None, not ""
    assert dumped["display_name"] is None
    assert dumped["avatar_url"] is None


def test_user_list_item_is_user_plus_share_stats():
    item = UserListItem(
        id=2, username="kid", display_name="Kid", avatar_url=None,
        is_admin=False, created_at=datetime(2026, 12, 18, tzinfo=timezone.utc),
        share_stats=True,
    )
    assert item.share_stats is True
    # the admin list carries exactly one key the created-row model lacks
    assert set(UserListItem.model_fields) - set(User.model_fields) == {"share_stats"}


def test_profile_shape():
    p = Profile(display_name=None, avatar_url=None, background_url=None, share_stats=False)
    assert p.model_dump() == {
        "display_name": None,
        "avatar_url": None,
        "background_url": None,
        "share_stats": False,
    }


def test_status_ok_only_accepts_ok():
    assert StatusOk.model_validate({"status": "ok"}).status == "ok"
    with pytest.raises(ValidationError):
        StatusOk.model_validate({"status": "error"})


def test_non_null_int_helper_lives_in_common():
    # Moved from app/schemas/summary.py to the shared module; summary.py
    # re-imports it, so both import paths keep working.
    from app.schemas.summary import NonNullInt as SummaryNonNullInt
    assert SummaryNonNullInt is NonNullInt

    class _Probe(BaseModel):
        v: NonNullInt

    assert _Probe(v=None).v == 0
    assert _Probe(v=5).v == 5
