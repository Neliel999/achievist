"""Transport-level tests for ExophaseService's HTTP fetchers (#102 stack).

These patch nothing above the request build: the games-list fetchers receive
a real httpx client over a MockTransport, and fetch_earned gets one via the
module's make_client — so the real header building, the ACCESS_TOKEN cookie,
URLs and query params are exercised on every request. That is the level where
the headers-function bug (issue #224, fixed by #218's req_headers + cookie)
lived invisible to every monkeypatched test — these tests pin the request
contract so it cannot regress silently.
"""

import asyncio

import httpx
import pytest

from app.platforms import exophase as exophase_module
from app.platforms.exophase import ExophaseService


def _pages_transport(pages: list[list[dict]], seen: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        page = int(request.url.params.get("page", "1"))
        batch = pages[page - 1] if page <= len(pages) else []
        return httpx.Response(200, json={"games": batch})

    return httpx.MockTransport(handler)


async def test_environment_games_requests_carry_access_token_cookie():
    """The games-list endpoint is the one call Exophase auth exists for: every
    page request must carry the ACCESS_TOKEN cookie (issue #224) plus the base
    headers — and pagination must stop after a short batch."""
    seen: list[httpx.Request] = []
    pages = [
        # 25 games on page 1 -> a second page is requested; short page 2 -> stop
        [{"master_id": i, "master_playerid": 9, "meta": {"title": f"G{i}", "platforms": []}} for i in range(25)],
        [{"master_id": 99, "master_playerid": 9,
          "meta": {"title": "Last", "endpoint_awards": "/game/last-origin/achievements/#99"}}],
    ]
    service = ExophaseService("player-1", "sekrit-token", "origin")

    async with httpx.AsyncClient(transport=_pages_transport(pages, seen)) as client:
        games = await service.fetch_environment_games(client)

    assert [g["title"] for g in games] == ["Last"]  # only the awards-endpoint game survives
    assert len(seen) == 2                           # page 2 requested because page 1 was full (25)
    for req in seen:
        assert req.headers.get("Cookie") == "ACCESS_TOKEN=sekrit-token"
        assert req.url.host == "api.exophase.com"
        assert req.url.path == "/public/player/player-1/games"
        assert req.url.params["environment"] == "origin"
        assert req.headers.get("Origin") == "https://www.exophase.com"
        assert "exophase.com" in req.headers.get("Referer", "")


async def test_environment_games_maps_awards_endpoint_fields():
    seen: list[httpx.Request] = []
    pages = [[{
        "master_id": 7, "master_playerid": 42,
        "total_awards": 12, "earned_awards": 3, "resource_standard": "https://cdn/c.png",
        "meta": {"title": "Battlefield X", "endpoint_awards": "/game/battlefield-x-origin/achievements/#7"},
    }]]
    service = ExophaseService("player-1", "tok", "origin")

    async with httpx.AsyncClient(transport=_pages_transport(pages, seen)) as client:
        games = await service.fetch_environment_games(client)

    assert games == [{
        "master_id": 7, "master_playerid": 42, "title": "Battlefield X",
        "total_awards": 12, "earned_awards": 3, "cover": "https://cdn/c.png",
        "exo_slug": "battlefield-x-origin", "page_type": "achievements",
    }]


async def test_games_list_derives_xbox_slugs_and_sends_cookie():
    seen: list[httpx.Request] = []
    pages = [[
        {"master_id": 1, "master_playerid": 9,
         "meta": {"title": "Halo Reach", "platforms": [{"slug": "xbox-360"}]}},
        {"master_id": 2, "master_playerid": 9,
         "meta": {"title": "Halo 5", "platforms": [{"slug": "xbox-one"}]}},
    ]]
    service = ExophaseService("player-1", "tok", "xbox")

    async with httpx.AsyncClient(transport=_pages_transport(pages, seen)) as client:
        games = await service.fetch_games_list(client)

    assert [g["exo_slug"] for g in games] == ["halo-reach-xbox-360", "halo-5-xbox-one"]
    assert [g["is_360"] for g in games] == [True, False]
    assert seen[0].headers.get("Cookie") == "ACCESS_TOKEN=tok"
    assert seen[0].url.params["environment"] == "xbox"


async def test_earned_feed_paginates_by_oldest_timestamp(monkeypatch):
    """fetch_earned builds its own client (make_client) and pages through the
    earned feed by the oldest timestamp, sending the base headers on every
    request (no cookie needed on this endpoint)."""
    seen: list[httpx.Request] = []
    def batch(start, ts):
        # 12 items per page: _iter_earned stops paging on batches shorter
        # than 12, so every continuing page must be full size
        return [{"endpoint": f"{i}-a", "slug": f"slug-{i}", "timestamp": ts, "icons": {}} for i in range(start, start + 12)]

    feed = {
        9999999999999: batch(10, 500),
        500: batch(30, 100),
        100: [],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        last = int(request.url.params["last"])
        return httpx.Response(200, json={"list": feed.get(last, [])})

    def fake_make_client(*args, **kwargs):
        headers = kwargs.pop("headers", None)
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), headers=headers)

    monkeypatch.setattr(exophase_module, "make_client", fake_make_client)
    service = ExophaseService("player-1", "tok", "origin")

    earned = await service.fetch_earned(42, 7)

    # both pages of 12, keyed by the id-segment of each endpoint
    assert len(earned) == 24
    assert "10-a" in earned and "30-a" in earned
    assert [r.url.path for r in seen] == ["/public/player/42/game/7/earned"] * 3
    for req in seen:
        assert req.headers.get("x-requested-with") == "XMLHttpRequest"


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    async def _zero(_):
        return None

    monkeypatch.setattr(asyncio, "sleep", _zero)
