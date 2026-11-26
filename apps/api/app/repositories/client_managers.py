"""
Client Manager upsert (correction pass - a client can have multiple
concurrent managers; see docs/integrations/bamboohr/BAMBOOHR_CLIENT_STATUS_AND_MANAGERS.md).

Identity rule (deliberately conservative about merging):
  - A manager row WITH a normalized email is upserted by
    (client_id, manager_email_normalized) - the only reliable
    de-duplication key. Two Client Details rows for the same client
    carrying the same manager email collapse to one ClientManager row
    (matching "one manager, multiple employees at that client").
  - A manager row WITHOUT an email is never merged with anything by name
    similarity - it gets its own ClientManager scoped to the specific
    Client Details row it came from (source_key includes the row id),
    so two same-named-but-unverifiable managers never silently collapse
    into one, and are never confused with an unrelated same-named
    manager at another client or row.
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager


def _normalize_email(value: str) -> str:
    return (value or "").strip().lower()


def upsert_client_manager(
    db: Session,
    *,
    client_id: uuid.UUID,
    manager_name: str,
    manager_email: str,
    manager_phone: str,
    source: str,
    client_details_row_id: str,
) -> ClientManager:
    """
    Idempotent upsert. Blank name/phone never overwrites a previously
    good value (mirrors the codebase-wide "blank never overwrites" rule)
    - only non-blank incoming fields are applied to an existing row, but
    is_active/last_seen_at/last_synced_at are always refreshed since this
    function is only ever called for a manager relationship actually
    observed in the current run.
    """
    normalized_email = _normalize_email(manager_email)
    now = datetime.now(UTC)

    if normalized_email:
        source_key = f"bamboohr:client:{client_id}:manager:{normalized_email}"
    else:
        # No reliable identity - scope to the exact source row so it's
        # never merged with any other manager by name alone.
        source_key = f"bamboohr:client:{client_id}:manager:row:{client_details_row_id}"

    existing = db.query(ClientManager).filter(ClientManager.source_key == source_key).first()
    if existing:
        if manager_name:
            existing.manager_name = manager_name
        if manager_email:
            existing.manager_email = manager_email
            existing.manager_email_normalized = normalized_email
        if manager_phone:
            existing.manager_phone = manager_phone
        existing.is_active = True
        existing.last_seen_at = now
        existing.last_synced_at = now
        db.flush()
        return existing

    manager = ClientManager(
        client_id=client_id,
        manager_name=manager_name,
        manager_email=manager_email,
        manager_email_normalized=normalized_email,
        manager_phone=manager_phone,
        source=source,
        source_key=source_key,
        is_active=True,
        first_seen_at=now,
        last_seen_at=now,
        last_synced_at=now,
    )
    db.add(manager)
    db.flush()
    return manager


def link_assignment_manager(
    db: Session,
    *,
    employee_client_assignment_id: uuid.UUID,
    client_manager_id: uuid.UUID,
    source: str,
) -> EmployeeClientAssignmentManager:
    """
    Idempotent upsert of the assignment<->manager junction row. Schema
    allows more than one current link per assignment (see the model's own
    comment); today's Client Details data only ever produces one per row,
    so in practice each assignment has at most one current link, but nothing
    here enforces that as a hard limit.
    """
    now = datetime.now(UTC)
    source_key = f"{employee_client_assignment_id}:{client_manager_id}"

    existing = (
        db.query(EmployeeClientAssignmentManager)
        .filter(EmployeeClientAssignmentManager.source_key == source_key)
        .first()
    )
    if existing:
        existing.is_current = True
        existing.last_seen_at = now
        db.flush()
        return existing

    link = EmployeeClientAssignmentManager(
        employee_client_assignment_id=employee_client_assignment_id,
        client_manager_id=client_manager_id,
        source=source,
        source_key=source_key,
        is_current=True,
        first_seen_at=now,
        last_seen_at=now,
    )
    db.add(link)
    db.flush()
    return link


def mark_assignment_managers_not_current(
    db: Session, *, employee_client_assignment_id: uuid.UUID, keep_client_manager_ids: set[uuid.UUID]
) -> int:
    """Closes (never deletes) junction rows for this assignment not reaffirmed this run."""
    stale = (
        db.query(EmployeeClientAssignmentManager)
        .filter(
            EmployeeClientAssignmentManager.employee_client_assignment_id == employee_client_assignment_id,
            EmployeeClientAssignmentManager.is_current == true(),
            ~EmployeeClientAssignmentManager.client_manager_id.in_(keep_client_manager_ids)
            if keep_client_manager_ids
            else True,
        )
        .all()
    )
    for row in stale:
        row.is_current = False
    db.flush()
    return len(stale)
