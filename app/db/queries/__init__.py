"""Per-screen read queries, one module per screen or feature area.

Queries shape SQL results for a single page or API response (summary,
statistics, leaderboard, admin tooling, export, library/game detail,
achievement search). They never write — one deliberate exception: the
admin maintenance actions (clear_exophase_icons, clear_hltb,
reset_failed_igdb_ids, delete_platform_games), documented in
``app/db/__init__.py``; aggregate writes and identity lookups live in
``app.db.repositories``. This is the read side of the
CQRS-lite split described in ``app/db/__init__.py`` — import from the owning
module.
"""
