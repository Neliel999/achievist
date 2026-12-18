"""Response models for the user-management and own-profile routes
(app/routers/users.py).

Shapes mirror frontend/src/types.ts (User, Profile). response_model drops
unknown keys, so each route's model must list exactly the keys its query
returns: the admin list (GET /api/users) carries the share_stats opt-in
that the created row (POST /api/users) does not, hence UserListItem.
"""

from datetime import datetime

from pydantic import BaseModel


class User(BaseModel):
    id: int
    username: str
    display_name: str | None
    avatar_url: str | None
    is_admin: bool
    created_at: datetime


class UserListItem(User):
    share_stats: bool


class Profile(BaseModel):
    display_name: str | None
    avatar_url: str | None
    background_url: str | None
    share_stats: bool
