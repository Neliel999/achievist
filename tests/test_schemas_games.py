"""
Contract tests for the library response models (app/schemas/games.py).
DB-free, like the users/admin model tests: they pin the wire contract
directly (#96).
"""

from datetime import datetime, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.games import (
    AchievementSearchResponse,
    AchievementSearchResult,
    DismissGroupingResponse,
    Game,
    GameAchievement,
    GameDeck,
    GameDetail,
    GamesResponse,
    GroupingSuggestionGame,
    GroupingSuggestionsResponse,
    GroupResponse,
    ImportExophaseCatalogResponse,
    LibraryItem,
    PsnConsolesResponse,
    RefreshGuideLinksResponse,
    UngroupResponse,
)


def _game_row(**overrides) -> dict:
    row = {
        "type": "game",
        "platform_game_id": 1,
        "platform": "steam",
        "platform_app_id": "100",
        "name": "Hades",
        "icon_url": None,
        "store_id": None,
        "psn_console": None,
        "sgdb_cover_url": "https://cdn/cover.png",
        "igdb_cover_url": None,
        "playtime_minutes": 600,
        "earned_achievements": 5,
        "total_achievements": 10,
        "completion_pct": Decimal("50.0"),  # NUMERIC comes back as Decimal
        "last_played_at": datetime(2026, 12, 18, 10, 0, 0, tzinfo=timezone.utc),
        "hltb_remaining": Decimal("12.5"),
        "canonical_game_id": None,
        "canonical_name": None,
    }
    row.update(overrides)
    return row


def _deck_row(**overrides) -> dict:
    row = {
        "type": "deck",
        "canonical_game_id": 9,
        "name": "Hades Deluxe Edition",
        "icon_url": None,
        "sgdb_cover_url": None,
        "cover_url": "https://cdn/steam.png",
        "playtime_minutes": 15,
        "completion_pct": Decimal("80.0"),
        "progress": {"earned": 3, "total": 4, "pct": 75.0},
        "members": [_game_row(platform_game_id=2), _game_row(platform_game_id=3)],
    }
    row.update(overrides)
    return row


def test_game_row_shape_and_coercions():
    g = Game.model_validate(_game_row())
    dumped = g.model_dump(mode="json")
    assert set(dumped) == set(Game.model_fields)
    # NUMERIC -> float, timestamptz -> Z-suffixed ISO string
    assert dumped["completion_pct"] == 50.0
    assert dumped["hltb_remaining"] == 12.5
    assert dumped["last_played_at"] == "2026-12-18T10:00:00Z"
    assert dumped["type"] == "game"
    # a Game never references its deck (issue #176)
    assert "deck" not in Game.model_fields


def test_game_row_drops_unknown_keys():
    # the deck-helper columns (gkey/g_pct/rn/...) and any deck key must not survive
    g = Game.model_validate({**_game_row(), "gkey": 7, "g_pct": 50, "rn": 1, "raw_name": "Hades", "deck": {"members": []}})
    assert set(g.model_dump()) == set(Game.model_fields)


def test_game_deck_holds_member_games_without_recursion():
    deck = GameDeck.model_validate(_deck_row())
    assert deck.type == "deck"
    assert deck.progress.model_dump() == {"earned": 3, "total": 4, "pct": 75.0}
    assert [m.platform_game_id for m in deck.members] == [2, 3]
    assert all(m.type == "game" for m in deck.members)
    # non-recursive: no forward refs left to rebuild
    assert "deck" not in Game.model_fields and "members" not in Game.model_fields


def test_library_item_discriminated_union():
    # the union narrows on `type`: game rows and deck items in one list
    resp = GamesResponse.model_validate({
        "total": 2, "page": 1, "page_size": 20,
        "games": [_game_row(), _deck_row()],
    })
    assert isinstance(resp.games[0], Game)
    assert isinstance(resp.games[1], GameDeck)
    # a row without a valid discriminator fails instead of guessing
    with pytest.raises(ValidationError):
        GamesResponse.model_validate({"total": 1, "page": 1, "page_size": 20, "games": [{**_game_row(), "type": "other"}]})
    # the annotation is usable as a response_model union
    assert LibraryItem is not None


def test_games_response_requires_all_keys():
    resp = GamesResponse.model_validate({"total": 1, "page": 1, "page_size": 20, "games": [_game_row()]})
    assert resp.games[0].name == "Hades"
    with pytest.raises(ValidationError):
        GamesResponse.model_validate({"total": 1, "games": []})


def test_game_detail_is_not_a_game_subset():
    # the detail SELECT has no hltb_remaining/canonical_*/deck but adds
    # guide_url/hltb_*/portrait_cover_url/linked_account_id/rarity_summary/total_points
    detail = GameDetail.model_validate({
        "platform_game_id": 1,
        "platform": "steam",
        "platform_app_id": "100",
        "name": "Hades",
        "icon_url": None,
        "store_id": None,
        "psn_console": None,
        "sgdb_cover_url": None,
        "guide_url": "https://www.trueachievements.com/game/hades",
        "hltb_main": Decimal("8.5"),
        "hltb_extra": None,
        "hltb_complete": None,
        "portrait_cover_url": None,
        "igdb_cover_url": None,
        "linked_account_id": 7,
        "playtime_minutes": 600,
        "earned_achievements": 5,
        "total_achievements": 10,
        "completion_pct": Decimal("50.0"),
        "last_played_at": None,
        "rarity_summary": [{"tier": "Uncommon", "cnt": 2}],
        "total_points": 30,
    })
    assert set(detail.model_dump()) == set(GameDetail.model_fields)
    assert detail.hltb_main == 8.5
    assert "deck" not in GameDetail.model_fields
    assert "guide_url" not in Game.model_fields


def test_game_achievement_and_search_result():
    ach = GameAchievement.model_validate({
        "platform_ach_id": "ACH_1",
        "name": "First Steps",
        "description": None,
        "icon_url": "https://cdn/a.png",
        "points": 10,
        "rarity_pct": Decimal("42.5"),
        "guide_url": None,
        "unlocked": True,
        "unlocked_at": datetime(2026, 12, 18, 9, 30, 0, tzinfo=timezone.utc),
    })
    assert ach.model_dump(mode="json")["unlocked_at"] == "2026-12-18T09:30:00Z"
    assert ach.rarity_pct == 42.5
    # locked rows come from the LEFT JOIN: unlocked/unlocked_at can be null
    locked = GameAchievement.model_validate({**ach.model_dump(), "unlocked": None, "unlocked_at": None})
    assert locked.unlocked is None

    result = AchievementSearchResult.model_validate({
        **ach.model_dump(),
        "platform_game_id": 1,
        "game_name": "Hades",
        "platform": "steam",
        "sgdb_cover_url": None,
        "game_icon_url": None,
    })
    assert set(result.model_dump()) == set(AchievementSearchResult.model_fields)
    # the search SELECT has no guide_url column, unlike the per-game one
    assert set(AchievementSearchResult.model_fields) == (
        set(GameAchievement.model_fields) - {"guide_url"}
        | {"platform_game_id", "game_name", "platform", "sgdb_cover_url", "game_icon_url"}
    )

    resp = AchievementSearchResponse.model_validate({
        "total": 1, "page": 1, "page_size": 24, "achievements": [result.model_dump()],
    })
    assert resp.achievements[0].game_name == "Hades"


def test_grouping_suggestion_game_carries_full_row():
    g = GroupingSuggestionGame.model_validate({
        "platform_game_id": 1,
        "platform": "steam",
        "psn_console": None,
        "name": "Halo 3",
        "completion_pct": Decimal("80.0"),
        "canonical_game_id": None,
        "igdb_id": 1234,
        "igdb_name": "Halo 3",
        "aliases": ["Halo 3: ODST"],
    })
    assert g.igdb_id == 1234 and g.aliases == ["Halo 3: ODST"]
    # igdb_id is CASE WHEN igdb_id > 0 — null when unmatched
    g2 = GroupingSuggestionGame.model_validate({**g.model_dump(), "igdb_id": None, "igdb_name": None, "aliases": []})
    assert g2.igdb_id is None

    resp = GroupingSuggestionsResponse.model_validate({"suggestions": [{"games": [g.model_dump(), g2.model_dump()]}]})
    assert len(resp.suggestions[0].games) == 2


def test_small_ack_models():
    assert PsnConsolesResponse.model_validate({"consoles": ["PS4", "PS5"]}).consoles == ["PS4", "PS5"]
    assert GroupResponse.model_validate({"canonical_game_id": 9}).canonical_game_id == 9
    assert UngroupResponse.model_validate({"ungrouped": 2}).ungrouped == 2
    assert DismissGroupingResponse.model_validate({"dismissed": 1}).dismissed == 1
    assert RefreshGuideLinksResponse.model_validate({"guide_url": None}).guide_url is None
    r = ImportExophaseCatalogResponse.model_validate({
        "game_name": "Halo 3", "exo_slug": "halo-3-xbox-360", "awards_found": 50, "achievements_created": 3,
    })
    assert r.awards_found == 50
    for model, bad in [
        (GroupResponse, {"canonical_game_id": "x"}),
        (UngroupResponse, {}),
        (PsnConsolesResponse, {"consoles": "PS5"}),
    ]:
        with pytest.raises(ValidationError):
            model.model_validate(bad)
