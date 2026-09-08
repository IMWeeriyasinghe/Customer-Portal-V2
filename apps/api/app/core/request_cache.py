"""
Per-request memoisation keyed off the SQLAlchemy Session.

Every request receives its own Session from ``app.core.db.get_db()``, so
``Session.info`` is a natural request-scoped namespace - it is a fresh dict per
Session (our ``sessionmaker`` sets no shared ``info`` default), and each unit
test builds its own Session via the ``db_session`` fixture, so a cached value
never leaks between requests or between tests.

Purpose: collapse the repeated ``compute_permissions()`` /
``resolve_effective_config()`` work a single admin request performs. Before this,
one ``/admin/*`` request resolved the caller's permissions 2-3 times (the route
dependency, the ``_require_actor_is_portal_administrator`` guard, and the
View-As-aware ``get_permissions``), each an independent 3-5 statement round-trip,
and re-read the derived-access config row on every request in the Management
fan-out. These are pure, read-only computations within a request except where the
request itself mutates the underlying rows - those mutation paths call
``invalidate()`` so a later read in the same request still sees the change.
"""
from __future__ import annotations

from collections.abc import Callable

from sqlalchemy.orm import Session

_NS = "_request_cache"


def cached[T](db: Session, key: tuple, factory: Callable[[], T]) -> T:
    """Return ``key``'s value from this Session's request cache, computing it once."""
    store: dict = db.info.setdefault(_NS, {})
    if key not in store:
        store[key] = factory()
    return store[key]


def invalidate(db: Session, *key_prefixes: object) -> None:
    """
    Drop cached entries whose tuple key begins with any of ``key_prefixes``
    (drop everything if none are given). Call this from a request path that
    mutates rows a cached computation depends on, so a subsequent read in the
    same request recomputes.
    """
    store: dict | None = db.info.get(_NS)
    if not store:
        return
    if not key_prefixes:
        store.clear()
        return
    prefixes = set(key_prefixes)
    for key in list(store):
        if isinstance(key, tuple) and key and key[0] in prefixes:
            del store[key]
