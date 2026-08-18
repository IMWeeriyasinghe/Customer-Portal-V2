import uuid

from pydantic import BaseModel


class AnnouncementOut(BaseModel):
    id: uuid.UUID
    title: str
    subtitle: str
    cta_label: str
    cta_url: str
    image_url: str
    display_area: str


class DashboardOut(BaseModel):
    hero: list[AnnouncementOut]
    news: list[AnnouncementOut]
