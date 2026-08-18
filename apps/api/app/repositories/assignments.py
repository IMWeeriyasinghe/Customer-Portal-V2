import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.assignment import STATUS_ACTIVE, STATUS_REVOKED, UserClientAssignment


def grant_client_assignment(
    db: Session,
    *,
    user_id: uuid.UUID,
    client_id: uuid.UUID,
    assignment_type: str,
    manager_scope: str | None = None,
    granted_by_user_id: uuid.UUID | None = None,
) -> tuple[UserClientAssignment, bool]:
    """
    Creates an active (user, client, assignment_type) relationship, or
    idempotently returns the existing active one (FLOW.md §13 case 13:
    duplicate active relationship creation is rejected or idempotently
    resolved — never silently duplicated). Enforced here at the repository
    layer rather than a DB-level partial unique index; see the comment on
    UserClientAssignment for why.
    """
    existing = (
        db.query(UserClientAssignment)
        .filter(
            UserClientAssignment.user_id == user_id,
            UserClientAssignment.client_id == client_id,
            UserClientAssignment.assignment_type == assignment_type,
            UserClientAssignment.status == STATUS_ACTIVE,
        )
        .first()
    )
    if existing:
        return existing, False

    assignment = UserClientAssignment(
        user_id=user_id,
        client_id=client_id,
        assignment_type=assignment_type,
        manager_scope=manager_scope,
        granted_by_user_id=granted_by_user_id,
    )
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment, True


def revoke_client_assignment(
    db: Session, *, assignment_id: uuid.UUID, revoked_by_user_id: uuid.UUID
) -> UserClientAssignment | None:
    """Revoke (never delete — FLOW.md §12 Gate 5: 'use revoke/close semantics'). Idempotent if already revoked."""
    assignment = db.query(UserClientAssignment).filter(UserClientAssignment.id == assignment_id).first()
    if not assignment:
        return None

    if assignment.status == STATUS_ACTIVE:
        assignment.status = STATUS_REVOKED
        assignment.revoked_by_user_id = revoked_by_user_id
        assignment.revoked_at = datetime.now(UTC)
        db.commit()
        db.refresh(assignment)
    return assignment
