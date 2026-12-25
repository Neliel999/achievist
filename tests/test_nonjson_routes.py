"""
Wire pins for the non-JSON API routes that tests/test_route_inventory.py
exempts from the response_model assertion (issue #96 criterion 1, exemption
tracked under epic #110): the two 204 DELETEs answer with an empty body.
(/api/img streams upstream bytes — its route behavior is covered in
tests/test_imgproxy.py.)
"""

import httpx
import pytest

from app import auth
from app.db.repositories.accounts import upsert_account
from app.db.repositories.users import create_user
from app.main import app
from tests.conftest import requires_db

pytestmark = requires_db


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(db_conn, client, username: str, is_admin: bool):
    user = await create_user(db_conn, username, auth.hash_password("password1234"), is_admin=is_admin)
    await db_conn.commit()
    resp = await client.post("/api/auth/login", json={"username": username, "password": "password1234"})
    assert resp.status_code == 200
    return user


async def test_delete_account_answers_204_with_empty_body(db_conn, client):
    user = await _login(db_conn, client, "nonjson_user", is_admin=False)
    account_id = await upsert_account(db_conn, user["id"], "steam", "111", {})
    await db_conn.commit()

    resp = await client.delete(f"/api/accounts/{account_id}")
    assert resp.status_code == 204
    assert resp.content == b""


async def test_delete_backup_answers_204_with_empty_body(db_conn, client):
    await _login(db_conn, client, "nonjson_admin", is_admin=True)

    resp = await client.delete("/api/backups/pantheon-20260101-000000.dump")
    assert resp.status_code == 204
    assert resp.content == b""
