"""
Tests for the IGDB alternative-names cache that feeds grouping suggestions:
app/igdb.fetch_aliases (HTTP stubbed with a MockTransport-backed
HttpClientFactory passed as client_factory — the reference pattern from
issue #98, see tests/conftest.py mock_client_factory) and app/set_igdb_aliases.
"""

import httpx
import pytest

from app import config, igdb
from app.db import _fetch, _fetchrow
from app.db.games import set_igdb_aliases, upsert_igdb_game
from tests.conftest import requires_db


def _install(monkeypatch, mock_http, handler):
    """Build a MockTransport factory for `handler`; returns (factory, request log)."""
    factory, seen = mock_http(handler)
    monkeypatch.setattr(config, "IGDB_CLIENT_ID", "client-id")
    monkeypatch.setattr(config, "IGDB_CLIENT_SECRET", "client-secret")
    monkeypatch.setattr(igdb, "_token", None)
    monkeypatch.setattr(igdb, "_token_expires", 0.0)
    return factory, seen


def _token_or_api(request: httpx.Request) -> httpx.Response:
    if "id.twitch.tv" in str(request.url):
        return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
    return httpx.Response(200, json=[{"name": "Hades II"}, {"game": 42}, {"name": "Hades 2"}])


async def test_fetch_aliases_asks_igdb_for_one_games_alternative_names(monkeypatch, mock_http):
    factory, seen = _install(monkeypatch, mock_http, _token_or_api)

    assert await igdb.fetch_aliases(42, client_factory=factory) == ["Hades II", "Hades 2"]
    url, body = str(seen[-1].url), seen[-1].content.decode()
    assert url == "https://api.igdb.com/v4/alternative_names"
    assert body == "fields name; where game = 42; limit 100;"


async def test_fetch_aliases_raises_on_an_igdb_error_so_it_is_retried(monkeypatch, mock_http):
    def handler(request: httpx.Request) -> httpx.Response:
        if "id.twitch.tv" in str(request.url):
            return httpx.Response(200, json={"access_token": "tok", "expires_in": 3600})
        return httpx.Response(500, text="boom")

    factory, _ = _install(monkeypatch, mock_http, handler)

    with pytest.raises(RuntimeError, match="500"):
        await igdb.fetch_aliases(42, client_factory=factory)



async def test_fetch_aliases_is_empty_without_credentials(monkeypatch):
    monkeypatch.setattr(config, "IGDB_CLIENT_ID", "")
    assert await igdb.fetch_aliases(42) == []


@requires_db
async def test_set_igdb_aliases_replaces_the_cached_names_and_stamps_the_game(db_conn):
    await upsert_igdb_game(db_conn, 42, "Hades", None)

    await set_igdb_aliases(db_conn, 42, ["Hades II", "B"])
    await set_igdb_aliases(db_conn, 42, ["B", "C"])
    await db_conn.commit()

    names = await _fetch(db_conn, "SELECT name FROM igdb_game_aliases WHERE igdb_id = %s ORDER BY name", 42)
    assert [r["name"] for r in names] == ["B", "C"]
    row = await _fetchrow(db_conn, "SELECT aliases_fetched_at AS f FROM igdb_games WHERE id = %s", 42)
    assert row["f"] is not None
