"""
Route inventory contract test.

Freezes the exact API surface — path, methods and handler name — so the
main.py -> routers/ + sync/jobs + db-package refactor cannot silently drop,
rename or re-method a route. EXPECTED_ROUTES stays frozen: it is written out
by hand and compared as a sorted multiset, so a lost, duplicated, renamed or
re-methoded route still fails, while moving a handler into another module
(which is what the refactor does) does not.

Registration order is not frozen any more, because after the split the
declarations no longer live in one file and most of them cannot affect each
other. Order only matters within a prefix family, and only there when one
route could match a path belonging to another: Starlette matches in
registration order, so a parameterized route declared first would swallow its
static siblings under the same prefix — /api/games/{platform_game_id} only
leaves /api/games/group alone because the static path comes first. Those
orderings are behaviourally load-bearing, so they are asserted explicitly
below on the live app. (The {full_path:path} SPA catch-all is last by the same
rule; it is covered by tests/test_endpoint_auth.py, where a catch-all in front
of /api/* would answer with HTML instead of a 401.)

If a change to this list is intentional, update EXPECTED_ROUTES deliberately
in the same PR that changes the routes.
"""

from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.main import app

EXPECTED_ROUTES: list[tuple[str, str, str]] = [
    ('/api/auth/status', 'GET', 'auth_status'),
    ('/api/auth/setup', 'POST', 'auth_setup'),
    ('/api/auth/login', 'POST', 'auth_login'),
    ('/api/auth/logout', 'POST', 'auth_logout'),
    ('/api/users', 'GET', 'list_users'),
    ('/api/users', 'POST', 'create_user_account'),
    ('/api/users/{user_id}', 'DELETE', 'delete_user_account'),
    ('/api/profile', 'GET', 'get_profile'),
    ('/api/profile', 'PUT', 'update_profile'),
    ('/api/leaderboard', 'GET', 'leaderboard'),
    ('/api/leaderboard/games', 'GET', 'leaderboard_games'),
    ('/api/leaderboard/games/{platform_game_id}/compare', 'GET', 'compare_game_achievements'),
    ('/api/summary', 'GET', 'summary'),
    ('/api/games', 'GET', 'games'),
    ('/api/psn/consoles', 'GET', 'psn_consoles'),
    ('/api/achievements/search', 'GET', 'achievements_search'),
    ('/api/games/group', 'POST', 'group_games_endpoint'),
    ('/api/games/ungroup', 'POST', 'ungroup_games_endpoint'),
    ('/api/games/grouping-suggestions', 'GET', 'grouping_suggestions'),
    ('/api/games/grouping-suggestions/dismiss', 'POST', 'dismiss_grouping_suggestion'),
    ('/api/games/{platform_game_id}', 'GET', 'game_detail'),
    ('/api/statistics', 'GET', 'statistics'),
    ('/api/milestones', 'GET', 'milestones'),
    ('/api/chase-list', 'GET', 'chase_list'),
    ('/api/activity', 'GET', 'activity'),
    ('/api/statistics/platform/{platform}', 'GET', 'statistics_platform'),
    ('/api/games/{platform_game_id}/refresh-guide-links', 'POST', 'refresh_guide_links'),
    ('/api/games/{platform_game_id}/achievements', 'GET', 'game_achievements'),
    ('/api/hltb-test', 'GET', 'hltb_test'),
    ('/api/exophase-origin-debug', 'GET', 'exophase_origin_debug'),
    ('/api/exophase-match-debug', 'GET', 'exophase_match_debug'),
    ('/api/exophase-page-debug', 'GET', 'exophase_page_debug'),
    ('/api/exophase-refresh', 'POST', 'exophase_refresh'),
    ('/api/exophase-import-icons', 'POST', 'exophase_import_icons'),
    ('/api/games/{platform_game_id}/import-exophase-catalog', 'POST', 'import_exophase_catalog'),
    ('/api/hltb-refresh', 'POST', 'hltb_refresh'),
    ('/api/igdb-refresh', 'POST', 'igdb_refresh'),
    ('/api/sgdb-refresh', 'POST', 'sgdb_refresh'),
    ('/api/sgdb-search', 'GET', 'sgdb_search'),
    ('/api/sgdb-set', 'POST', 'sgdb_set'),
    ('/api/art-set', 'POST', 'art_set'),
    ('/api/sync/progress', 'GET', 'sync_progress'),
    ('/api/unlocks/recent', 'GET', 'recent_unlocks'),
    ('/api/activity/family', 'GET', 'family_activity'),
    ('/api/sync', 'POST', 'trigger_sync'),
    ('/api/backups', 'GET', 'get_backups'),
    ('/api/backups', 'POST', 'create_backup_now'),
    ('/api/backups/{filename}', 'GET', 'download_backup'),
    ('/api/backups/{filename}', 'DELETE', 'remove_backup'),
    ('/api/export', 'GET', 'export_my_data'),
    ('/api/platforms', 'GET', 'list_platforms'),
    ('/api/accounts', 'GET', 'list_accounts'),
    ('/api/accounts', 'POST', 'connect_account'),
    ('/api/accounts/{account_id}', 'DELETE', 'disconnect_account'),
    ('/api/accounts/{account_id}/sync', 'POST', 'sync_account'),
    ('/api/xbox-dedup', 'POST', 'xbox_dedup'),
    ('/api/xbox-dedup-games', 'POST', 'xbox_dedup_games'),
    ('/api/psn-service-status', 'GET', 'psn_service_status'),
    ('/api/psn-service-ticket', 'POST', 'psn_service_ticket'),
    ('/api/xbox-service-status', 'GET', 'xbox_service_status'),
    ('/api/xbox-setup', 'GET', 'xbox_setup'),
    ('/api/xbox-setup-poll', 'GET', 'xbox_setup_poll'),
    ('/api/gog-setup', 'GET', 'gog_setup'),
    ('/api/gog-setup', 'POST', 'gog_setup_submit'),
    ('/api/xbox-360-debug', 'GET', 'xbox_360_debug'),
    ('/api/exophase-debug', 'GET', 'exophase_debug'),
    ('/api/diagnostics', 'GET', 'diagnostics'),
    ('/api/diagnostics/logs', 'GET', 'diagnostics_logs'),
    ('/api/img', 'GET', 'proxy_image'),
    ('/{full_path:path}', 'GET', 'spa_fallback'),
]


# Orderings that are behaviourally load-bearing: a static path that has a
# parameterized sibling under the same prefix, and must therefore be
# registered first. (method, static path, parameterized sibling path)
STATIC_BEFORE_PARAMETER: list[tuple[str, str, str]] = [
    # The library: every static /api/games/* path is declared before
    # /api/games/{platform_game_id}, which would otherwise match them all.
    ("POST", "/api/games/group", "/api/games/{platform_game_id}"),
    ("POST", "/api/games/ungroup", "/api/games/{platform_game_id}"),
    ("GET", "/api/games/grouping-suggestions", "/api/games/{platform_game_id}"),
    ("POST", "/api/games/grouping-suggestions/dismiss", "/api/games/{platform_game_id}"),
    # The other prefix families: static list/collection routes ahead of the
    # {placeholder} route that shares their prefix.
    ("GET", "/api/backups", "/api/backups/{filename}"),
    ("GET", "/api/accounts", "/api/accounts/{account_id}"),
    ("POST", "/api/accounts", "/api/accounts/{account_id}"),
    ("GET", "/api/users", "/api/users/{user_id}"),
    ("POST", "/api/users", "/api/users/{user_id}"),
    ("GET", "/api/leaderboard/games", "/api/leaderboard/games/{platform_game_id}/compare"),
]


# Routers already converted to typed contracts (#96 — one router per PR):
# every listed route must declare a Pydantic response_model. Grow this list
# as routers are converted; the end state is every /api/* route in
# EXPECTED_ROUTES (the SPA catch-all stays response_model-less on purpose —
# it serves HTML, not JSON).
CONTRACTED_ROUTES: list[tuple[str, str]] = [
    ("/api/summary", "GET"),
]


def _inventory() -> list[tuple[str, str, str]]:
    return [
        (r.path, ",".join(sorted(r.methods)), r.name)
        for r in app.routes
        if isinstance(r, APIRoute)
    ]


def _route_index(path: str, method: str | None = None) -> int:
    """Registration position of a route on the live app (first match)."""
    for i, route in enumerate(app.routes):
        if not isinstance(route, APIRoute) or route.path != path:
            continue
        if method is None or method in route.methods:
            return i
    raise AssertionError(f"route not registered: {method or '*'} {path}")


def test_route_inventory_is_unchanged():
    # Same surface, whatever module the handlers now live in: sorted, so a
    # route moved to another router keeps the test green, while a dropped,
    # duplicated, renamed or re-methoded one does not.
    assert sorted(_inventory()) == sorted(EXPECTED_ROUTES)

    # And the orderings that do have to hold still hold.
    for method, static_path, parameterized_path in STATIC_BEFORE_PARAMETER:
        assert _route_index(static_path, method) < _route_index(parameterized_path), (
            f"{method} {static_path} must be registered before "
            f"{parameterized_path}, which matches it"
        )


def test_contracted_routes_declare_a_pydantic_response_model():
    for path, method in CONTRACTED_ROUTES:
        routes = [
            r
            for r in app.routes
            if isinstance(r, APIRoute) and r.path == path and method in r.methods
        ]
        assert routes, f"{method} {path} is not registered"
        for r in routes:
            assert r.response_model is not None, (
                f"{method} {path} ({r.name}) is in CONTRACTED_ROUTES but declares no response_model"
            )
            assert isinstance(r.response_model, type) and issubclass(r.response_model, BaseModel), (
                f"{method} {path} ({r.name}) response_model is not a Pydantic model"
            )
