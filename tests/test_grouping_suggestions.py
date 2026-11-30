"""
DB-backed tests for GET /api/games/grouping-suggestions and its dismiss
endpoint. The matching rules themselves are in test_grouping.py.
"""

from tests.conftest import requires_db
from app import db
# `client` is a pytest fixture; importing it makes it available to this module.
from tests.test_game_groups import _group, _setup, client  # noqa: F401

pytestmark = requires_db


async def test_grouping_suggestions_list_unconfirmed_matches(db_conn, client):
    g = await _setup(db_conn, client)

    r = await client.get("/api/games/grouping-suggestions")
    assert r.status_code == 200, r.text
    [suggestion] = r.json()["suggestions"]
    assert [x["platform_game_id"] for x in suggestion["games"]] == [g["steam"], g["gog"]]
    assert {x["platform"] for x in suggestion["games"]} == {"steam", "gog"}


async def test_dismissed_entries_are_not_suggested_again(db_conn, client):
    g = await _setup(db_conn, client)

    r = await client.post(
        "/api/games/grouping-suggestions/dismiss",
        params=[("ids", g["steam"]), ("ids", g["gog"])],
    )
    assert r.status_code == 200, r.text
    assert r.json() == {"dismissed": 1}

    r = await client.get("/api/games/grouping-suggestions")
    assert r.json() == {"suggestions": []}


async def test_grouped_entries_are_not_suggested(db_conn, client):
    g = await _setup(db_conn, client)
    await _group(client, g["steam"], g["gog"])

    r = await client.get("/api/games/grouping-suggestions")
    assert r.json() == {"suggestions": []}


async def test_dismiss_rejects_a_game_outside_the_callers_library(db_conn, client):
    g = await _setup(db_conn, client)
    foreign = await db.upsert_platform_game(db_conn, "psn", "300", "Someone Elses Game", None, 5)
    await db_conn.commit()

    r = await client.post("/api/games/grouping-suggestions/dismiss", params={"ids": foreign})
    assert r.status_code == 404
    assert (await client.get("/api/games/grouping-suggestions")).json()["suggestions"]
