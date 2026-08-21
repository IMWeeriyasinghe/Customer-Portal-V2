from datetime import UTC, date, datetime

from sqlalchemy import or_, true
from sqlalchemy.orm import Session

from app.models.announcement import PortalAnnouncement


def list_active_announcements(db: Session, *, display_area: str | None = None, today: date | None = None):
    today = today or datetime.now(UTC).date()
    query = db.query(PortalAnnouncement).filter(
        PortalAnnouncement.is_active == true(),
        or_(PortalAnnouncement.start_date.is_(None), PortalAnnouncement.start_date <= today),
        or_(PortalAnnouncement.end_date.is_(None), PortalAnnouncement.end_date >= today),
    )
    if display_area:
        query = query.filter(PortalAnnouncement.display_area == display_area)
    return query.order_by(PortalAnnouncement.sort_order, PortalAnnouncement.created_at.desc()).all()
