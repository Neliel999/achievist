"""
Contract tests for the debug response models (app/schemas/debug.py). DB-free:
the *_sample / titleId fields are Any on purpose (the endpoints exist to show
unexpected upstream shapes), while statuses, counts and ids are pinned typed.
"""

from app.schemas.debug import ExophaseDebugResponse, Xbox360DebugResponse


def test_xbox_360_debug_shape_with_raw_samples():
    r = Xbox360DebugResponse.model_validate({
        "game_id": 5,
        "xbox_title_id": "1094846720",
        "signed_in_xuid": "2533274790396104",
        "title_v1_status": 200,
        "title_v1_sample": {"achievements": [{"id": "1"}]},   # parsed JSON
        "title_v2_status": 403,
        "title_v2_sample": "Forbidden",                        # raw text fallback
        "accounts_checked": [{
            "xuid": "2533274790396105",
            "account": None,
            "user_v1_status": 200,
            "user_v1_sample": {"achievements": []},
            "user_v2_status": 200,
            "user_v2_sample": {"achievements": []},
            "other_titleids_same_name": [
                {"titleId": 999, "currentAchievements": 7, "totalAchievements": 11},
                {"titleId": "1000", "currentAchievements": None, "totalAchievements": None},
            ],
        }],
    })
    assert set(r.model_dump()) == set(Xbox360DebugResponse.model_fields)
    # Any fields pass through untouched, whatever shape upstream sent
    assert r.title_v1_sample == {"achievements": [{"id": "1"}]}
    assert r.title_v2_sample == "Forbidden"
    assert r.accounts_checked[0].other_titleids_same_name[1].titleId == "1000"


def test_exophase_debug_shape():
    r = ExophaseDebugResponse.model_validate({
        "exophase_total_games": 120,
        "exophase_360_games": 3,
        "exophase_360_titles": ["Halo 3"],
        "db_xbox_games_with_missing_icons": [{
            "db_game": "Halo 3",
            "slug": "halo-3",
            "exo_slug": None,
            "missing_icons": 12,
            "exophase_match": "12345",
            "is_360_match": None,
        }],
    })
    assert set(r.model_dump()) == set(ExophaseDebugResponse.model_fields)
    entry = r.db_xbox_games_with_missing_icons[0]
    assert entry.exo_slug is None and entry.is_360_match is None
    assert entry.exophase_match == "12345"
    # the JSON API sends master_id as a number — raw passthrough field (Any), no 500
    r2 = ExophaseDebugResponse.model_validate({
        "exophase_total_games": 1,
        "exophase_360_games": 0,
        "exophase_360_titles": [],
        "db_xbox_games_with_missing_icons": [{
            "db_game": "Halo 3", "slug": "halo-3", "exo_slug": None,
            "missing_icons": 1, "exophase_match": 777, "is_360_match": None,
        }],
    })
    assert r2.db_xbox_games_with_missing_icons[0].exophase_match == 777
    assert r2.model_dump(mode="json")["db_xbox_games_with_missing_icons"][0]["exophase_match"] == 777
