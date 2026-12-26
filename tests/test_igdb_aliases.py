"""
Tests for the IGDB alternative-names cache that feeds grouping suggestions:
app/igdb.fetch_aliases (HTTP, stubbed with httpx.MockTransport) and
app/set_igdb_aliases.
"""

import httpx
import pytest

from app import config, igdb
from app.db import fetch, fetchrow
from app.db.repositories.games import set_igdb_aliases, upsert_igdb_game
from tests.conftest import requires_db

_real_async_client = httpx.AsyncClient


def _install(monkeypatch, handler) -> list[tuple[str, str]]:
    """Route every httpx call (token + API) to `handler`; returns the request log."""
    seen: list[tuple[str, str]] = []

    def routed(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.content.decode()))
        return handler(request)

    monkeypatch.setattr(config, "IGDB_CLIENT_ID", "client-id")
    monkeypatch.setattr(config, "IGDB_CLIENT_SECRET", "client-secret")
    monkeypatch.setattr(igdb, "_token", None)
    monkeypatch.setattr(igdb, "_token_expires", 0.0)
    monkeypatch.setattr(
        httpx, "AsyncClient",
        lambda **kw: _real_async_client(transport=httpx.MockTransport(routed), **kw),
    )
    return seen


def _token_or_api(request: httpx.Request) -> httpx.Response:
    if "id.twitch.tv" in str(request.url):
        return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
    return httpx.Response(200, json=[{"name": "Hades II"}, {"game": 42}, {"name": "Hades 2"}])


async def test_fetch_aliases_asks_igdb_for_one_games_alternative_names(monkeypatch):
    seen = _install(monkeypatch, _token_or_api)

    assert await igdb.fetch_aliases(42) == ["Hades II", "Hades 2"]
    url, body = seen[-1]
    assert url == "https://api.igdb.com/v4/alternative_names"
    assert body == "fields name; where game = 42; limit 100;"


async def test_fetch_aliases_raises_on_an_igdb_error_so_it_is_retried(monkeypatch):
    def handler(request: httpx.Request) -> httpx.Response:
        if "id.twitch.tv" in str(request.url):
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        return httpx.Response(500, text="boom")

    _install(monkeypatch, handler)

    with pytest.raises(RuntimeError, match="500"):
        await igdb.fetch_aliases(42)



async def test_fetch_aliases_is_empty_without_credentials(monkeypatch):
    monkeypatch.setattr(config, "IGDB_CLIENT_ID", "")
    assert await igdb.fetch_aliases(42) == []


@requires_db
async def test_set_igdb_aliases_replaces_the_cached_names_and_stamps_the_game(db_conn):
    await upsert_igdb_game(db_conn, 42, "Hades", None)

    await set_igdb_aliases(db_conn, 42, ["Hades II", "B"])
    await set_igdb_aliases(db_conn, 42, ["B", "C"])
    await db_conn.commit()

    names = await fetch(db_conn, "SELECT name FROM igdb_game_aliases WHERE igdb_id = %s ORDER BY name", 42)
    assert [r["name"] for r in names] == ["B", "C"]
    row = await fetchrow(db_conn, "SELECT aliases_fetched_at AS f FROM igdb_games WHERE id = %s", 42)
    assert row["f"] is not None
