"""Read side of the known sync state (issue #102).

build_fetch_known lives here: it is the one place that knows what each
platform's fetch() needs from the database. The mapping is polymorphic —
one KnownStateWriter per KNOWN_STATE subclass, registered by type — so there
is no string-keyed table and no platform-key branching anywhere. Platform
modules never import this module (the app.db guard forbids it); they only
declare their KNOWN_STATE, which selects the writer here.
"""

from typing import Any, Generic, TypeVar

from app.db.repositories.achievements import get_earned_counts
from app.db.repositories.games import (
    get_psn_games_missing_trophy_details,
    list_gog_catalog,
)
from app.platforms import PLATFORMS
from app.platforms.base import KnownSyncState, Platform
from app.platforms.gog import GOGKnownState
from app.platforms.psn import PSNKnownState

S = TypeVar("S", bound=KnownSyncState)


class KnownStateWriter(Generic[S]):
    """Builds one linked account's KnownSyncState.

    The base writer produces the standard state (earned_counts only); its
    STATE default makes the base class directly instantiable. A platform whose
    fetch() needs more declares a KNOWN_STATE subclass and a writer subclass
    registered for it; write() is a template method — super().write() builds
    the base state, the override fills its own fields.
    """

    STATE: type[S] = KnownSyncState

    def __init__(self, conn, linked_account_id: int) -> None:
        self._conn = conn
        self._linked_account_id = linked_account_id

    async def write(self) -> S:
        return self.STATE(
            earned_counts=await get_earned_counts(self._conn, self._linked_account_id),
        )


_WRITERS: dict[type[KnownSyncState], type[KnownStateWriter[Any]]] = {}


def register(state_cls: type[KnownSyncState]):
    """Class decorator tying a writer to the KNOWN_STATE it populates."""
    def deco(writer_cls: type[KnownStateWriter[Any]]) -> type[KnownStateWriter[Any]]:
        _WRITERS[state_cls] = writer_cls
        return writer_cls
    return deco


@register(GOGKnownState)
class GOGWriter(KnownStateWriter[GOGKnownState]):
    STATE = GOGKnownState

    async def write(self) -> GOGKnownState:
        state = await super().write()
        state.gog_catalog = await list_gog_catalog(self._conn, self._linked_account_id)
        return state


@register(PSNKnownState)
class PSNWriter(KnownStateWriter[PSNKnownState]):
    STATE = PSNKnownState

    async def write(self) -> PSNKnownState:
        state = await super().write()
        state.psn_games_missing_trophy_details = await get_psn_games_missing_trophy_details(
            self._conn, self._linked_account_id,
        )
        return state


def writer_for(platform_cls: type[Platform]) -> type[KnownStateWriter[Any]]:
    """The writer for a platform, selected by its declared KNOWN_STATE."""
    state_cls = platform_cls.KNOWN_STATE
    if state_cls is KnownSyncState:
        return KnownStateWriter
    try:
        return _WRITERS[state_cls]
    except KeyError:
        raise RuntimeError(
            f"{platform_cls.__name__} declares {state_cls.__name__} but no writer is "
            f"registered for it (app/db/repositories/known_state.py)"
        ) from None


def _validate_writers() -> None:
    """Boot check, both directions: every non-base KNOWN_STATE of a registered
    platform has a writer, and every writer serves a registered platform's state.
    """
    declared = {cls.KNOWN_STATE for cls in PLATFORMS.values()} - {KnownSyncState}
    missing = declared - set(_WRITERS)
    orphan = set(_WRITERS) - declared
    if missing or orphan:
        raise RuntimeError(
            "KnownStateWriter registry mismatch: no writer for "
            f"{sorted(c.__name__ for c in missing)}, orphan writer(s) for "
            f"{sorted(c.__name__ for c in orphan)}"
        )


_validate_writers()


async def build_fetch_known(conn, platform: str, linked_account_id: int) -> KnownSyncState:
    """The DB-known state one platform's fetch() needs (see Platform.KNOWN_STATE).

    Platform modules never call this: the sync layer does, before fetch().
    """
    return await writer_for(PLATFORMS[platform])(conn, linked_account_id).write()
