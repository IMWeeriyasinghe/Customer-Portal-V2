"""Help Centre and Portal Assistant API shapes. Typed content only - never HTML."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.help_centre.search import MAX_QUERY_CHARS

_Id = Annotated[str, StringConstraints(max_length=80, pattern=r"^[a-z0-9.-]*$")]
_Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUERY_CHARS)]


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HelpFeatureOut(_Out):
    id: str
    name: str
    description: str
    module: str
    href: str


class HelpLinkOut(_Out):
    id: str
    title: str
    summary: str


class HelpNavArticleOut(HelpLinkOut):
    popular: bool
    workflow: bool
    introduced_in: str


class HelpCategoryOut(BaseModel):
    id: str
    label: str
    articles: list[HelpNavArticleOut]


class HelpHomeOut(BaseModel):
    access: str
    categories: list[HelpCategoryOut]
    features: list[HelpFeatureOut]


class HelpControlOut(_Out):
    name: str
    what: str
    when: str
    who: str
    required: str
    optional: str
    confirmation: str
    changes_data: str
    integration: str
    notifies: str
    reversible: str
    restrictions: str
    success: str
    failure: str


class HelpEntryOut(_Out):
    term: str
    detail: str


class HelpCalloutOut(_Out):
    number: int
    label: str
    x: float
    y: float
    width: float
    height: float


class HelpFigureOut(_Out):
    id: str
    alt: str
    caption: str
    width: int
    height: int
    callouts: list[HelpCalloutOut]


class HelpBlockOut(_Out):
    id: str
    kind: str
    heading: str
    paragraphs: list[str]
    steps: list[str]
    controls: list[HelpControlOut]
    entries: list[HelpEntryOut]
    figure: HelpFigureOut | None = None
    stages: list[str]


class HelpArticleOut(BaseModel):
    access: str
    id: str
    title: str
    summary: str
    category: str
    category_label: str
    blocks: list[HelpBlockOut]
    destinations: list[HelpFeatureOut]
    related: list[HelpLinkOut]
    previous: HelpLinkOut | None
    next: HelpLinkOut | None
    introduced_in: str
    tour_ids: list[str]


class HelpSearchIn(BaseModel):
    query: _Query


class HelpSearchResultOut(BaseModel):
    article_id: str
    title: str
    category_label: str
    block_id: str
    snippet: str
    destinations: list[HelpFeatureOut]


class HelpSearchOut(BaseModel):
    access: str
    results: list[HelpSearchResultOut]


class AssistantIn(BaseModel):
    query: _Query
    # Untrusted hints: resolved against the caller's own authorized view.
    context_feature_ids: list[_Id] = Field(default_factory=list, max_length=5)
    previous_article_id: _Id = ""


class AssistantSuggestIn(BaseModel):
    context_feature_ids: list[_Id] = Field(default_factory=list, max_length=5)


class AssistantSuggestOut(BaseModel):
    access: str
    welcome: str
    suggestions: list[str]


class AssistantChoiceOut(_Out):
    article_id: str
    title: str
    summary: str


class AssistantOut(BaseModel):
    access: str
    kind: str
    text: str
    article_id: str
    article_title: str
    block_id: str
    steps: list[str]
    notes: list[str]
    figure: HelpFigureOut | None
    destinations: list[HelpFeatureOut]
    choices: list[AssistantChoiceOut]
    features: list[HelpFeatureOut]
    follow_ups: list[str]
    tour_ids: list[str]
    navigate_to: str


class HelpDestinationOut(BaseModel):
    access: str
    id: str
    href: str


class HelpTourStepOut(_Out):
    id: str
    target: str
    heading: str
    body: str
    route: str
    placement: str
    article_id: str


class HelpTourOut(BaseModel):
    tour_id: str
    title: str
    type: str
    category: str
    listed: bool
    steps: list[HelpTourStepOut]


class HelpToursOut(BaseModel):
    access: str
    tours: list[HelpTourOut]
