"""Per-screen read queries, one module per screen or feature area.

Queries shape SQL results for a single page or API response (summary,
statistics, leaderboard, admin tooling, export, library/game detail,
achievement search). They never write; aggregate writes and identity lookups
live in ``app.db.repositories``. This is the read side of the
CQRS-lite split described in ``app/db/__init__.py`` — import from the owning
module.
"""
