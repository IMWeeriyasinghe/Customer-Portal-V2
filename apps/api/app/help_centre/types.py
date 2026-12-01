"""
Typed shape of the Help Centre catalogue. Pure data, no DB access, no HTML.

One article is the single source for the Help Centre page, documentation
search, the Portal Assistant's answer and contextual help. Audience rules sit
on the article AND on individual blocks, so a view-only reader never receives
manage-only instructions. Filtering always happens before indexing.
"""
from dataclasses import dataclass, field
from typing import Literal

from app.services.content_applicability import Applicability

BlockKind = Literal[
    "text", "steps", "controls", "statuses", "note", "warning", "faq", "troubleshooting", "figure", "diagram"
]
Intent = Literal["how_to", "explain", "troubleshoot", "navigate"]


@dataclass(frozen=True)
class Control:
    """One meaningful control. Optional fields are omitted only when they do not apply."""

    name: str
    what: str
    when: str = ""
    who: str = ""
    required: str = ""
    optional: str = ""
    confirmation: str = ""
    changes_data: str = ""
    integration: str = ""
    notifies: str = ""
    reversible: str = ""
    restrictions: str = ""
    success: str = ""
    failure: str = ""


@dataclass(frozen=True)
class Entry:
    """A term with its explanation: a status, a question and answer, or a problem and fix."""

    term: str
    detail: str


@dataclass(frozen=True)
class Block:
    # Unique within the article and stable: used as the page anchor.
    id: str
    kind: BlockKind
    heading: str = ""
    paragraphs: tuple[str, ...] = ()
    steps: tuple[str, ...] = ()
    controls: tuple[Control, ...] = ()
    entries: tuple[Entry, ...] = ()
    # Screenshot id from the manifest (kind="figure"). A figure's audience is
    # its block's audience - the image has no separate rule to drift.
    figure_id: str = ""
    # Ordered stages for kind="diagram", rendered as an accessible flow.
    stages: tuple[str, ...] = ()
    applies: Applicability = field(default_factory=Applicability)


@dataclass(frozen=True)
class Feature:
    """A navigable feature. `href` is always a fixed in-portal path, never built from input."""

    id: str
    name: str
    description: str
    module: str
    href: str
    applies: Applicability = field(default_factory=Applicability)
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Article:
    # Stable forever: used by links, What's New, tours and /help?section=.
    id: str
    title: str
    summary: str
    category: str
    # Concise text the Portal Assistant opens with.
    answer: str
    blocks: tuple[Block, ...]
    feature_ids: tuple[str, ...] = ()
    applies: Applicability = field(default_factory=Applicability)
    keywords: tuple[str, ...] = ()
    synonyms: tuple[str, ...] = ()
    questions: tuple[str, ...] = ()
    # Other ways people ask for this guide. Used for matching only, never shown.
    examples: tuple[str, ...] = ()
    # Words that show a question belongs to a similar guide instead. They only lower this guide's score.
    avoid: tuple[str, ...] = ()
    intents: tuple[Intent, ...] = ("how_to",)
    related: tuple[str, ...] = ()
    tour_ids: tuple[str, ...] = ()
    introduced_in: str = ""
    popular: bool = False
    workflow: bool = False
    # Lower sorts first inside its category and breaks relevance ties.
    order: int = 100
