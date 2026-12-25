"""Aggregate modules: writes and identity lookups — one module per aggregate,
plus ``admin`` for cross-aggregate maintenance writes.

Repositories own the write side of the database layer: upserts, deletes,
state transitions and lookups by identity (user, linked account, game id,
platform key). They keep the aggregate's data consistent; screen-shaped
reads live in ``app.db.queries`` — the grouping-suggestion reads in
``canonical`` are the one deliberate exception (see
``app/db/__init__.py``). Nothing is re-exported here — import from
the owning module.
"""
