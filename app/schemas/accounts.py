"""Response models for the platform/account routes (app/routers/accounts.py).

Shapes mirror frontend/src/types.ts (PlatformSchema, ConnectField, Account).

Two routes need response_model_exclude_unset=True so the wire keeps its
exact keys: GET /api/platforms (CONNECT_FIELDS entries only carry the keys
each platform sets — required/secret/help/options are per-platform) and
POST /api/xbox-dedup (the no-duplicates branch returns
{"status", "removed": 0, "kept"} without kept_games; the merge branch
additionally returns kept_games and a list-valued removed).

Account.credentials values are masked by the handler (_redact_account) —
secret values become "••••••", non-secret values pass through; the model
enforces the mapping shape, never the values.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel


class ConnectField(BaseModel):
    name: str
    label: str
    type: Literal["text", "password", "select"]
    required: bool = False
    secret: bool = False
    help: str | None = None
    options: list[str] | None = None


class PlatformSchema(BaseModel):
    key: str
    label: str
    auth_type: Literal["form", "oauth"]
    fields: list[ConnectField]


class Account(BaseModel):
    id: int
    platform: str
    external_id: str
    display_name: str | None
    enabled: bool | None
    status: str | None
    last_error: str | None
    last_synced_at: datetime | None
    # values are masked by the handler for declared-secret keys; non-secret
    # values pass through as-is (GOG stores token_expires_at as a JSON number)
    credentials: dict[str, Any]


class ConnectAccountResponse(BaseModel):
    id: int
    status: Literal["connected"]


class XboxDedupResponse(BaseModel):
    status: Literal["ok"]
    kept: str | None
    removed: int | list[str]
    kept_games: int | None = None


class XboxDedupGameMerge(BaseModel):
    name: str
    kept: int
    removed: list[int]


class XboxDedupGamesResponse(BaseModel):
    status: Literal["ok"]
    merged: list[XboxDedupGameMerge]


class ServiceStatus(BaseModel):
    signed_in: bool


class PsnServiceTicketResponse(BaseModel):
    status: Literal["ok"]
    message: str
