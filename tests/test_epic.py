"""Tests for the Epic Games platform's fetch() contract (issue #102).

The platform module is DB-free since the #102 migration: fetch() takes the
account, the earned-count snapshot from last sync ("known") and a progress
reporter, and returns a SyncResult. HTTP is injected by replacing the module's
make_client with one built on httpx.MockTransport — recorded request/response
shapes only, no network and no database. The last test exercises
run_platform_sync against a real database.
"""

import json
from datetime import datetime, timezone

import httpx
import pytest

from app import config
from app.db import fetch, fetchrow
from app.db.repositories.users import create_user
from app.http import BROWSER_UA
from app.platforms import epic
from app.platforms.base import KnownSyncState, ProgressReporter
from app.platforms.epic import (
    _HASH_ACHIEVEMENT,
    _HASH_PLAYER_ACH,
    _HASH_PROFILE_PRIVATE,
    EpicPlatform,
)
from app.sync import run_platform_sync
from tests.conftest import requires_db

_ACCOUNT = {
    "user_id": 1,
    "external_id": "acct-123",
    "credentials": {},
}

_GAMES = [
    {
        "sandboxId": "sand-1",
        "product": {"name": "Alpha Quest", "slug": "alpha-quest"},
        "productAchievements": {"totalAchievements": 2},
        "totalUnlocked": 1,
        "baseOfferForSandbox": {"keyImages": [
            {"type": "Thumbnail", "url": "https://cdn/thumb.jpg"},
            {"type": "OfferImageWide", "url": "https://cdn/wide.jpg"},
        ]},
    },
    {
        "sandboxId": "sand-2",
        "product": {"name": "Beta Blast", "slug": "beta-blast"},
        "productAchievements": {"totalAchievements": 1},
        "totalUnlocked": 0,
        "baseOfferForSandbox": {"keyImages": [
            {"type": "Thumbnail", "url": "https://cdn/beta.jpg"},
        ]},
    },
    {
        "sandboxId": "sand-zero",
        "product": {"name": "No Achievements", "slug": "no-ach"},
        "productAchievements": {"totalAchievements": 0},
        "totalUnlocked": 0,
        "baseOfferForSandbox": {"keyImages": []},
    },
]

_DEFINITIONS = {
    "sand-1": {
        "productId": "prod-1",
        "achievements": [
            {"achievement": {
                "name": "ACH_1",
                "unlockedDisplayName": "First Steps",
                "unlockedDescription": "Take the first step",
                "lockedDescription": "Locked first",
                "unlockedIconLink": "http://cdn/ach1.png",
                "lockedIconLink": "http://cdn/ach1-locked.png",
                "XP": 100,
                "rarity": {"percent": 42.5},
            }},
            {"achievement": {
                "name": "ACH_2",
                "unlockedDisplayName": "Second Wind",
                "unlockedDescription": "Unlocked desc",
                "lockedDescription": "Locked second",
                "unlockedIconLink": "https://cdn/ach2-unlocked.png",
                "lockedIconLink": "http://cdn/ach2-locked.png",
                "XP": 50,
                "rarity": {"percent": 3.2},
            }},
            {"achievement": {"unlockedDisplayName": "Nameless"}},  # no name -> skipped
        ],
    },
    "sand-2": {
        "productId": "prod-2",
        "achievements": [
            {"achievement": {
                "name": "ACH_B1",
                "unlockedDisplayName": "Beta One",
                "lockedDescription": "Locked beta",
                "lockedIconLink": "http://cdn/beta-ach.png",
                "XP": 25,
                "rarity": {"percent": None},
            }},
        ],
    },
}

_PLAYER_ACH = {
    "prod-1": {"playerAchievements": [
        {"playerAchievement": {"achievementName": "ACH_1", "unlocked": True,
                               "unlockDate": "2026-01-02T03:04:05Z"}},
        {"playerAchievement": {"achievementName": "ACH_2", "unlocked": False,
                               "unlockDate": None}},
    ]},
    "prod-2": {"playerAchievements": []},
}


def _patch_http(monkeypatch, handler):
    """Route the platform's outbound HTTP through a MockTransport, zero delay."""
    monkeypatch.setattr(
        epic, "make_client",
        lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(config, "REQUEST_DELAY_SECONDS", 0)


def _routes(calls=None, pages=None, definitions=_DEFINITIONS, player_ach=_PLAYER_ACH,
            fail_op=None, fail_status=500):
    """A handler serving the Epic GraphQL operations, recording every call."""
    if calls is None:
        calls = []
    if pages is None:
        pages = {1: _GAMES}

    async def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        op = body["operationName"]
        calls.append({
            "url": str(request.url),
            "headers": request.headers,
            "op": op,
            "body": body,
        })
        if op == fail_op:
            return httpx.Response(fail_status, json={})
        if op == "playerProfilePrivate":
            items = pages.get(body["variables"].get("page"), [])
            return httpx.Response(200, json={"data": {"PlayerProfile": {
                "playerProfile": {"achievementsSummaries": {"data": items}},
            }}})
        if op == "Achievement":
            record = definitions.get(body["variables"]["sandboxId"]) or {}
            return httpx.Response(200, json={
                "data": {"Achievement": {"productAchievementsRecordBySandbox": record}},
            })
        if op == "playerProfileAchievementsByProductId":
            data = player_ach.get(body["variables"]["productId"]) or {}
            return httpx.Response(200, json={"data": {"PlayerProfile": {
                "playerProfile": {"productAchievements": {"data": data}},
            }}})
        return httpx.Response(400, json={})

    return handler, calls


async def test_fetch_maps_games_achievements_and_store_id(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await EpicPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    # the zero-achievement sandbox is skipped entirely
    assert [g.platform_app_id for g in result.games] == ["sand-1", "sand-2"]

    alpha = result.games[0]
    assert alpha.name == "Alpha Quest"
    assert alpha.icon_url == "https://cdn/wide.jpg"  # OfferImageWide preferred
    assert alpha.total_achievements == 2
    assert alpha.earned == 1
    assert alpha.store_id == "alpha-quest"

    assert len(alpha.achievements) == 2  # the unnamed achievement is skipped
    by_id = {a.platform_ach_id: a for a in alpha.achievements}
    unlocked = by_id["ACH_1"]
    assert unlocked.name == "First Steps"
    assert unlocked.description == "Take the first step"
    assert unlocked.icon_url == "https://cdn/ach1.png"  # http upgraded to https
    assert unlocked.points == 100
    assert unlocked.rarity_pct == 42.5
    assert unlocked.unlocked is True
    assert unlocked.unlocked_at == datetime(2026, 1, 2, 3, 4, 5, tzinfo=timezone.utc)

    locked = by_id["ACH_2"]
    assert locked.name == "Second Wind"
    assert locked.description == "Unlocked desc"
    assert locked.icon_url == "https://cdn/ach2-locked.png"
    assert locked.points == 50
    assert locked.rarity_pct == 3.2
    assert locked.unlocked is False
    assert locked.unlocked_at is None

    beta = result.games[1]
    assert beta.name == "Beta Blast"
    assert beta.icon_url == "https://cdn/beta.jpg"  # Thumbnail fallback
    assert beta.total_achievements == 1
    assert beta.earned == 0
    assert beta.store_id == "beta-blast"
    assert len(beta.achievements) == 1
    beta_ach = beta.achievements[0]
    assert beta_ach.platform_ach_id == "ACH_B1"
    assert beta_ach.name == "Beta One"
    assert beta_ach.description == "Locked beta"
    assert beta_ach.icon_url == "https://cdn/beta-ach.png"
    assert beta_ach.points == 25
    assert beta_ach.rarity_pct is None
    assert beta_ach.unlocked is False
    assert beta_ach.unlocked_at is None

    assert sink == {"games_seen": 2, "achievements_synced": 3}
    assert [c["op"] for c in calls] == [
        "playerProfilePrivate",
        "Achievement", "playerProfileAchievementsByProductId",
        "Achievement", "playerProfileAchievementsByProductId",
    ]


async def test_fetch_sends_referer_auth_and_persisted_query_bodies(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)

    await EpicPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter({}))

    assert calls
    for call in calls:
        assert call["url"] == "https://store.epicgames.com/graphql"
        headers = call["headers"]
        assert headers["Referer"] == "https://store.epicgames.com/u/acct-123"
        assert headers["Origin"] == "https://store.epicgames.com"
        assert headers["X-Requested-With"] == "XMLHttpRequest"
        assert headers["Content-Type"] == "application/json"
        assert headers["User-Agent"] == BROWSER_UA
        assert call["body"]["extensions"]["persistedQuery"]["version"] == 1

    profile = next(c["body"] for c in calls if c["op"] == "playerProfilePrivate")
    assert profile["extensions"]["persistedQuery"]["sha256Hash"] == _HASH_PROFILE_PRIVATE
    assert profile["variables"] == {
        "epicAccountId": "acct-123", "locale": "en-US", "page": 1, "accountId": "acct-123",
    }

    definition = next(
        c["body"] for c in calls
        if c["op"] == "Achievement" and c["body"]["variables"]["sandboxId"] == "sand-1"
    )
    assert definition["extensions"]["persistedQuery"]["sha256Hash"] == _HASH_ACHIEVEMENT
    assert definition["variables"] == {"sandboxId": "sand-1", "locale": "en-US"}

    player = next(
        c["body"] for c in calls
        if c["op"] == "playerProfileAchievementsByProductId"
        and c["body"]["variables"]["productId"] == "prod-1"
    )
    assert player["extensions"]["persistedQuery"]["sha256Hash"] == _HASH_PLAYER_ACH
    assert player["variables"] == {"epicAccountId": "acct-123", "productId": "prod-1"}


async def test_fetch_paginates_until_short_page(monkeypatch):
    full_page = [
        {"sandboxId": f"fill-{i}", "productAchievements": {"totalAchievements": 0}}
        for i in range(10)
    ]
    last_game = [{
        "sandboxId": "sand-last",
        "product": {"name": "Last Game", "slug": "last-game"},
        "productAchievements": {"totalAchievements": 1},
        "totalUnlocked": 1,
        "baseOfferForSandbox": {"keyImages": []},
    }]
    definitions = {
        "sand-last": {
            "productId": "prod-last",
            "achievements": [{"achievement": {
                "name": "ACH_L", "unlockedDisplayName": "Last One",
                "XP": 5, "rarity": {"percent": 50.0},
            }}],
        },
    }
    player_ach = {"prod-last": {"playerAchievements": [
        {"playerAchievement": {"achievementName": "ACH_L", "unlocked": True,
                               "unlockDate": "2026-02-03T04:05:06Z"}},
    ]}}
    handler, calls = _routes(pages={1: full_page, 2: last_game},
                             definitions=definitions, player_ach=player_ach)
    _patch_http(monkeypatch, handler)
    sink = {}

    result = await EpicPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter(sink))

    assert [g.platform_app_id for g in result.games] == ["sand-last"]
    assert result.games[0].achievements[0].unlocked is True
    profile_pages = [
        c["body"]["variables"]["page"] for c in calls
        if c["op"] == "playerProfilePrivate"
    ]
    assert profile_pages == [1, 2]  # stopped on the short page, never requested page 3
    assert sink == {"games_seen": 1, "achievements_synced": 1}


async def test_fetch_skips_details_for_unchanged_game(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"sand-1": {"earned": 1, "stored": 2}})
    sink = {}

    result = await EpicPlatform().fetch(_ACCOUNT, known, ProgressReporter(sink))

    # sand-1 unchanged: no definition/unlock round-trips for it
    definition_sandboxes = [
        c["body"]["variables"]["sandboxId"]
        for c in calls if c["op"] == "Achievement"
    ]
    assert definition_sandboxes == ["sand-2"]
    by_id = {g.platform_app_id: g for g in result.games}
    assert by_id["sand-1"].achievements == []  # empty = leave stored rows alone
    assert len(by_id["sand-2"].achievements) == 1
    assert sink == {"games_seen": 2, "achievements_synced": 1}


async def test_fetch_resyncs_when_earned_changed(monkeypatch):
    handler, calls = _routes()
    _patch_http(monkeypatch, handler)
    known = KnownSyncState(earned_counts={"sand-1": {"earned": 0, "stored": 2}})  # stored >= total, but earned moved

    result = await EpicPlatform().fetch(_ACCOUNT, known, ProgressReporter({}))

    definition_sandboxes = [
        c["body"]["variables"]["sandboxId"]
        for c in calls if c["op"] == "Achievement"
    ]
    assert definition_sandboxes == ["sand-1", "sand-2"]
    assert len(result.games[0].achievements) == 2


@pytest.mark.parametrize(
    ("fail_op", "status"),
    [
        ("playerProfilePrivate", 500),
        ("Achievement", 404),
        ("playerProfileAchievementsByProductId", 503),
    ],
)
async def test_fetch_raises_on_graphql_http_error(monkeypatch, fail_op, status):
    handler, calls = _routes(fail_op=fail_op, fail_status=status)
    _patch_http(monkeypatch, handler)

    with pytest.raises(httpx.HTTPStatusError) as excinfo:
        await EpicPlatform().fetch(_ACCOUNT, KnownSyncState(), ProgressReporter({}))

    assert excinfo.value.response.status_code == status
    assert calls[-1]["op"] == fail_op


@requires_db
async def test_run_platform_sync_persists_sync_result(monkeypatch, db_conn):
    handler, _ = _routes()
    _patch_http(monkeypatch, handler)
    user = await create_user(db_conn, "epictester", "x")
    account = {**_ACCOUNT, "user_id": user["id"]}

    platform = EpicPlatform()
    progress = {}
    await run_platform_sync(platform, account, db_conn, progress)

    linked = await fetchrow(
        db_conn,
        "SELECT la.id FROM linked_accounts la WHERE la.platform = 'epic' "
        "AND la.external_id = 'acct-123'",
    )
    assert linked, "linked account row missing"

    pg = await fetchrow(
        db_conn,
        "SELECT * FROM platform_games WHERE platform = 'epic' AND platform_app_id = 'sand-1'",
    )
    assert pg["name"] == "Alpha Quest"
    assert pg["icon_url"] == "https://cdn/wide.jpg"
    assert pg["total_achievements"] == 2
    assert pg["store_id"] == "alpha-quest"  # slug persisted as store_id

    # the zero-achievement sandbox was skipped, never persisted
    skipped = await fetchrow(
        db_conn,
        "SELECT id FROM platform_games WHERE platform = 'epic' AND platform_app_id = 'sand-zero'",
    )
    assert skipped is None

    ug = await fetchrow(db_conn, "SELECT * FROM user_games WHERE platform_game_id = %s", pg["id"])
    assert ug["linked_account_id"] == linked["id"]
    assert ug["earned_achievements"] == 1
    assert ug["total_achievements"] == 2

    achievements = await fetch(
        db_conn,
        "SELECT * FROM achievements WHERE platform_game_id = %s ORDER BY platform_ach_id",
        pg["id"],
    )
    assert [a["platform_ach_id"] for a in achievements] == ["ACH_1", "ACH_2"]
    first = achievements[0]
    assert first["name"] == "First Steps"
    assert first["description"] == "Take the first step"
    assert first["icon_url"] == "https://cdn/ach1.png"
    assert first["points"] == 100
    assert first["rarity_pct"] == 42.5

    unlocks = await fetch(
        db_conn,
        "SELECT ua.*, a.platform_ach_id FROM user_achievements ua "
        "JOIN achievements a ON a.id = ua.achievement_id "
        "WHERE a.platform_game_id = %s ORDER BY a.platform_ach_id",
        pg["id"],
    )
    assert [(u["platform_ach_id"], u["unlocked"]) for u in unlocks] == [
        ("ACH_1", True), ("ACH_2", False),
    ]
    assert unlocks[0]["unlocked_at"] is not None
    assert unlocks[1]["unlocked_at"] is None

    assert progress == {"games_seen": 2, "achievements_synced": 3}
