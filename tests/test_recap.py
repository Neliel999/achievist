"""
Tests for the year recap endpoints:
GET /api/recap/{year}, POST /api/recap/{year}/refresh, GET /api/recap/{year}/share.png.

Seeding mirrors test_statistics.py: a user + linked account + platform games
with achievements unlocked at explicit UTC timestamps. All timestamps use the
current UTC year (YEAR) so the tests stay valid as time passes; the endpoint
rejects years outside [2023, current_year].
"""

from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app import auth, db
from app.main import app
from tests.conftest import requires_db

pytestmark = requires_db

YEAR = datetime.now(timezone.utc).year


def _ts(month: int, day: int, hour: int = 12) -> datetime:
    return datetime(YEAR, month, day, hour, 30, tzinfo=timezone.utc)


@pytest.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


async def _login(db_conn, client, username="recapper") -> int:
    user = await db.create_user(db_conn, username, auth.hash_password("recapperpassword1"), is_admin=True)
    await db_conn.commit()
    await client.post("/api/auth/login", json={"username": username, "password": "recapperpassword1"})
    return user["id"]




async def _account(db_conn, user_id: int, platform: str, external_id: str) -> int:
    acc = await db.upsert_account(db_conn, user_id, platform, external_id, {})
    await db_conn.commit()
    return acc


async def _unlock(db_conn, account_id: int, game_id: int, ach_key: str, name: str,
                  points: int, rarity, unlocked: bool, unlocked_at) -> int:
    a = await db.upsert_achievement(db_conn, game_id, ach_key, name, "", None, points, rarity)
    await db.upsert_user_achievement(db_conn, account_id, a, unlocked, unlocked_at)
    return a


@pytest.fixture
async def seeded(db_conn, client):
    """A logged-in user with a known unlock history in YEAR."""
    user_id = await _login(db_conn, client)
    steam_acc = await _account(db_conn, user_id, "steam", "s1")
    xbox_acc = await _account(db_conn, user_id, "xbox", "x1")

    alpha = await db.upsert_platform_game(db_conn, "steam", "alpha", "Alpha", None, 4)
    await db.upsert_user_game(db_conn, steam_acc, alpha, 600, 3, 4)
    # 3 consecutive days in March 2026, night hours (UTC)
    await _unlock(db_conn, steam_acc, alpha, "a1", "Alpha One", 10, 0.5, True, _ts(3, 5, 22))
    await _unlock(db_conn, steam_acc, alpha, "a2", "Alpha Two", 20, 5.0, True, _ts(3, 6, 23))
    await _unlock(db_conn, steam_acc, alpha, "a3", "Alpha Three", 30, 40.0, True, _ts(3, 7, 1))
    # locked, with a timestamp — must not count anywhere
    await _unlock(db_conn, steam_acc, alpha, "a4", "Alpha Four", 50, 90.0, False, _ts(3, 8, 12))
    # unlocked but no timestamp (legacy/backfill) — excluded, reported in coverage
    await _unlock(db_conn, steam_acc, alpha, "a5", "Alpha Five", 15, 60.0, True, None)

    beta = await db.upsert_platform_game(db_conn, "xbox", "beta", "Beta", None, 2)
    await db.upsert_user_game(db_conn, xbox_acc, beta, 100, 2, 2)
    await _unlock(db_conn, xbox_acc, beta, "b1", "Beta One", 10, 2.5, True, _ts(6, 10, 9))
    await _unlock(db_conn, xbox_acc, beta, "b2", "Beta Two", 5, 70.0, True, _ts(6, 10, 15))

    # a mastered game (all-time, like /api/statistics counts it)
    gamma = await db.upsert_platform_game(db_conn, "steam", "gamma", "Gamma", None, 1)
    await db.upsert_user_game(db_conn, steam_acc, gamma, 50, 1, 1)
    await _unlock(db_conn, steam_acc, gamma, "g1", "Gamma One", 10, 99.0, True,
                  datetime(YEAR - 1, 12, 31, 23, 0, tzinfo=timezone.utc))

    await db_conn.commit()
    return {"user_id": user_id, "steam_acc": steam_acc, "xbox_acc": xbox_acc,
            "alpha": alpha, "beta": beta, "gamma": gamma}


class TestScopingToYear:
    async def test_only_genuine_timestamps_in_year_are_counted(self, db_conn, client, seeded):
        r = await client.get(f"/api/recap/{YEAR}")
        assert r.status_code == 200
        body = r.json()
        assert body["year"] == YEAR
        assert body["cached"] is False
        # 3 (alpha) + 2 (beta); the YEAR-1 gamma unlock and the NULL-timestamp
        # alpha Five unlock are excluded
        assert body["totals"]["unlocks"] == 5
        assert body["totals"]["points"] == 10 + 20 + 30 + 10 + 5
        assert body["totals"]["games_played"] == 2
        assert body["coverage"] == {
            "unlocked_total": 7,          # a1-a3, a5 (NULL ts), b1, b2, g1 (YEAR-1)
            "unlocked_with_timestamp": 6,
            "counted_in_year": 5,
            "missing_timestamp": 1,
        }

    async def test_platform_breakdown_and_monthly_histogram(self, db_conn, client, seeded):
        body = (await client.get(f"/api/recap/{YEAR}")).json()
        assert body["platforms"] == [
            {"platform": "steam", "unlocks": 3},
            {"platform": "xbox", "unlocks": 2},
        ]
        assert len(body["monthly"]) == 12
        assert body["monthly"][2] == {"month": 3, "unlocks": 3}   # March
        assert body["monthly"][5] == {"month": 6, "unlocks": 2}   # June
        assert sum(m["unlocks"] for m in body["monthly"]) == 5
        assert len(body["hours"]) == 24
        assert body["hours"][22] == 1 and body["hours"][23] == 1 and body["hours"][1] == 1
        assert body["hours"][9] == 1 and body["hours"][15] == 1
        assert body["busiest_month"] == {"month": 3, "unlocks": 3}


class TestCards:
    async def test_game_of_the_year_top_games_and_cover(self, db_conn, client, seeded):
        body = (await client.get(f"/api/recap/{YEAR}")).json()
        goty = body["game_of_the_year"]
        assert goty["name"] == "Alpha" and goty["unlocks"] == 3 and goty["points"] == 60
        assert [g["name"] for g in body["top_games"]] == ["Alpha", "Beta"]
        # cover precedence: portrait override > sgdb > igdb > icon override > icon
        await db_conn.execute(
            "UPDATE platform_games SET portrait_cover_url = 'https://img/portrait.png' WHERE id = %s",
            (seeded["alpha"],),
        )
        await db_conn.commit()
        await client.post(f"/api/recap/{YEAR}/refresh")
        body = (await client.get(f"/api/recap/{YEAR}")).json()
        assert body["game_of_the_year"]["cover_url"] == "https://img/portrait.png"

    async def test_rarest_achievement(self, db_conn, client, seeded):
        body = (await client.get(f"/api/recap/{YEAR}")).json()
        r = body["rarest"]
        assert r["name"] == "Alpha One" and r["rarity_pct"] == 0.5
        assert r["game_name"] == "Alpha" and r["platform"] == "steam"

    async def test_streak_mastered_and_tier(self, db_conn, client, seeded):
        body = (await client.get(f"/api/recap/{YEAR}")).json()
        assert body["streak"] == {
            "days": 3,
            "start": f"{YEAR}-03-05",
            "end": f"{YEAR}-03-07",
        }
        assert body["totals"]["mastered_total"] == 2  # beta (2/2) and gamma (1/1)
        # MASTERED_MILESTONES: (1, bronze) is the first — 1 mastered game = bronze
        assert body["mastered_tier"]["tier"] == "bronze"
        assert body["mastered_tier"]["threshold"] == 1
        assert body["mastered_tier"]["next_threshold"] == 5


class TestAuthScopingValidation:
    async def test_requires_login(self, client):
        for url in (f"/api/recap/{YEAR}", f"/api/recap/{YEAR}/share.png"):
            assert (await client.get(url)).status_code == 401
        assert (await client.post(f"/api/recap/{YEAR}/refresh")).status_code == 401

    async def test_other_users_data_never_leaks(self, db_conn, client, seeded):
        other = await db.create_user(db_conn, "other", auth.hash_password("otherpassword1"))
        other_acc = await _account(db_conn, other["id"], "steam", "other-steam")
        g = await db.upsert_platform_game(db_conn, "steam", "othergame", "Other Game", None, 5)
        await db.upsert_user_game(db_conn, other_acc, g, 10, 5, 5)
        for i in range(5):
            await _unlock(db_conn, other_acc, g, f"o{i}", f"Other {i}", 100, 1.0, True, _ts(8, i + 1, 10))
        await db_conn.commit()
        body = (await client.get(f"/api/recap/{YEAR}")).json()
        assert body["totals"]["unlocks"] == 5  # unchanged: only the logged-in user's rows

    async def test_year_validation(self, db_conn, client, seeded):
        assert (await client.get("/api/recap/2022")).status_code == 422
        assert (await client.get(f"/api/recap/{YEAR + 1}")).status_code == 422
        assert (await client.get(f"/api/recap/{YEAR}")).status_code == 200


class TestCache:
    async def test_get_caches_and_refresh_recomputes(self, db_conn, client, seeded):
        first = (await client.get(f"/api/recap/{YEAR}")).json()
        assert first["cached"] is False
        assert first["totals"]["unlocks"] == 5

        # a new unlock after the first GET must not show up until refresh
        await _unlock(db_conn, seeded["steam_acc"], seeded["alpha"], "a6", "Alpha Six",
                      5, 80.0, True, _ts(9, 1, 12))
        await db_conn.commit()

        cached = (await client.get(f"/api/recap/{YEAR}")).json()
        assert cached["cached"] is True
        assert cached["totals"]["unlocks"] == 5
        assert cached["generated_at"] == first["generated_at"]

        refreshed = (await client.post(f"/api/recap/{YEAR}/refresh")).json()
        assert refreshed["cached"] is False
        assert refreshed["totals"]["unlocks"] == 6

        again = (await client.get(f"/api/recap/{YEAR}")).json()
        assert again["cached"] is True and again["totals"]["unlocks"] == 6


class TestSharePng:
    async def test_share_card_is_a_png(self, db_conn, client, seeded):
        r = await client.get(f"/api/recap/{YEAR}/share.png")
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/png"
        assert r.content[:8] == b"\x89PNG\r\n\x1a\n"
        assert len(r.content) > 1000
