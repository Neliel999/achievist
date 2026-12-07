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
from app.routers.users import (
    DEFAULT_HOME_LAYOUT,
    HOME_WIDGET_IDS,
    LAYOUT_SCHEMA_VERSION,
    default_home_layout,
    normalize_home_layout,
)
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
        "version": LAYOUT_SCHEMA_VERSION,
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
    saved = {**layout, "version": LAYOUT_SCHEMA_VERSION}
    assert resp.json()["home_layout"] == saved

    # and it is still there on the next page load
    assert (await client.get("/api/profile")).json()["home_layout"] == saved


async def test_patch_rejects_unknown_widget_ids(db_conn, client):
    await _login(db_conn, client)

    resp = await client.patch(
        "/api/profile",
        json={"home_layout": {"order": ["milestones", "trophy-cabinet"], "hidden": []}},
    )
    assert resp.status_code == 400
    assert "trophy-cabinet" in resp.json()["detail"]

    # a rejected save must not have half-applied
    assert (await client.get("/api/profile")).json()["home_layout"] == default_home_layout()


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
    assert profile["home_layout"] == {
        "order": ["chase-list"],
        "hidden": [],
        "version": LAYOUT_SCHEMA_VERSION,
    }


async def test_saving_the_profile_form_does_not_reset_the_layout(db_conn, client):
    """PUT /api/profile still replaces the form fields wholesale; the dashboard
    isn't part of that form, so it has to survive."""
    await _login(db_conn, client)
    await client.patch("/api/profile", json={"home_layout": {"order": ["quick-wins"], "hidden": []}})

    resp = await client.put("/api/profile", json={"display_name": "Sam"})
    assert resp.status_code == 200
    stamped = {"order": ["quick-wins"], "hidden": [], "version": LAYOUT_SCHEMA_VERSION}
    assert resp.json()["home_layout"] == stamped

    assert (await client.get("/api/profile")).json()["home_layout"] == stamped


async def test_layout_is_per_user(db_conn, client):
    await _login(db_conn, client)
    await client.patch("/api/profile", json={"home_layout": {"order": ["milestones"], "hidden": []}})

    # someone else's dashboard is untouched by that save
    await create_user(db_conn, "other", auth.hash_password("otherpassword1"), is_admin=False)
    await db_conn.commit()
    await client.post("/api/auth/logout")
    await client.post("/api/auth/login", json={"username": "other", "password": "otherpassword1"})

    assert (await client.get("/api/profile")).json()["home_layout"] == default_home_layout()


async def test_anonymous_patch_is_unauthorized(db_conn, client):
    resp = await client.patch("/api/profile", json={"home_layout": {"order": [], "hidden": []}})
    assert resp.status_code == 401


async def test_an_empty_dashboard_is_allowed(db_conn, client):
    """Hiding everything is a legitimate choice, not something to "fix" back
    to the default on the next load."""
    await _login(db_conn, client)
    resp = await client.patch("/api/profile", json={"home_layout": {"order": [], "hidden": []}})
    assert resp.status_code == 200
    assert (await client.get("/api/profile")).json()["home_layout"] == {
        "order": [],
        "hidden": [],
        "version": LAYOUT_SCHEMA_VERSION,
    }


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
    assert resp.json()["home_layout"] == {
        "order": ["milestones"],
        "hidden": [],
        "version": LAYOUT_SCHEMA_VERSION,
    }


async def test_a_row_that_is_not_a_layout_falls_back_to_the_default(db_conn, client):
    """A hand-edited (or half-migrated) column must not 400 the profile page."""
    await _login(db_conn, client)
    await db_conn.execute(
        "UPDATE users SET home_layout = %s::jsonb WHERE username = 'player'", ('["milestones"]',)
    )
    await db_conn.commit()

    resp = await client.get("/api/profile")
    assert resp.status_code == 200
    assert resp.json()["home_layout"] == default_home_layout()


def test_normalize_keeps_hidden_widgets_in_their_order_slot():
    """Hiding then re-showing a widget puts it back where it was: `order`
    carries hidden widgets too."""
    layout = normalize_home_layout(
        {"order": ["chase-list", "milestones", "quick-wins"], "hidden": ["milestones"]}
    )
    assert layout == {
        "order": ["chase-list", "milestones", "quick-wins"],
        "hidden": ["milestones"],
        "version": LAYOUT_SCHEMA_VERSION,
    }


def test_normalize_dedupes_and_drops_orphan_hidden_ids():
    layout = normalize_home_layout(
        {"order": ["milestones", "milestones", "chase-list"], "hidden": ["quick-wins"]}
    )
    # quick-wins is hidden but was never placed: it has no slot to come back to
    assert layout == {
        "order": ["milestones", "chase-list"],
        "hidden": [],
        "version": LAYOUT_SCHEMA_VERSION,
    }


def test_the_default_is_a_subset_of_the_allowlist():
    """The frontend registry and this allowlist are two halves of one
    contract; the default layout must only name ids the server accepts."""
    assert set(DEFAULT_HOME_LAYOUT["order"]) <= set(HOME_WIDGET_IDS)
    # and it is the layout Home had before it was customizable
    assert DEFAULT_HOME_LAYOUT["order"] == ["milestones", "quick-wins", "chase-list"]


# ── Per-widget prefs (sizes + settings) ────────────────────────────────────


async def test_patch_round_trips_widget_prefs(db_conn, client):
    await _login(db_conn, client)
    layout = {
        "order": ["milestones", "last-played", "platform-breakdown"],
        "hidden": [],
        "widgets": {
            "last-played": {"w": 3, "h": 2, "settings": {"count": 8}},
            "platform-breakdown": {"settings": {"chart": "pie"}},
        },
    }
    resp = await client.patch("/api/profile", json={"home_layout": layout})
    assert resp.status_code == 200
    # schema v2 stamps the version and shelf-packs the missing x/y positions:
    # last-played (w=3) takes the first half-row, platform-breakdown (default
    # w=6) wraps to the next row
    saved = {
        **layout,
        "version": LAYOUT_SCHEMA_VERSION,
        "widgets": {
            "last-played": {"w": 3, "h": 2, "x": 0, "y": 0, "settings": {"count": 8}},
            "platform-breakdown": {"x": 0, "y": 2, "settings": {"chart": "pie"}},
        },
    }
    assert resp.json()["home_layout"] == saved
    assert (await client.get("/api/profile")).json()["home_layout"] == saved


async def test_patch_without_widgets_keeps_the_key_absent(db_conn, client):
    """A layout saved before prefs existed round-trips without gaining an empty
    widgets key (it does gain the schema version stamp)."""
    await _login(db_conn, client)
    layout = {"order": ["milestones"], "hidden": []}
    resp = await client.patch("/api/profile", json={"home_layout": layout})
    assert resp.status_code == 200
    assert resp.json()["home_layout"] == {**layout, "version": LAYOUT_SCHEMA_VERSION}


async def test_patch_rejects_unknown_widget_id_in_widgets(db_conn, client):
    await _login(db_conn, client)
    resp = await client.patch(
        "/api/profile",
        json={"home_layout": {"order": ["milestones"], "hidden": [], "widgets": {"trophy-cabinet": {"w": 2}}}},
    )
    assert resp.status_code == 400


async def test_patch_rejects_out_of_range_sizes(db_conn, client):
    await _login(db_conn, client)
    for bad in (
        {"w": 0}, {"w": 7}, {"h": 0}, {"h": 9}, {"w": "wide"}, {"w": True},
        {"x": -1}, {"x": 6}, {"y": -1}, {"y": 64}, {"x": 1.5}, {"y": True},
    ):
        resp = await client.patch(
            "/api/profile",
            json={"home_layout": {"order": ["milestones"], "hidden": [], "widgets": {"milestones": bad}}},
        )
        assert resp.status_code == 400, bad


async def test_patch_rejects_bad_settings(db_conn, client):
    await _login(db_conn, client)
    bad_settings = [
        ("last-played", {"count": 0}),
        ("last-played", {"count": 21}),
        ("last-played", {"count": "five"}),
        ("last-played", {"autoplaySec": -1}),
        ("last-played", {"autoplaySec": 61}),
        ("last-played", {"autoplaySec": "5"}),
        ("last-played", {"speed": 3}),            # unknown key for this widget
        ("recent-unlocks", {"days": 0}),
        ("recent-unlocks", {"days": 91}),
        ("platform-breakdown", {"chart": "radar"}),
        ("platform-breakdown", {"chart": "pie", "count": 3}),  # count not valid here
    ]
    for wid, settings in bad_settings:
        resp = await client.patch(
            "/api/profile",
            json={"home_layout": {"order": ["milestones"], "hidden": [], "widgets": {wid: {"settings": settings}}}},
        )
        assert resp.status_code == 400, (wid, settings)


async def test_stored_prefs_with_dropped_widget_or_bad_values_still_load(db_conn, client):
    """Lenient read: retired widget ids and invalid values in a stored row are
    dropped, never a 500 on profile load."""
    await _login(db_conn, client)
    uid = (await _fetchrow(db_conn, "SELECT id FROM users WHERE username = 'player'"))["id"]
    await set_user_home_layout(
        db_conn,
        uid,
        {
            "order": ["milestones", "last-played"],
            "hidden": [],
            "widgets": {
                "trophy-cabinet": {"w": 2},                       # retired widget
                "last-played": {"w": 99, "settings": {"count": 500, "nope": 1}},
            },
        },
    )
    await db_conn.commit()
    resp = await client.get("/api/profile")
    assert resp.status_code == 200
    # everything invalid is dropped; nothing valid remained, so no widgets key
    assert resp.json()["home_layout"] == {
        "order": ["milestones", "last-played"],
        "hidden": [],
        "version": LAYOUT_SCHEMA_VERSION,
    }


def test_normalize_keeps_valid_prefs_and_drops_invalid_ones_leniently():
    layout = normalize_home_layout(
        {
            "order": ["last-played"],
            "hidden": [],
            "widgets": {
                "last-played": {"w": 3, "settings": {"count": 8}},
                "platform-breakdown": {"settings": {"chart": "pie"}},
            },
        },
        strict=False,
    )
    assert layout["version"] == LAYOUT_SCHEMA_VERSION
    assert layout["widgets"] == {
        "last-played": {"w": 3, "x": 0, "y": 0, "settings": {"count": 8}},
        "platform-breakdown": {"x": 0, "y": 0, "settings": {"chart": "pie"}},
    }


# ── Schema v2: version stamp + grid positions (x/y) ───────────────────────


async def test_patch_stamps_the_schema_version(db_conn, client):
    """A v1 client (no version field) is upgraded on save, not rejected."""
    await _login(db_conn, client)
    resp = await client.patch(
        "/api/profile", json={"home_layout": {"order": ["milestones"], "hidden": [], "version": 1}}
    )
    assert resp.status_code == 200
    assert resp.json()["home_layout"]["version"] == LAYOUT_SCHEMA_VERSION


async def test_patch_rejects_a_newer_schema_version(db_conn, client):
    """A layout written by a newer client may use fields this build doesn't
    understand — refusing it beats silently mangling it."""
    await _login(db_conn, client)
    for bad_version in (LAYOUT_SCHEMA_VERSION + 1, "two", True, 0):
        resp = await client.patch(
            "/api/profile",
            json={"home_layout": {"order": ["milestones"], "hidden": [], "version": bad_version}},
        )
        assert resp.status_code == 400, bad_version


async def test_patch_round_trips_grid_positions(db_conn, client):
    """v2 layouts carry each widget's x/y; they round-trip untouched."""
    await _login(db_conn, client)
    layout = {
        "order": ["milestones", "last-played"],
        "hidden": [],
        "widgets": {
            "milestones": {"x": 0, "y": 0, "w": 3, "h": 3},
            "last-played": {"x": 3, "y": 0, "w": 3, "h": 3, "settings": {"count": 5, "autoplaySec": 0}},
        },
    }
    resp = await client.patch("/api/profile", json={"home_layout": layout})
    assert resp.status_code == 200
    saved = {**layout, "version": LAYOUT_SCHEMA_VERSION}
    assert resp.json()["home_layout"] == saved
    assert (await client.get("/api/profile")).json()["home_layout"] == saved


async def test_legacy_layout_is_migrated_to_v2_on_save(db_conn, client):
    """A layout saved before positions existed gets them shelf-packed in
    `order` sequence (default span 6x3 = a full row each)."""
    await _login(db_conn, client)
    layout = {
        "order": ["milestones", "last-played", "chase-list"],
        "hidden": [],
        "widgets": {"last-played": {"w": 3, "h": 2, "settings": {"count": 8}}},
    }
    resp = await client.patch("/api/profile", json={"home_layout": layout})
    assert resp.status_code == 200
    saved = resp.json()["home_layout"]
    assert saved["version"] == LAYOUT_SCHEMA_VERSION
    # last-played is the only positioned entry: first slot of the first row
    assert saved["widgets"] == {"last-played": {"w": 3, "h": 2, "x": 0, "y": 0, "settings": {"count": 8}}}


async def test_stored_v1_layout_is_migrated_on_read(db_conn, client):
    """Lenient read migrates too: an old row gains version + positions, so the
    drag grid has somewhere to put every card."""
    await _login(db_conn, client)
    uid = (await _fetchrow(db_conn, "SELECT id FROM users WHERE username = 'player'"))["id"]
    await set_user_home_layout(
        db_conn,
        uid,
        {
            "order": ["milestones", "last-played"],
            "hidden": [],
            "widgets": {"last-played": {"w": 4, "h": 2, "settings": {"count": 8, "autoplaySec": 10}}},
        },
    )
    await db_conn.commit()
    resp = await client.get("/api/profile")
    assert resp.status_code == 200
    layout = resp.json()["home_layout"]
    assert layout["version"] == LAYOUT_SCHEMA_VERSION
    assert layout["widgets"]["last-played"] == {
        "w": 4,
        "h": 2,
        "x": 0,
        "y": 0,
        "settings": {"count": 8, "autoplaySec": 10},
    }


def test_normalize_packs_positions_in_order_sequence():
    """Shelf-packing: a 3-wide widget leaves room for another 3-wide on the
    same row; a full-width one wraps."""
    layout = normalize_home_layout(
        {
            "order": ["last-played", "recent-unlocks", "milestones"],
            "hidden": [],
            "widgets": {
                "last-played": {"w": 3, "h": 2},
                "recent-unlocks": {"w": 3, "h": 4},
                "milestones": {"w": 6, "h": 3},
            },
        }
    )
    assert layout["widgets"] == {
        "last-played": {"w": 3, "h": 2, "x": 0, "y": 0},
        "recent-unlocks": {"w": 3, "h": 4, "x": 3, "y": 0},
        "milestones": {"w": 6, "h": 3, "x": 0, "y": 4},
    }


async def test_autoplay_sec_round_trips_within_bounds(db_conn, client):
    await _login(db_conn, client)
    for good in (0, 5, 60):
        resp = await client.patch(
            "/api/profile",
            json={
                "home_layout": {
                    "order": ["last-played"],
                    "hidden": [],
                    "widgets": {"last-played": {"settings": {"autoplaySec": good}}},
                }
            },
        )
        assert resp.status_code == 200, good
        assert resp.json()["home_layout"]["widgets"]["last-played"]["settings"]["autoplaySec"] == good
