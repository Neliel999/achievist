"""
Year recap ("Wrapped") computation and share-card rendering.

Lives in its own module so main.py only grows thin routes, mirroring the
milestones.py shared-definition pattern. All day/month/hour boundaries are UTC:
every extraction goes through `unlocked_at AT TIME ZONE 'UTC'`, and the year
window is built with make_timestamptz(..., 'UTC') so a non-UTC session
timezone can never shift a boundary.

Only achievements with a genuine unlocked_at inside the target year are
counted; unlocks with a NULL timestamp (legacy Xbox 360 rows, backfilled
syncs) are reported in the payload's coverage block so the UI can say the
numbers may differ from official platform wrap-ups.
"""

import io
from datetime import datetime, timezone

import httpx
from fastapi import HTTPException

from app import db, milestones

MIN_YEAR = 2023


def current_year() -> int:
    return datetime.now(timezone.utc).year


def validate_year(year: int) -> None:
    if year < MIN_YEAR or year > current_year():
        raise HTTPException(
            status_code=422,
            detail=f"year must be between {MIN_YEAR} and {current_year()}",
        )


# %s order for every query built on these fragments: user_id, year, year + 1.
# _UNLOCK_FROM ends before WHERE so the top-games query can add its LEFT JOIN
# (igdb_games) between the JOINs and the WHERE.
_UNLOCK_FROM = """
FROM user_achievements ua
JOIN achievements a ON a.id = ua.achievement_id
JOIN platform_games pg ON pg.id = a.platform_game_id
JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
"""
_UNLOCK_WHERE = """
WHERE ua.unlocked = true AND ua.unlocked_at IS NOT NULL
  AND ua.unlocked_at >= make_timestamptz(%s, 1, 1, 0, 0, 0, 'UTC')
  AND ua.unlocked_at <  make_timestamptz(%s, 1, 1, 0, 0, 0, 'UTC')
"""
_UNLOCK_FROM_WHERE = _UNLOCK_FROM + _UNLOCK_WHERE


async def compute_recap(conn, user_id: int, year: int) -> dict:
    """Run every aggregate for one (user, year) and assemble the payload."""
    args = (user_id, year, year + 1)
    base = _UNLOCK_FROM_WHERE

    coverage_row = await db._fetchrow(
        conn,
        """
        SELECT COUNT(*) AS total,
               COUNT(*) FILTER (WHERE ua.unlocked_at IS NOT NULL) AS with_ts
        FROM user_achievements ua
        JOIN linked_accounts la ON la.id = ua.linked_account_id AND la.user_id = %s
        WHERE ua.unlocked = true
        """,
        user_id,
    )

    totals_row = await db._fetchrow(
        conn,
        f"""
        SELECT COUNT(*) AS unlocks,
               COALESCE(SUM(a.points), 0) AS points,
               COUNT(DISTINCT a.platform_game_id) AS games_played
        {base}
        """,
        *args,
    )

    mastered_row = await db._fetchrow(
        conn,
        """
        SELECT COUNT(*) AS mastered
        FROM user_games ug
        JOIN linked_accounts la ON la.id = ug.linked_account_id AND la.user_id = %s
        WHERE ug.completion_pct >= 100
        """,
        user_id,
    )

    platform_rows = await db._fetch(
        conn,
        f"""
        SELECT pg.platform, COUNT(*) AS unlocks
        {base}
        GROUP BY pg.platform
        ORDER BY unlocks DESC, pg.platform ASC
        """,
        *args,
    )

    monthly_rows = await db._fetch(
        conn,
        f"""
        SELECT EXTRACT(MONTH FROM ua.unlocked_at AT TIME ZONE 'UTC')::int AS month,
               COUNT(*) AS cnt
        {base}
        GROUP BY 1
        ORDER BY 1
        """,
        *args,
    )

    top_game_rows = await db._fetch(
        conn,
        f"""
        SELECT a.platform_game_id,
               CASE WHEN pg.platform = 'ubisoft' THEN COALESCE(ig.name, pg.name) ELSE pg.name END AS name,
               pg.platform,
               COUNT(*) AS unlocks,
               COALESCE(SUM(a.points), 0) AS points,
               COALESCE(pg.portrait_cover_url, pg.sgdb_cover_url, ig.cover_url,
                        pg.icon_url_override, pg.icon_url) AS cover_url
        {_UNLOCK_FROM}
        LEFT JOIN igdb_games ig ON ig.id = pg.igdb_id AND pg.igdb_id > 0
        {_UNLOCK_WHERE}
        GROUP BY a.platform_game_id, pg.id, ig.name, ig.cover_url
        ORDER BY unlocks DESC, points DESC, name ASC
        LIMIT 5
        """,
        *args,
    )

    rarest_row = await db._fetchrow(
        conn,
        f"""
        SELECT a.id AS achievement_id, a.name, a.icon_url, a.rarity_pct,
               pg.name AS game_name, pg.platform
        {base}
          AND a.rarity_pct IS NOT NULL
        ORDER BY a.rarity_pct ASC, a.id ASC
        LIMIT 1
        """,
        *args,
    )

    streak_row = await db._fetchrow(
        conn,
        f"""
        WITH daily AS (
            SELECT DISTINCT (ua.unlocked_at AT TIME ZONE 'UTC')::date AS day
            {base}
        ),
        grouped AS (
            SELECT day, day - (ROW_NUMBER() OVER (ORDER BY day))::int AS grp
            FROM daily
        ),
        streaks AS (
            SELECT MIN(day) AS start, MAX(day) AS finish, COUNT(*) AS days
            FROM grouped GROUP BY grp
        )
        SELECT start, finish, days FROM streaks ORDER BY days DESC, start DESC LIMIT 1
        """,
        *args,
    )

    hour_rows = await db._fetch(
        conn,
        f"""
        SELECT EXTRACT(HOUR FROM ua.unlocked_at AT TIME ZONE 'UTC')::int AS h,
               COUNT(*) AS cnt
        {base}
        GROUP BY 1
        """,
        *args,
    )

    monthly = [{"month": m, "unlocks": 0} for m in range(1, 13)]
    for r in monthly_rows:
        monthly[r["month"] - 1]["unlocks"] = int(r["cnt"])
    busiest = None
    if totals_row["unlocks"]:
        busiest = max(monthly, key=lambda m: (m["unlocks"], m["month"]))

    hours = [0] * 24
    for r in hour_rows:
        hours[r["h"]] = int(r["cnt"])

    top_games = [
        {
            "platform_game_id": int(r["platform_game_id"]),
            "name": r["name"],
            "platform": r["platform"],
            "unlocks": int(r["unlocks"]),
            "points": int(r["points"]),
            "cover_url": r["cover_url"],
        }
        for r in top_game_rows
    ]

    mastered_total = int(mastered_row["mastered"])
    tier = None
    reached_threshold = None
    next_threshold = None
    for threshold, t in milestones.MASTERED_MILESTONES:
        if threshold <= mastered_total:
            tier, reached_threshold = t, threshold
        elif next_threshold is None:
            next_threshold = threshold
    mastered_tier = None
    if tier is not None or next_threshold is not None:
        mastered_tier = {"tier": tier, "threshold": reached_threshold, "next_threshold": next_threshold}

    unlocked_total = int(coverage_row["total"])
    with_ts = int(coverage_row["with_ts"])

    return {
        "year": year,
        "coverage": {
            "unlocked_total": unlocked_total,
            "unlocked_with_timestamp": with_ts,
            "counted_in_year": int(totals_row["unlocks"]),
            "missing_timestamp": unlocked_total - with_ts,
        },
        "totals": {
            "unlocks": int(totals_row["unlocks"]),
            "points": int(totals_row["points"]),
            "games_played": int(totals_row["games_played"]),
            "mastered_total": mastered_total,
        },
        "platforms": [
            {"platform": r["platform"], "unlocks": int(r["unlocks"])} for r in platform_rows
        ],
        "monthly": monthly,
        "top_games": top_games,
        "game_of_the_year": top_games[0] if top_games else None,
        "rarest": (
            {
                "achievement_id": int(rarest_row["achievement_id"]),
                "name": rarest_row["name"],
                "game_name": rarest_row["game_name"],
                "platform": rarest_row["platform"],
                "icon_url": rarest_row["icon_url"],
                "rarity_pct": float(rarest_row["rarity_pct"]),
            }
            if rarest_row
            else None
        ),
        "streak": (
            {
                "days": int(streak_row["days"]),
                "start": streak_row["start"].isoformat(),
                "end": streak_row["finish"].isoformat(),
            }
            if streak_row
            else None
        ),
        "busiest_month": (
            {"month": busiest["month"], "unlocks": busiest["unlocks"]} if busiest else None
        ),
        "hours": hours,
        "mastered_tier": mastered_tier,
    }


async def get_or_compute(conn, user_id: int, year: int, refresh: bool) -> dict:
    """Serve the cached recap, or compute + store it. `cached`/`generated_at`
    are added on the way out and never stored in the payload itself."""
    if not refresh:
        cached = await db.get_cached_recap(conn, user_id, year)
        if cached:
            payload = dict(cached["payload"])
            payload["cached"] = True
            payload["generated_at"] = cached["computed_at"].isoformat()
            return payload
    payload = await compute_recap(conn, user_id, year)
    computed_at = await db.upsert_recap(conn, user_id, year, payload)
    payload["cached"] = False
    payload["generated_at"] = computed_at.isoformat()
    return payload


async def fetch_cover_bytes(url: str | None) -> bytes | None:
    """Download a cover image for the share card; any failure means no image,
    never an error — the card renders fine without it."""
    if not url or not url.startswith(("http://", "https://")):
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(url, follow_redirects=True)
            if resp.status_code == 200 and resp.content:
                return resp.content
    except Exception:
        return None
    return None


_FONT_REGULAR = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
_FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _font(size: int, bold: bool = False):
    from PIL import ImageFont

    path = _FONT_BOLD if bold else _FONT_REGULAR
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def render_share_card(recap: dict, user: dict, cover_bytes: bytes | None) -> bytes:
    """Render the closing summary as a 1080x1920 PNG (social-post sized)."""
    from PIL import Image, ImageDraw

    W, H = 1080, 1920
    BG, FG, MUTED, ACCENT = "#0a0d14", "#f1f5f9", "#7c8aa5", "#5b8cff"
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)

    margin = 80
    y = 110
    d.rectangle([margin, y, margin + 120, y + 12], fill=ACCENT)
    y += 40

    year = recap["year"]
    name = user.get("display_name") or user.get("username") or "You"
    d.text((margin, y), str(year), font=_font(150, bold=True), fill=FG)
    y += 190
    d.text((margin, y), f"{name}'s year in review", font=_font(56, bold=True), fill=ACCENT)
    y += 110

    totals = recap["totals"]
    d.text((margin, y), f"{totals['unlocks']:,} achievements unlocked",
           font=_font(48), fill=FG)
    y += 76
    d.text((margin, y), f"{totals['points']:,} points · {totals['games_played']} games played",
           font=_font(40), fill=MUTED)
    y += 90

    goty = recap.get("game_of_the_year")
    if goty:
        d.text((margin, y), "Game of the year", font=_font(36, bold=True), fill=MUTED)
        y += 56
        drew_cover = False
        if cover_bytes:
            try:
                cover = Image.open(io.BytesIO(cover_bytes)).convert("RGB")
                cover.thumbnail((W - 2 * margin, 460))
                img.paste(cover, (margin, y))
                y += cover.height + 28
                drew_cover = True
            except Exception:
                drew_cover = False
        if drew_cover:
            d.text((margin, y), f"{goty['name']} — {goty['unlocks']} unlocks",
                   font=_font(40), fill=FG)
            y += 80
        else:
            d.text((margin, y), goty["name"], font=_font(44, bold=True), fill=FG)
            y += 64

    platforms = recap.get("platforms") or []
    if platforms:
        d.text((margin, y), "By platform", font=_font(36, bold=True), fill=MUTED)
        y += 56
        for p in platforms[:6]:
            d.text((margin, y), f"{p['platform']} — {p['unlocks']} unlocks",
                   font=_font(38), fill=FG)
            y += 58
        y += 30

    rarest = recap.get("rarest")
    if rarest:
        d.text((margin, y), f"Rarest unlock: {rarest['name']} ({rarest['rarity_pct']:g}%)",
               font=_font(36), fill=MUTED)
        y += 70

    d.text((margin, H - 90), "Generated by Achievist", font=_font(32), fill=MUTED)

    out = io.BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()
