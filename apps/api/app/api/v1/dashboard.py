from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.announcement import DISPLAY_AREA_HERO, DISPLAY_AREA_NEWS
from app.models.user import User
from app.repositories.announcements import list_active_announcements
from app.schemas.dashboard import AnnouncementOut, DashboardOut

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _to_out(row) -> AnnouncementOut:
    return AnnouncementOut(
        id=row.id,
        title=row.title,
        subtitle=row.subtitle,
        cta_label=row.cta_label,
        cta_url=row.cta_url,
        image_url=row.image_url,
        display_area=row.display_area,
    )


@router.get("", response_model=DashboardOut)
def read_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardOut:
    """
    Announcements are visible to every authenticated user regardless of
    client scope (FLOW.md's legacy Dashboard behavior — the hero/news feed
    is portal-wide editorial content, not per-client data), matching the
    legacy Dashboard's ds_portalannouncement behavior (docs/UI_PARITY.md).
    """
    hero = [_to_out(r) for r in list_active_announcements(db, display_area=DISPLAY_AREA_HERO)]
    news = [_to_out(r) for r in list_active_announcements(db, display_area=DISPLAY_AREA_NEWS)]
    return DashboardOut(hero=hero, news=news)
