from datetime import date

from pydantic import BaseModel, Field


class WhatsNewFeatureOut(BaseModel):
    # Deliberately no applicability, client ids or permission keys: the
    # response is already filtered, so it never describes who else can see what.
    id: str
    title: str
    description: str
    category: str
    icon: str
    route: str | None = None
    tour_id: str | None = None
    doc_section_id: str | None = None
    is_read: bool
    is_new: bool


class WhatsNewReleaseOut(BaseModel):
    id: str
    version: str
    title: str
    summary: str
    released_on: date | None = None
    features: list[WhatsNewFeatureOut]


class WhatsNewOut(BaseModel):
    releases: list[WhatsNewReleaseOut]
    unread_count: int
    # True during View-As: shown for the previewed identity, nothing can be acknowledged.
    read_only: bool


class WhatsNewAckIn(BaseModel):
    announcement_ids: list[str] = Field(default_factory=list, max_length=200)
    all: bool = False


class WhatsNewAckOut(BaseModel):
    acknowledged: list[str]
    unread_count: int
