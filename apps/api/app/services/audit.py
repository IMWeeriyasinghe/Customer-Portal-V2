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
) -> AuditEvent:
    """Append-only audit record (FLOW.md §6/§14). Never updated or deleted after creation."""
    event = AuditEvent(
        actor_user_id=actor_user_id,
        action=action,
        correlation_id=correlation_id,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return event
