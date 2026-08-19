import uuid
from datetime import date, datetime

from pydantic import BaseModel


class AnnouncementOut(BaseModel):
    id: uuid.UUID
    title: str
    subtitle: str
    cta_label: str
    cta_url: str
    image_url: str
    alt_text: str
    display_area: str
    # For the editorial News & Updates date shown alongside each story
    # (UAT Round 3 §3) - the admin-set start_date when present, else the
    # row's created_at, so every item always has a real, non-fabricated
    # date to display.
    published_at: date | datetime


class DashboardOut(BaseModel):
    hero: list[AnnouncementOut]
    news: list[AnnouncementOut]
