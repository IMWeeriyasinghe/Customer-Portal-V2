from sqlalchemy.orm import Session

from app.integrations.bamboo.upsert_rules import (
    BENCH_CLIENT_NAME_NORMALIZED,
    DIJITAL_TEAM_CLIENT_NAME_NORMALIZED,
    normalize_key,
    remove_empty_values,
)
from app.models.client import Client


def _classify_by_name(name_normalized: str) -> str:
    if name_normalized == BENCH_CLIENT_NAME_NORMALIZED:
        return "internal_bench"
    if name_normalized == DIJITAL_TEAM_CLIENT_NAME_NORMALIZED:
        return "dijital_team"
    return "external"


def upsert_client(db: Session, *, name: str, source_key: str) -> tuple[Client, bool]:
    """
    Idempotent upsert by source_key. Blank incoming fields never overwrite
    an existing value (FLOW.md §10) — only non-empty fields are applied to
    an existing row.

    classification (and is_internal_bench, kept strictly in sync with it)
    is derived from the resolved name itself (never a caller-supplied
    flag) so it's set correctly regardless of which resolution path
    (explicit Client Details field vs. bench-department fallback)
    produced this name. A "needs_review" row (a retired legacy row from
    before the classification fix) is never touched here — its source_key
    was deliberately retired during migration so a new sync can never
    match and silently re-contaminate it; a fresh sync always creates a
    new, correctly-classified row instead.
    """
    name_normalized = normalize_key(name)
    existing = db.query(Client).filter(Client.source_key == source_key).first()
    payload = remove_empty_values({"name": name, "name_normalized": name_normalized})
    classification = _classify_by_name(name_normalized)
    payload["classification"] = classification
    payload["is_internal_bench"] = classification == "internal_bench"

    if existing:
        if existing.classification == "needs_review":
            # Defense in depth: an unreconciled legacy row must never be
            # silently reclassified by an ordinary sync upsert - only the
            # explicit reconciliation script (with its own dry-run/apply
            # safeguards) may resolve a needs_review row.
            payload.pop("classification", None)
            payload.pop("is_internal_bench", None)
        for key, value in payload.items():
            setattr(existing, key, value)
        db.flush()
        return existing, False

    client = Client(source_key=source_key, **payload)
    db.add(client)
    db.flush()
    return client, True


def load_known_client_names_normalized(db: Session) -> set[str]:
    return {row[0] for row in db.query(Client.name_normalized).filter(Client.is_active.is_(True)).all()}
