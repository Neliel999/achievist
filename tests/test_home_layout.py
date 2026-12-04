"""
The Home dashboard layout: GET/PUT/PATCH /api/profile.

Which widgets live on Home, and in what order, is per-user state the player
edits from a customize panel, so it has to survive a reload — hence a column
on the user row rather than a localStorage key. These cover the three things
that can actually go wrong with it: an install that never customized getting
something other than what it had before, a save not round-tripping, and a
client writing a widget id the server has never heard of.
"""

import httpx
import pytest

from app import auth
from app.db import _fetchrow
from app.db.users import create_user, set_user_home_layout
from app.main import app
from app.routers.users import DEFAULT_HOME_LAYOUT, HOME_WIDGET_IDS, normalize_home_layout
from tests.conftest import requires_db

pytestmark = requires_db


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(db_conn, client, username: str = "player"):
    await create_user(db_conn, username, auth.hash_password("playerpassword1"), is_admin=True)
    await db_conn.commit()
    resp = await client.post(
        "/api/auth/login", json={"username": username, "password": "playerpassword1"}
    )
    assert resp.status_code == 200


async def test_uncustomized_profile_serves_the_pre_dashboard_layout(db_conn, client):
    """Nobody who never opened the picker should see Home change."""
    await _login(db_conn, client)

    resp = await client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json()["home_layout"] == {
        "order": ["milestones", "quick-wins", "chase-list"],
        "hidden": [],
    }


async def test_layout_is_null_until_saved(db_conn, client):
    """The default is served, not written — the column stays NULL so a later
    change to DEFAULT_HOME_LAYOUT reaches installs that never customized."""
    await _login(db_conn, client)
    row = await _fetchrow(db_conn, "SELECT home_layout FROM users WHERE username = 'player'")
    assert row["home_layout"] is None


async def test_patch_round_trips_a_custom_layout(db_conn, client):
    await _login(db_conn, client)
    layout = {
        "order": ["last-played", "milestones", "platform-breakdown"],
        "hidden": ["milestones"],
    }

    resp = await client.patch("/api/profile", json={"home_layout": layout})
    assert resp.status_code == 200
    assert resp.json()["home_layout"] == layout

    # and it is still there on the next page load
    assert (await client.get("/api/profile")).json()["home_layout"] == layout


async def test_patch_rejects_unknown_widget_ids(db_conn, client):
    await _login(db_conn, client)

    resp = await client.patch(
        "/api/profile",
        json={"home_layout": {"order": ["milestones", "trophy-cabinet"], "hidden": []}},
    )
    assert resp.status_code == 400
    assert "trophy-cabinet" in resp.json()["detail"]

    # a rejected save must not have half-applied
    assert (await client.get("/api/profile")).json()["home_layout"] == DEFAULT_HOME_LAYOUT


async def test_patch_rejects_a_non_list_order(db_conn, client):
    await _login(db_conn, client)
    resp = await client.patch("/api/profile", json={"home_layout": {"order": "milestones"}})
    assert resp.status_code == 400


async def test_patch_without_a_layout_is_a_bad_request(db_conn, client):
    await _login(db_conn, client)
    resp = await client.patch("/api/profile", json={"share_stats": True})
    assert resp.status_code == 400


async def test_patch_leaves_the_rest_of_the_profile_alone(db_conn, client):
    """The customize panel saves on every drag; it must not clear a display
    name it never sent."""
    await _login(db_conn, client)
    await client.put("/api/profile", json={"display_name": "Sam", "share_stats": True})

    await client.patch("/api/profile", json={"home_layout": {"order": ["chase-list"], "hidden": []}})

    profile = (await client.get("/api/profile")).json()
    assert profile["display_name"] == "Sam"
    assert profile["share_stats"] is True
    assert profile["home_layout"] == {"order": ["chase-list"], "hidden": []}


async def test_saving_the_profile_form_does_not_reset_the_layout(db_conn, client):
    """PUT /api/profile still replaces the form fields wholesale; the dashboard
    isn't part of that form, so it has to survive."""
    await _login(db_conn, client)
    await client.patch("/api/profile", json={"home_layout": {"order": ["quick-wins"], "hidden": []}})

    resp = await client.put("/api/profile", json={"display_name": "Sam"})
    assert resp.status_code == 200
    assert resp.json()["home_layout"] == {"order": ["quick-wins"], "hidden": []}

    assert (await client.get("/api/profile")).json()["home_layout"] == {
        "order": ["quick-wins"],
        "hidden": [],
    }


async def test_layout_is_per_user(db_conn, client):
    await _login(db_conn, client)
    await client.patch("/api/profile", json={"home_layout": {"order": ["milestones"], "hidden": []}})

    # someone else's dashboard is untouched by that save
    await create_user(db_conn, "other", auth.hash_password("otherpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/logout")
    await client.post("/api/auth/login", json={"username": "other", "password": "otherpassword1"})

    assert (await client.get("/api/profile")).json()["home_layout"] == DEFAULT_HOME_LAYOUT


async def test_anonymous_patch_is_unauthorized(db_conn, client):
    resp = await client.patch("/api/profile", json={"home_layout": {"order": [], "hidden": []}})
    assert resp.status_code == 401


async def test_an_empty_dashboard_is_allowed(db_conn, client):
    """Hiding everything is a legitimate choice, not something to "fix" back
    to the default on the next load."""
    await _login(db_conn, client)
    resp = await client.patch("/api/profile", json={"home_layout": {"order": [], "hidden": []}})
    assert resp.status_code == 200
    assert (await client.get("/api/profile")).json()["home_layout"] == {"order": [], "hidden": []}


async def test_stored_layout_with_a_dropped_widget_id_still_loads(db_conn, client):
    """Reading is lenient: a widget renamed or retired in a later release must
    not turn every profile load into a 500."""
    await _login(db_conn, client)
    await set_user_home_layout(
        db_conn, (await _fetchrow(db_conn, "SELECT id FROM users WHERE username = 'player'"))["id"],
        {"order": ["milestones", "trophy-cabinet"], "hidden": ["trophy-cabinet"]},
    )
    await db_conn.commit()

    resp = await client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json()["home_layout"] == {"order": ["milestones"], "hidden": []}


async def test_a_row_that_is_not_a_layout_falls_back_to_the_default(db_conn, client):
    """A hand-edited (or half-migrated) column must not 400 the profile page."""
    await _login(db_conn, client)
    await db_conn.execute(
        "UPDATE users SET home_layout = %s::jsonb WHERE username = 'player'", ('["milestones"]',)
    )
    await db_conn.commit()

    resp = await client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json()["home_layout"] == DEFAULT_HOME_LAYOUT


def test_normalize_keeps_hidden_widgets_in_their_order_slot():
    """Hiding then re-showing a widget puts it back where it was: `order`
    carries hidden widgets too."""
    layout = normalize_home_layout(
        {"order": ["chase-list", "milestones", "quick-wins"], "hidden": ["milestones"]}
    )
    assert layout == {"order": ["chase-list", "milestones", "quick-wins"], "hidden": ["milestones"]}


def test_normalize_dedupes_and_drops_orphan_hidden_ids():
    layout = normalize_home_layout(
        {"order": ["milestones", "milestones", "chase-list"], "hidden": ["quick-wins"]}
    )
    # quick-wins is hidden but was never placed: it has no slot to come back to
    assert layout == {"order": ["milestones", "chase-list"], "hidden": []}


def test_the_default_is_a_subset_of_the_allowlist():
    """The frontend registry and this allowlist are two halves of one
    contract; the default layout must only name ids the server accepts."""
    assert set(DEFAULT_HOME_LAYOUT["order"]) <= set(HOME_WIDGET_IDS)
    # and it is the layout Home had before it was customizable
    assert DEFAULT_HOME_LAYOUT["order"] == ["milestones", "quick-wins", "chase-list"]
