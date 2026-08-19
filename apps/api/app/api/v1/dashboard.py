import uuid

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.announcement import DISPLAY_AREA_HERO, DISPLAY_AREA_NEWS, PortalAnnouncement
from app.models.user import User
from app.repositories.announcements import list_active_announcements
from app.schemas.dashboard import AnnouncementOut, DashboardOut
from app.services.content_storage import resolve_stored_media_path
from app.services.image_sniff import sniff_image_content_type

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _to_out(row) -> AnnouncementOut:
    return AnnouncementOut(
        id=row.id,
        title=row.title,
        subtitle=row.subtitle,
        cta_label=row.cta_label,
        cta_url=row.cta_url,
        image_url=row.image_url,
        alt_text=row.alt_text,
        display_area=row.display_area,
        published_at=row.start_date or row.created_at,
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


@router.get("/media/{filename}")
def read_announcement_media(
    filename: str,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> Response:
    """
    Serves a locally-stored announcement image (app/services/
    content_storage.py). Same audience as the Dashboard content itself -
    any authenticated portal user, not admin-only - since this is
    portal-wide editorial content, not per-client data. Never an
    unrestricted static mount: every request goes through
    authentication and the same path-traversal-safe resolution the admin
    upload/delete paths use.
    """
    path = resolve_stored_media_path(filename, settings=settings)
    if path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    body = path.read_bytes()
    content_type = sniff_image_content_type(body) or "application/octet-stream"
    return Response(
        content=body,
        media_type=content_type,
        headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"},
    )


@router.get("/announcements/{announcement_id}/attachment")
def read_announcement_attachment(
    announcement_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    """
    Authenticated attachment download - same audience as the rest of the
    Dashboard content (any authenticated user, not admin-only). A plain
    <a href> to this URL would have the exact same missing-bearer-token
    problem as an unauthenticated <img src>, so the frontend fetches this
    as a blob with auth headers and triggers the download itself; this
    endpoint's job is just to serve the bytes safely, with the real
    original filename (stored on the announcement row, never trusted from
    the request) in Content-Disposition.
    """
    announcement = db.query(PortalAnnouncement).filter(PortalAnnouncement.id == announcement_id).first()
    if not announcement or not announcement.attachment_url:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No attachment available")

    filename = announcement.attachment_url.rsplit("/", 1)[-1]
    path = resolve_stored_media_path(filename, settings=settings)
    if path is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

    body = path.read_bytes()
    display_name = announcement.attachment_name or "attachment.pdf"
    return Response(
        content=body,
        media_type=announcement.attachment_mime or "application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{display_name}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=3600",
        },
    )
