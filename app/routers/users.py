"""User management (admin) and own-profile routes."""

from fastapi import APIRouter, Depends, HTTPException

from app import auth
from app.db import get_pool
from app.db.users import (
    create_user,
    delete_user,
    get_user_by_username,
    list_users as db_list_users,
    set_user_home_layout,
    update_user_profile,
)
from app.deps import require_admin, require_user

router = APIRouter()


@router.get("/api/users")
async def list_users(admin: dict = Depends(require_admin)):
    pool = await get_pool()
    async with pool.connection() as conn:
        return await db_list_users(conn)


@router.post("/api/users")
async def create_user_account(payload: dict, admin: dict = Depends(require_admin)):
    """Admin-only: create an account for a family member (e.g. a child)."""
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    if not username or len(password) < 8:
        raise HTTPException(status_code=400, detail="Username required; password must be 8+ characters")
    pool = await get_pool()
    async with pool.connection() as conn:
        if await get_user_by_username(conn, username):
            raise HTTPException(status_code=400, detail="That username is already taken")
        user = await create_user(
            conn, username, auth.hash_password(password),
            display_name=payload.get("display_name"), is_admin=bool(payload.get("is_admin")),
        )
        return user


@router.delete("/api/users/{user_id}")
async def delete_user_account(user_id: int, admin: dict = Depends(require_admin)):
    if user_id == admin["id"]:
        raise HTTPException(status_code=400, detail="Can't delete your own account while logged in as it")
    pool = await get_pool()
    async with pool.connection() as conn:
        await delete_user(conn, user_id)
    return {"status": "ok"}


# ── Home dashboard layout ─────────────────────────────────────────────────
# Which widgets a user may put on their Home dashboard. This is the server's
# half of a contract: the frontend widget registry (features/home/widgets)
# defines the widgets themselves and the same ids, and the two lists have to
# stay in step — an id the frontend knows but this tuple doesn't gets
# rejected on save, and one that disappears here leaves a stale id the
# frontend drops on load.
HOME_WIDGET_IDS = (
    "milestones",
    "quick-wins",
    "chase-list",
    "last-played",
    "recent-unlocks",
    "platform-breakdown",
)

# What everyone saw before the dashboard was customizable, so an install that
# never touches the picker looks exactly as it did. Only the first three:
# last-played/recent-unlocks/platform-breakdown are opt-in additions.
DEFAULT_HOME_LAYOUT = {"order": ["milestones", "quick-wins", "chase-list"], "hidden": []}

# Grid geometry and per-widget settings a saved layout may carry, mirrored by
# the frontend (widgets/registry.tsx): sizes are spans on a 6-column grid, and
# each widget's `settings` object is validated against its own rules here.
HOME_GRID_COLS = 6
HOME_GRID_MAX_ROWS = 8
# Schema v2 stores each widget's grid position (x, y) alongside its spans, so
# the drag grid can place cards without re-deriving them from `order`. Layouts
# saved before v2 (no `version`, no x/y) are migrated on read and on save by
# shelf-packing `order` with the default spans.
LAYOUT_SCHEMA_VERSION = 2
HOME_GRID_MAX_Y = 63
HOME_DEFAULT_W = 6
HOME_DEFAULT_H = 3
WIDGET_INT_SETTINGS = {
    "last-played": {
        "count": (1, 20),       # games held in the swipeable carousel
        "autoplaySec": (0, 60),  # carousel auto-advance; 0 = off
    },
    "recent-unlocks": {"days": (1, 90)},   # look-back window for the unlock feed
}
WIDGET_ENUM_SETTINGS = {
    "platform-breakdown": {"chart": ("list", "pie", "donut", "bar")},
}


def _normalize_widget_prefs(widget_id: str, prefs, *, strict: bool) -> dict:
    """Sanitize one widget's prefs ({"w", "h", "settings"}); {} when nothing valid remains.

    Strict (a client submitting a layout) turns anything invalid into a 400;
    lenient (re-reading a stored row) drops it, so a rule tightened in a later
    release never breaks loading an old layout.
    """
    if not isinstance(prefs, dict):
        if strict:
            raise HTTPException(status_code=400, detail=f"home_layout.widgets.{widget_id} must be an object")
        return {}
    entry: dict = {}
    for key, top in (("w", HOME_GRID_COLS), ("h", HOME_GRID_MAX_ROWS)):
        value = prefs.get(key)
        if value is None:
            continue
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= top:
            if strict:
                raise HTTPException(
                    status_code=400,
                    detail=f"home_layout.widgets.{widget_id}.{key} must be an integer 1..{top}",
                )
            continue
        entry[key] = value
    # Schema v2 grid position. Optional per entry — a layout that only carries
    # spans gets positions assigned by _pack_widget_positions below.
    for key, lo, hi in (("x", 0, HOME_GRID_COLS - 1), ("y", 0, HOME_GRID_MAX_Y)):
        value = prefs.get(key)
        if value is None:
            continue
        if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
            if strict:
                raise HTTPException(
                    status_code=400,
                    detail=f"home_layout.widgets.{widget_id}.{key} must be an integer {lo}..{hi}",
                )
            continue
        entry[key] = value
    settings = prefs.get("settings")
    if settings is not None:
        if not isinstance(settings, dict):
            if strict:
                raise HTTPException(
                    status_code=400, detail=f"home_layout.widgets.{widget_id}.settings must be an object"
                )
        else:
            int_rules = WIDGET_INT_SETTINGS.get(widget_id, {})
            enum_rules = WIDGET_ENUM_SETTINGS.get(widget_id, {})
            norm_settings: dict = {}
            for key, value in settings.items():
                if key in int_rules:
                    lo, hi = int_rules[key]
                    if isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi:
                        norm_settings[key] = value
                    elif strict:
                        raise HTTPException(
                            status_code=400,
                            detail=f"home_layout.widgets.{widget_id}.settings.{key} must be an integer {lo}..{hi}",
                        )
                elif key in enum_rules:
                    if value in enum_rules[key]:
                        norm_settings[key] = value
                    elif strict:
                        raise HTTPException(
                            status_code=400,
                            detail=f"home_layout.widgets.{widget_id}.settings.{key} must be one of: {', '.join(enum_rules[key])}",
                        )
                elif strict:
                    raise HTTPException(
                        status_code=400, detail=f"unknown setting '{key}' for widget '{widget_id}'"
                    )
            if norm_settings:
                entry["settings"] = norm_settings
    return entry


def _pack_widget_positions(order: list, widgets: dict) -> None:
    """Give x/y to widget entries that lack them (schema v1 -> v2 migration).

    Shelf-packs in `order` sequence: each widget takes the next free slot on
    the current row (default span is a full-width 6x3, so the default dashboard
    stays the stacked full-width page it always was), wrapping to a new row
    when the span would overflow the 6 columns. Entries that already carry a
    position keep it.
    """
    cursor_x = 0
    cursor_y = 0
    row_h = 0
    for wid in order:
        entry = widgets.get(wid)
        if entry is None:
            continue
        w = entry.get("w", HOME_DEFAULT_W)
        h = entry.get("h", HOME_DEFAULT_H)
        if cursor_x + w > HOME_GRID_COLS:
            cursor_x = 0
            cursor_y += row_h
            row_h = 0
        if "x" not in entry or "y" not in entry:
            entry["x"] = cursor_x
            entry["y"] = cursor_y
        cursor_x += w
        row_h = max(row_h, h)
    # Widget keys not in `order` shouldn't survive the allowlist filter, but a
    # hand-edited row gets a position too rather than a missing one.
    for entry in widgets.values():
        entry.setdefault("x", 0)
        entry.setdefault("y", cursor_y)


def normalize_home_layout(payload, *, strict: bool = True) -> dict:
    """Validate a submitted layout and return it in canonical shape.

    `order` is every widget the user has, visible or not, in render order;
    `hidden` names the subset that renders nothing. Keeping hidden widgets in
    `order` is what lets "hide then show again" put a widget back where it
    was instead of at the bottom.

    A submitted (`strict`) layout naming an id that isn't in
    HOME_WIDGET_IDS is a 400: a client asking for a widget that no longer
    exists should hear about it, not silently get something else. A *stored*
    layout is read leniently instead — a widget that was renamed or dropped
    in a later release must not turn every GET /api/profile into an error.
    """
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=400,
            detail="home_layout must be an object with 'order' and 'hidden' lists",
        )
    order = payload.get("order", [])
    hidden = payload.get("hidden", [])
    for name, value in (("order", order), ("hidden", hidden)):
        if not isinstance(value, list) or not all(isinstance(w, str) for w in value):
            raise HTTPException(status_code=400, detail=f"home_layout.{name} must be a list of widget ids")

    unknown = sorted((set(order) | set(hidden)) - set(HOME_WIDGET_IDS))
    if unknown and strict:
        raise HTTPException(
            status_code=400,
            detail=f"unknown widget id(s): {', '.join(unknown)}",
        )

    # Schema version: a client from a newer release (higher version) is a 400
    # in strict mode — its layout may use fields this build doesn't know. Any
    # accepted layout is stored stamped at the current version.
    version = payload.get("version")
    if version is not None:
        if not isinstance(version, int) or isinstance(version, bool) or not 1 <= version:
            if strict:
                raise HTTPException(
                    status_code=400, detail=f"home_layout.version must be a positive integer <= {LAYOUT_SCHEMA_VERSION}"
                )
        elif version > LAYOUT_SCHEMA_VERSION and strict:
            raise HTTPException(
                status_code=400,
                detail=f"home_layout.version {version} is newer than this server supports ({LAYOUT_SCHEMA_VERSION})",
            )

    # De-duplicated in place, and `hidden` folded to the ids that are actually
    # in `order` — a hidden id with no order position could never be shown.
    # Anything not in the allowlist is already a 400 in strict mode, so this
    # filter only ever bites on a lenient re-read of stored data.
    keep = [w for w in order if w in HOME_WIDGET_IDS]
    seen: list[str] = []
    for widget in keep:
        if widget not in seen:
            seen.append(widget)
    hidden_set = set(hidden)
    result = {"order": seen, "hidden": [w for w in seen if w in hidden_set], "version": LAYOUT_SCHEMA_VERSION}

    # Optional per-widget prefs (grid spans + settings). Absent stays absent so
    # a layout saved before this existed round-trips byte-identical.
    widgets = payload.get("widgets")
    if widgets is not None:
        if not isinstance(widgets, dict):
            raise HTTPException(
                status_code=400, detail="home_layout.widgets must be an object keyed by widget id"
            )
        norm_widgets: dict = {}
        for wid, prefs in widgets.items():
            if wid not in HOME_WIDGET_IDS:
                if strict:
                    raise HTTPException(status_code=400, detail=f"unknown widget id(s): {wid}")
                continue
            entry = _normalize_widget_prefs(wid, prefs, strict=strict)
            if entry:
                norm_widgets[wid] = entry
        if norm_widgets:
            _pack_widget_positions(seen, norm_widgets)
            result["widgets"] = norm_widgets
    return result


def default_home_layout() -> dict:
    """A fresh copy of the default — callers may hand it to a response, and a
    shared list would be one accidental mutation away from leaking."""
    return {
        "order": list(DEFAULT_HOME_LAYOUT["order"]),
        "hidden": [],
        "version": LAYOUT_SCHEMA_VERSION,
    }


def _home_layout_for(user: dict) -> dict:
    """The layout to serve: the stored one, or the default when never set."""
    stored = user.get("home_layout")
    # Nothing stored, or something that isn't a layout at all (a hand-edited
    # row). A read must never fail over it — the default dashboard is a
    # perfectly good answer, and the next save overwrites the nonsense.
    if not isinstance(stored, dict) or not stored:
        return default_home_layout()
    return normalize_home_layout(stored, strict=False)


def _profile_payload(user: dict) -> dict:
    return {
        "display_name": user["display_name"],
        "avatar_url": user["avatar_url"],
        "background_url": user["background_url"],
        "share_stats": user["share_stats"],
        # Never null: the client doesn't have to know about the fallback.
        "home_layout": _home_layout_for(user),
    }


@router.get("/api/profile")
async def get_profile(user: dict = Depends(require_user)):
    return _profile_payload(user)


@router.put("/api/profile")
async def update_profile(payload: dict, user: dict = Depends(require_user)):
    display_name = (payload.get("display_name") or "").strip() or None
    avatar_url = (payload.get("avatar_url") or "").strip() or None
    background_url = (payload.get("background_url") or "").strip() or None
    share_stats = bool(payload.get("share_stats"))
    pool = await get_pool()
    async with pool.connection() as conn:
        await update_user_profile(conn, user["id"], display_name, avatar_url, share_stats, background_url)
    return {
        "display_name": display_name,
        "avatar_url": avatar_url,
        "background_url": background_url,
        "share_stats": share_stats,
        # Untouched by PUT (the profile form doesn't carry it) — echoed back
        # so the response keeps the same shape as GET.
        "home_layout": _home_layout_for(user),
    }


@router.patch("/api/profile")
async def patch_profile(payload: dict, user: dict = Depends(require_user)):
    """Partial profile update.

    Exists for the Home dashboard, whose customize mode saves on every edit.
    It is a PATCH rather than a PUT because the dashboard knows nothing about
    display_name/background_url and must not have to re-send them to avoid
    clearing them.
    """
    if "home_layout" not in payload:
        raise HTTPException(status_code=400, detail="nothing to update")
    layout = normalize_home_layout(payload["home_layout"])
    pool = await get_pool()
    async with pool.connection() as conn:
        await set_user_home_layout(conn, user["id"], layout)
    return {**_profile_payload(user), "home_layout": layout}
