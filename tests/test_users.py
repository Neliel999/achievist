""""
DB-backed shape tests for the users router converted to typed response models
(issue #96): GET/POST /api/users, DELETE /api/users/{user_id},
GET/PUT /api/profile. They pin the wire shapes the frontend's types.ts
expects (User, Profile) — including that POST /api/users returns the
created row WITHOUT a share_stats key while the admin list carries it —
and created_at's ISO-8601 serialization.
"""

import httpx
import pytest

from app import auth
from app.db.repositories.users import create_user
from app.main import app
from app.schemas.common import StatusOk
from app.schemas.users import Profile, User, UserListItem
from tests.conftest import requires_db

pytestmark = requires_db


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login_admin(db_conn, client, username="parent") -> int:
    user = await create_user(db_conn, username, auth.hash_password("parentpassword1"), is_admin=True)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": username, "password": "parentpassword1"})
    return user["id"]


async def test_list_users_shape(db_conn, client):
    await _login_admin(db_conn, client)
    resp = await client.get("/api/users")
    assert resp.status_code == 200
    body = resp.json()
    for u in body:
        UserListItem.model_validate(u)
    assert len(body) == 1
    entry = body[0]
    assert set(entry) == set(UserListItem.model_fields)
    assert entry["username"] == "parent"
    assert entry["is_admin"] is True
    assert entry["share_stats"] is False
    # TIMESTAMPTZ serializes as ISO-8601 with Z for UTC (response model).
    assert entry["created_at"].endswith("Z")


async def test_create_user_response_has_no_share_stats_key(db_conn, client):
    await _login_admin(db_conn, client)
    resp = await client.post("/api/users", json={"username": "kid1", "password": "kidpassword1"})
    assert resp.status_code == 200
    body = resp.json()
    # The served body validates against the declared contract.
    User.model_validate(body)
    # create_user's RETURNING has no share_stats; the typed response must not
    # invent one (an optional model field would be emitted as null).
    assert set(body) == set(User.model_fields)
    assert "share_stats" not in body
    assert body["username"] == "kid1"
    assert body["is_admin"] is False
    assert body["created_at"].endswith("Z")

    listed = (await client.get("/api/users")).json()
    kid = next(u for u in listed if u["username"] == "kid1")
    UserListItem.model_validate(kid)
    assert kid["share_stats"] is False


async def test_delete_user_returns_status_ok(db_conn, client):
    await _login_admin(db_conn, client)
    created = await client.post("/api/users", json={"username": "kid1", "password": "kidpassword1"})
    kid_id = created.json()["id"]
    resp = await client.delete(f"/api/users/{kid_id}")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    StatusOk.model_validate(resp.json())
    remaining = (await client.get("/api/users")).json()
    assert {u["username"] for u in remaining} == {"parent"}


async def test_profile_get_and_put_shape(db_conn, client):
    await _login_admin(db_conn, client)
    resp = await client.get("/api/profile")
    assert resp.status_code == 200
    body = resp.json()
    Profile.model_validate(body)
    assert body == {
        "display_name": None,
        "avatar_url": None,
        "background_url": None,
        "share_stats": False,
    }

    put = await client.put("/api/profile", json={"share_stats": True, "display_name": "Mom"})
    assert put.status_code == 200
    saved = put.json()
    Profile.model_validate(saved)
    assert saved == {
        "display_name": "Mom",
        "avatar_url": None,
        "background_url": None,
        "share_stats": True,
    }

    again = (await client.get("/api/profile")).json()
    assert again["share_stats"] is True
    assert again["display_name"] == "Mom"


async def test_users_routes_require_auth_or_admin(db_conn, client):
    assert (await client.get("/api/users")).status_code == 401
    assert (await client.post("/api/users", json={"username": "x", "password": "password123"})).status_code == 401
    assert (await client.delete("/api/users/1")).status_code == 401

    # /api/profile needs any logged-in user; /api/users* needs admin.
    await create_user(db_conn, "kid", auth.hash_password("kidpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": "kid", "password": "kidpassword1"})
    assert (await client.get("/api/users")).status_code == 403
    assert (await client.get("/api/profile")).status_code == 200
