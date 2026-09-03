import uuid

from sqlalchemy.orm import Session

from app.models.audit import AuditEvent


def record_audit_event(
    db: Session,
    *,
    actor_user_id: uuid.UUID,
    action: str,
    correlation_id: str,
    target_type: str = "",
    target_id: str = "",
    details: dict | None = None,
    commit: bool = True,
) -> AuditEvent:
    """
    Append-only audit record (FLOW.md §6/§14). Never updated or deleted
    after creation.

    commit=True (default): the audit row is its own committed unit, the
    long-standing behaviour for callers that have already committed the
    change they are recording.

    commit=False: the row is added + flushed only, so it commits atomically
    with the caller's own pending change in a single transaction. Use this
    whenever the state change and its audit row must both land or both roll
    back (e.g. a Portal Admin role change) - the caller owns the commit.
    A flush failure here still surfaces before the caller commits, so the
    pending state change never lands without its audit row.
    """
    event = AuditEvent(
        actor_user_id=actor_user_id,
        action=action,
        correlation_id=correlation_id,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
    )
    db.add(event)
    if commit:
        db.commit()
        db.refresh(event)
    else:
        db.flush()
    return event
