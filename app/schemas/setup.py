"""Response models for the sign-in flow routes (app/routers/setup.py).

Shapes mirror the hand-maintained interfaces in frontend/src/api.ts
(XboxSetupResponse, XboxSetupPollResponse, inline gog types).

XboxSetupPollResponse is one model for two wire shapes — {"status": "pending"}
vs the full "done" body — so the poll route declares
response_model_exclude_unset=True: fields absent from the handler's dict are
not emitted, which keeps the pending body key-exact (no null xuid/message/
env_hint invented on the wire).
"""

from pydantic import BaseModel


class XboxSetupResponse(BaseModel):
    user_code: str
    verification_uri: str
    device_code: str
    # Advisory metadata only: the UI flow runs on user_code/verification_uri/
    # device_code (fail-fast validated in the route); a missing expires_in is
    # tolerated as null.
    expires_in_seconds: int | None
    interval: int
    instructions: str


class XboxSetupPollResponse(BaseModel):
    status: str
    xuid: str | None = None
    message: str | None = None
    env_hint: str | None = None


class GogSetupResponse(BaseModel):
    authorize_url: str


class GogSetupSubmitResponse(BaseModel):
    status: str
    id: int
    external_id: str
    username: str | None
