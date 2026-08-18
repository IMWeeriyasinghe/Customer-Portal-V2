from sqlalchemy.orm import Session

from app.integrations.bamboo.upsert_rules import BENCH_CLIENT_NAME_NORMALIZED, normalize_key, remove_empty_values
from app.models.client import Client


def upsert_client(db: Session, *, name: str, source_key: str) -> tuple[Client, bool]:
    """
    Idempotent upsert by source_key. Blank incoming fields never overwrite
    an existing value (FLOW.md §10) — only non-empty fields are applied to
    an existing row.

    is_internal_bench is derived from the name itself (never a caller-
    supplied flag) so it's set correctly regardless of which resolution
    path (explicit Client Details field vs. bench-department fallback)
    produced this name — both represent the same real-world Internal
    Bench pseudo-client and must carry the same authorization-boundary
    flag (app/services/scope.py).
    """
    name_normalized = normalize_key(name)
    existing = db.query(Client).filter(Client.source_key == source_key).first()
    payload = remove_empty_values({"name": name, "name_normalized": name_normalized})
    payload["is_internal_bench"] = name_normalized == BENCH_CLIENT_NAME_NORMALIZED

    if existing:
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
