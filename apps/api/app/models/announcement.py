import uuid
from datetime import date

from sqlalchemy import Boolean, Date, ForeignKey, Integer, String, Unicode
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

DISPLAY_AREA_HERO = "Hero"
DISPLAY_AREA_NEWS = "News"


class PortalAnnouncement(UUIDPKMixin, TimestampMixin, Base):
    """
    Admin-managed Dashboard hero/news content (FLOW.md §6 revision note —
    added because it backs a real P0 Dashboard capability that the original
    schema draft omitted). Mirrors the legacy ds_portalannouncement fields
    closely enough to preserve the hero-carousel + news-feed UX.
    """

    __tablename__ = "portal_announcements"

    # title/subtitle hold limited inline HTML (bold/italic/underline/strike,
    # links, lists) + emoji - sanitized on write by app/services/html_sanitize.py.
    # Unicode (NVARCHAR on SQL Server) so emoji and non-Latin1 text actually
    # persist; a plain String/VARCHAR silently replaces them with '?'.
    title: Mapped[str] = mapped_column(Unicode(256))
    subtitle: Mapped[str] = mapped_column(Unicode(4000), default="")
    cta_label: Mapped[str] = mapped_column(Unicode(128), default="")
    cta_url: Mapped[str] = mapped_column(String(1024), default="")
    image_url: Mapped[str] = mapped_column(String(1024), default="")
    # Accessible alt text for image_url (required whenever an image is
    # set - WCAG requirement called out explicitly in the Content
    # Management spec). Never derived/guessed; blank when there's no image.
    alt_text: Mapped[str] = mapped_column(Unicode(256), default="")
    display_area: Mapped[str] = mapped_column(String(16), default=DISPLAY_AREA_NEWS)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    # Optional downloadable attachment (PDF only this pass - see
    # app/services/document_sniff.py). 1:1 with the announcement, so
    # plain columns rather than a separate table.
    attachment_url: Mapped[str] = mapped_column(String(1024), default="")
    attachment_name: Mapped[str] = mapped_column(Unicode(256), default="")
    attachment_mime: Mapped[str] = mapped_column(String(64), default="")
