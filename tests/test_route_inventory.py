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


# API routes already converted to a response_model (issue #96, one router per
# PR). The assertion compares sets in both directions, so a route added
# without a response_model fails, and converting a router without adding its
# entries here fails too. UNTYPED_ROUTES is now empty: every JSON API route is
# typed. The SPA catch-all and NON_JSON_ROUTES below are exempt: they are not
# JSON-body routes, so a response_model does not apply to them.
TYPED_ROUTES: set[tuple[str, str]] = {
    ("/api/summary", "GET"),
    ("/api/leaderboard", "GET"),
    ("/api/leaderboard/games", "GET"),
    ("/api/leaderboard/games/{platform_game_id}/compare", "GET"),
    ("/api/users", "GET"),
    ("/api/users", "POST"),
    ("/api/users/{user_id}", "DELETE"),
    ("/api/profile", "GET"),
    ("/api/profile", "PUT"),
    ("/api/statistics", "GET"),
    ("/api/milestones", "GET"),
    ("/api/chase-list", "GET"),
    ("/api/activity", "GET"),
    ("/api/statistics/platform/{platform}", "GET"),
    ("/api/activity/family", "GET"),
    ("/api/diagnostics", "GET"),
    ("/api/diagnostics/logs", "GET"),
    ("/api/xbox-setup", "GET"),
    ("/api/xbox-setup-poll", "GET"),
    ("/api/gog-setup", "GET"),
    ("/api/gog-setup", "POST"),
    ("/api/sync/progress", "GET"),
    ("/api/unlocks/recent", "GET"),
    ("/api/sync", "POST"),
    ("/api/backups", "GET"),
    ("/api/backups", "POST"),
    ("/api/export", "GET"),
    ("/api/auth/status", "GET"),
    ("/api/auth/setup", "POST"),
    ("/api/auth/login", "POST"),
    ("/api/auth/logout", "POST"),
    ("/api/xbox-360-debug", "GET"),
    ("/api/exophase-debug", "GET"),
    ("/api/platforms", "GET"),
    ("/api/accounts", "GET"),
    ("/api/accounts", "POST"),
    ("/api/accounts/{account_id}/sync", "POST"),
    ("/api/xbox-dedup", "POST"),
    ("/api/xbox-dedup-games", "POST"),
    ("/api/psn-service-status", "GET"),
    ("/api/psn-service-ticket", "POST"),
    ("/api/xbox-service-status", "GET"),
    ("/api/hltb-test", "GET"),
    ("/api/exophase-refresh", "POST"),
    ("/api/exophase-import-icons", "POST"),
    ("/api/hltb-refresh", "POST"),
    ("/api/igdb-refresh", "POST"),
    ("/api/sgdb-refresh", "POST"),
    ("/api/sgdb-search", "GET"),
    ("/api/sgdb-set", "POST"),
    ("/api/art-set", "POST"),
    ("/api/games", "GET"),
    ("/api/psn/consoles", "GET"),
    ("/api/achievements/search", "GET"),
    ("/api/games/group", "POST"),
    ("/api/games/ungroup", "POST"),
    ("/api/games/grouping-suggestions", "GET"),
    ("/api/games/grouping-suggestions/dismiss", "POST"),
    ("/api/games/{platform_game_id}", "GET"),
    ("/api/games/{platform_game_id}/refresh-guide-links", "POST"),
    ("/api/games/{platform_game_id}/achievements", "GET"),
    ("/api/games/{platform_game_id}/import-exophase-catalog", "POST"),
}

# Routes that never return a JSON body, so response_model does not apply
# (tracked under epic #110): the image proxy streams upstream bytes, the
# backup download is a FileResponse, and the two DELETEs answer 204 No
# Content. test_non_json_routes_are_exempt_for_a_reason pins that they really
# are non-JSON, so the exemption cannot silently swallow a route that starts
# returning JSON.
NON_JSON_ROUTES: set[tuple[str, str]] = {
    ("/api/img", "GET"),
    ("/api/backups/{filename}", "GET"),
    ("/api/backups/{filename}", "DELETE"),
    ("/api/accounts/{account_id}", "DELETE"),
}

UNTYPED_ROUTES: set[tuple[str, str]] = {
    (path, method)
    for path, method, _name in EXPECTED_ROUTES
    if path != "/{full_path:path}"
    and (path, method) not in TYPED_ROUTES | NON_JSON_ROUTES
}


def test_every_api_route_has_a_response_model():
    untyped = {
        (r.path, ",".join(sorted(r.methods)))
        for r in app.routes
        if isinstance(r, APIRoute)
        and r.include_in_schema
        and r.response_model is None
        and (r.path, ",".join(sorted(r.methods))) not in NON_JSON_ROUTES
    }
    # UNTYPED_ROUTES is empty: every JSON API route declares a response_model.
    assert UNTYPED_ROUTES == set()
    assert untyped == UNTYPED_ROUTES


def test_non_json_routes_are_exempt_for_a_reason():
    # The exemption is only valid while these routes really return no JSON
    # body: no response_model, and the DELETEs declare 204 No Content.
    for path, method in NON_JSON_ROUTES:
        routes = [
            r for r in app.routes
            if isinstance(r, APIRoute) and r.path == path and method in r.methods
        ]
        assert len(routes) == 1, f"{method} {path} not registered exactly once"
        route = routes[0]
        assert route.response_model is None
        assert route.include_in_schema  # they stay visible in openapi.json
        if method == "DELETE":
            assert route.status_code == 204
