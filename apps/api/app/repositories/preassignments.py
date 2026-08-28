import uuid

from sqlalchemy.orm import Session

from app.models.preassignment import (
    MODE_ADD,
    SOURCE_ADMIN,
    STATUS_CONVERTED,
    STATUS_PENDING,
    PortalPreassignment,
)


class PreassignmentAlreadyConvertedError(Exception):
    """Raised when a plain create would silently reset a CONVERTED row."""


def list_preassignments(db: Session) -> list[PortalPreassignment]:
    return db.query(PortalPreassignment).order_by(PortalPreassignment.created_at.desc()).all()


def create_preassignment(
    db: Session,
    *,
    email: str,
    intended_role: str,
    client_id_hint: uuid.UUID | None,
    mode: str = MODE_ADD,
    source: str = SOURCE_ADMIN,
    reopen: bool = False,
) -> PortalPreassignment:
    normalized = email.strip().lower()
    existing = db.query(PortalPreassignment).filter(PortalPreassignment.email_normalized == normalized).first()
    if existing:
        if existing.status == STATUS_CONVERTED and not reopen:
            # A converted intent has already taken effect. Silently
            # flipping it back to PENDING would let it re-activate on the
            # next login - an admin must explicitly reopen it.
            raise PreassignmentAlreadyConvertedError(
                "A converted pre-assignment already exists for this email; reopen it explicitly to reissue."
            )
        existing.intended_role = intended_role
        existing.client_id_hint = str(client_id_hint) if client_id_hint else None
        existing.status = STATUS_PENDING
        existing.mode = mode
        existing.source = source
        existing.converted_at = None
        existing.converted_user_id = None
        db.commit()
        db.refresh(existing)
        return existing

    row = PortalPreassignment(
        email=email,
        email_normalized=normalized,
        intended_role=intended_role,
        client_id_hint=str(client_id_hint) if client_id_hint else None,
        status=STATUS_PENDING,
        mode=mode,
        source=source,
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
    if status == STATUS_PENDING:
        # Reopen: clear conversion provenance so a fresh conversion is
        # recorded next time.
        row.converted_at = None
        row.converted_user_id = None
    db.commit()
    db.refresh(row)
    return row
