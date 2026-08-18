import uuid

from sqlalchemy.orm import Session

from app.models.preassignment import STATUS_PENDING, PortalPreassignment


def list_preassignments(db: Session) -> list[PortalPreassignment]:
    return db.query(PortalPreassignment).order_by(PortalPreassignment.created_at.desc()).all()


def create_preassignment(
    db: Session, *, email: str, intended_role: str, client_id_hint: uuid.UUID | None
) -> PortalPreassignment:
    normalized = email.strip().lower()
    existing = db.query(PortalPreassignment).filter(PortalPreassignment.email_normalized == normalized).first()
    if existing:
        existing.intended_role = intended_role
        existing.client_id_hint = str(client_id_hint) if client_id_hint else None
        existing.status = STATUS_PENDING
        db.commit()
        db.refresh(existing)
        return existing

    row = PortalPreassignment(
        email=email,
        email_normalized=normalized,
        intended_role=intended_role,
        client_id_hint=str(client_id_hint) if client_id_hint else None,
        status=STATUS_PENDING,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_preassignment_status(
    db: Session, *, preassignment_id: uuid.UUID, status: str
) -> PortalPreassignment | None:
    row = db.query(PortalPreassignment).filter(PortalPreassignment.id == preassignment_id).first()
    if not row:
        return None
    row.status = status
    db.commit()
    db.refresh(row)
    return row
