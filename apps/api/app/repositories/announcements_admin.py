import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.models.announcement import PortalAnnouncement


def list_all_announcements(db: Session) -> list[PortalAnnouncement]:
    """Admin view: every announcement regardless of active/date-window status (unlike the public dashboard)."""
    return (
        db.query(PortalAnnouncement)
        .order_by(PortalAnnouncement.display_area, PortalAnnouncement.sort_order)
        .all()
    )


def get_announcement(db: Session, *, announcement_id: uuid.UUID) -> PortalAnnouncement | None:
    return db.query(PortalAnnouncement).filter(PortalAnnouncement.id == announcement_id).first()


def create_announcement(db: Session, *, created_by_user_id: uuid.UUID, **fields: Any) -> PortalAnnouncement:
    row = PortalAnnouncement(created_by_user_id=created_by_user_id, **fields)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def update_announcement(db: Session, *, announcement_id: uuid.UUID, **fields: Any) -> PortalAnnouncement | None:
    row = db.query(PortalAnnouncement).filter(PortalAnnouncement.id == announcement_id).first()
    if not row:
        return None
    for key, value in fields.items():
        if value is not None:
            setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return row


def delete_announcement(db: Session, *, announcement_id: uuid.UUID) -> bool:
    row = db.query(PortalAnnouncement).filter(PortalAnnouncement.id == announcement_id).first()
    if not row:
        return False
    db.delete(row)
    db.commit()
    return True
