"""Response models for the session/auth routes (app/routers/auth.py).

Shapes mirror frontend/src/types.ts (AuthStatus). SessionUser lists exactly
the columns get_session_user selects (id, username, display_name, avatar_url,
background_url, is_admin, share_stats) — response_model drops unknown keys,
so the list must match the session row, not the users-table row.
"""

from pydantic import BaseModel


class SessionUser(BaseModel):
    id: int
    username: str
    display_name: str | None
    avatar_url: str | None
    background_url: str | None
    is_admin: bool
    share_stats: bool


class AuthStatus(BaseModel):
    logged_in: bool
    user: SessionUser | None
    needs_setup: bool


class AuthSetupResponse(BaseModel):
    id: int
    username: str
    is_admin: bool


class AuthLoginResponse(BaseModel):
    id: int
    username: str
    display_name: str | None
    avatar_url: str | None
    is_admin: bool
