"""
Portal Assistant: a deterministic conversation over one viewer's HelpView.

It only selects and assembles approved article content. It receives no DB
session and imports no business models, so it cannot read or change employee,
leave, request, document or audit records. Nothing typed is stored or logged.
"""
import re
from dataclasses import dataclass
from typing import Literal

from app.help_centre.search import MAX_QUERY_CHARS, Hit, SearchIndex, classify, normalise
from app.help_centre.service import HelpView
from app.help_centre.types import Article, Feature

ReplyKind = Literal["answer", "choices", "features", "navigate", "fallback", "conversation"]

MAX_CHOICES = 4
MAX_STEPS = 6
MAX_FOLLOW_UPS = 3

WELCOME = (
    "Hi! I'm your Customer Portal Assistant. I can help you find features, understand how the portal works "
    "and guide you through common tasks."
)
CAPABILITIES = (
    "I can explain portal features, show you the steps for common tasks and take you to the right page. "
    "My answers come from the Customer Portal User Guide. I can't look up records or make changes for you."
)
# One message for unsupported AND restricted questions, so it reveals nothing.
FALLBACK = (
    "I couldn't find guidance that matches your question. I can only help with Customer Portal features "
    "available to you. Try the name of a feature or task, or browse the Help Centre."
)
LIVE_DATA = "I can't look up individual records, but here is how to find that information yourself."

_GREETINGS = frozenset(
    {"hi", "hello", "hey", "hiya", "good morning", "good afternoon", "good evening", "hi there"}
)
_THANKS = frozenset({"thanks", "thank you", "thank you very much", "many thanks", "cheers", "great thanks"})
_RESTART = frozenset({"start again", "start over", "restart", "reset", "clear", "new conversation"})
_HELP = frozenset({"help", "help me", "i need help", "can you help", "can you help me"})
_CAPABILITIES = frozenset({"what can you do", "who are you", "what are you", "how can you help", "what do you do"})
_LIST_FEATURES = frozenset(
    {
        "show me available features", "available features", "list features", "what can i do",
        "what can i do here", "what can i do in this portal", "what can i do in the portal",
        "what features are available to me", "what features are available", "what can i access",
        "what features can i use",
    }
)
_FOLLOW_UP_OPEN = frozenset({"show me", "open that page", "open it", "open that", "take me there", "go there"})
_FOLLOW_UP_MORE = frozenset(
    {
        "tell me more", "more", "show the guide", "show me the guide", "show me the steps", "show the steps",
        "how do i get there", "what are the steps", "explain more",
    }
)
_NAVIGATE = re.compile(
    r"^(?:please )?(?:can you |could you )?(?:please )?"
    r"(?:take me to|go to|open|navigate to|bring me to)(?: the| my)? (?P<target>.+?)(?: page| tab| screen)?$"
)
# A question about somebody's actual record rather than about a feature.
_LIVE_DATA = re.compile(
    r"\b(?:what is|whats|what are|how much|how many|check|tell me|give me|show me|get)\b.*"
    r"\b(?:my|his|her|their|team members?|employees?|[a-z]{2,}s)\b.*"
    r"\b(?:balances?|status|toil|leave|orders?|requests?)\b"
)
_LIVE_DATA_OWNER = re.compile(r"\b(?:my|his|her|their|team members?|employees?)\b|['\u2019]s\b", re.IGNORECASE)
# Asking what a term means, or how to do something, is never a record lookup.
_EXPLAINS = re.compile(r"\b(?:mean|means|meaning|explain|difference|how do|how can|how to|where)\b")


@dataclass(frozen=True)
class Choice:
    article_id: str
    title: str
    summary: str


@dataclass(frozen=True)
class Reply:
    kind: ReplyKind
    text: str
    article_id: str = ""
    article_title: str = ""
    block_id: str = ""
    steps: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    figure_id: str = ""
    destinations: tuple[Feature, ...] = ()
    choices: tuple[Choice, ...] = ()
    features: tuple[Feature, ...] = ()
    follow_ups: tuple[str, ...] = ()
    tour_ids: tuple[str, ...] = ()
    # Only for "navigate": the browser rechecks this id before moving.
    navigate_to: str = ""


def _popular(view: HelpView) -> list[Article]:
    return sorted((a for a in view.articles.values() if a.popular), key=lambda a: (a.order, a.id))


def suggestions(view: HelpView, context_feature_ids: frozenset[str] = frozenset()) -> tuple[str, ...]:
    """Page-relevant questions first, then popular ones - only from visible articles."""
    on_page = sorted(
        (a for a in view.articles.values() if context_feature_ids.intersection(a.feature_ids)),
        key=lambda a: (a.order, a.id),
    )
    out: list[str] = []
    for article in (*on_page, *_popular(view)):
        if article.questions and article.questions[0] not in out:
            out.append(article.questions[0])
    return tuple(out[:MAX_CHOICES])


def _choice(article: Article) -> Choice:
    return Choice(article.id, article.title, article.summary)


def _answer(
    view: HelpView, article: Article, *, lead: str = "", block_id: str = "", tell_more: bool = False
) -> Reply:
    steps: tuple[str, ...] = next((b.steps for b in article.blocks if b.kind == "steps" and b.steps), ())
    notes = tuple(p for b in article.blocks if b.kind in ("note", "warning") for p in b.paragraphs)
    figure = next((b.figure_id for b in article.blocks if b.figure_id), "")
    follow_ups = tuple(
        view.articles[r].questions[0] for r in article.related if view.articles[r].questions
    )[:MAX_FOLLOW_UPS]
    return Reply(
        kind="answer",
        text=f"{lead} {article.answer}".strip(),
        article_id=article.id,
        article_title=article.title,
        block_id=block_id,
        steps=steps if tell_more else steps[:MAX_STEPS],
        notes=notes if tell_more else notes[:1],
        figure_id=figure,
        destinations=tuple(view.features[f] for f in article.feature_ids),
        follow_ups=follow_ups,
        tour_ids=article.tour_ids,
    )


def _choices(view: HelpView, hits: list[Hit], text: str) -> Reply:
    articles = [view.articles[h.article_id] for h in hits[:MAX_CHOICES]]
    return Reply(kind="choices", text=text, choices=tuple(_choice(a) for a in articles))


def _fallback(view: HelpView) -> Reply:
    return Reply(
        kind="fallback",
        text=FALLBACK,
        choices=tuple(_choice(a) for a in _popular(view)[:MAX_CHOICES]),
    )


def _features_named(view: HelpView, target: str) -> list[Feature]:
    wanted = normalise(target)
    exact = [
        f for f in view.features.values() if wanted in {normalise(f.name), *(normalise(a) for a in f.aliases)}
    ]
    # "Merchandise Requests" names the customer page and its Management
    # counterpart: an exact NAME wins over an alias, otherwise the user picks.
    by_name = [f for f in exact if normalise(f.name) == wanted]
    return by_name or exact


def _navigate(view: HelpView, target: str) -> Reply | None:
    matches = _features_named(view, target)
    if len(matches) == 1:
        feature = matches[0]
        return Reply(
            kind="navigate",
            text=f"Opening {feature.name}.",
            destinations=(feature,),
            navigate_to=feature.id,
        )
    if matches:
        return Reply(
            kind="features", text="Which one would you like to open?", features=tuple(matches[:MAX_CHOICES])
        )
    return None


def _follow_up(view: HelpView, text: str, previous: Article | None) -> Reply | None:
    if text not in _FOLLOW_UP_OPEN and text not in _FOLLOW_UP_MORE:
        return None
    if previous is None:
        return Reply(
            kind="conversation",
            text="Which feature or task would you like to see?",
            follow_ups=suggestions(view),
        )
    if text in _FOLLOW_UP_OPEN:
        destinations = tuple(view.features[f] for f in previous.feature_ids)
        if len(destinations) == 1:
            return Reply(
                kind="navigate",
                text=f"Opening {destinations[0].name}.",
                article_id=previous.id,
                article_title=previous.title,
                destinations=destinations,
                navigate_to=destinations[0].id,
            )
    return _answer(view, previous, tell_more=True)


def reply(
    view: HelpView,
    index: SearchIndex,
    question: str,
    *,
    context_feature_ids: frozenset[str] = frozenset(),
    previous_article_id: str = "",
) -> Reply:
    """
    `context_feature_ids` and `previous_article_id` come from the browser and
    are untrusted: both are resolved against this viewer's own HelpView.
    """
    question = question[:MAX_QUERY_CHARS]
    text = normalise(question)
    context = frozenset(f for f in context_feature_ids if f in view.features)
    previous = view.articles.get(previous_article_id)

    if not text:
        return _fallback(view)
    if text in _GREETINGS:
        return Reply(kind="conversation", text=WELCOME, follow_ups=suggestions(view, context))
    if text in _THANKS:
        return Reply(kind="conversation", text="You're welcome! Is there anything else you'd like to know?")
    if text in _RESTART:
        return Reply(
            kind="conversation", text="Let's start again. What would you like to know?",
            follow_ups=suggestions(view, context),
        )
    if text in _HELP or text in _CAPABILITIES:
        return Reply(kind="conversation", text=CAPABILITIES, follow_ups=suggestions(view, context))
    if text in _LIST_FEATURES:
        return Reply(
            kind="features",
            text="Here are the features available to you.",
            features=tuple(view.features.values()),
        )
    follow_up = _follow_up(view, text, previous)
    if follow_up is not None:
        return follow_up

    navigation = _NAVIGATE.match(text)
    if navigation:
        moved = _navigate(view, navigation["target"])
        if moved is not None:
            return moved

    hits = index.search(question, context_feature_ids=context)
    confidence = classify(hits)
    if confidence == "low":
        return _fallback(view)

    wants_record = bool(
        _LIVE_DATA.search(text) and _LIVE_DATA_OWNER.search(question) and not _EXPLAINS.search(text)
    )
    if confidence == "high":
        top = hits[0]
        return _answer(
            view, view.articles[top.article_id], lead=LIVE_DATA if wants_record else "", block_id=top.block_id
        )
    # Close matches only; a distant third topic is noise, not a choice.
    close = [h for h in hits if h.score >= max(hits[0].score * 0.7, 0.3)]
    return _choices(
        view, close, LIVE_DATA if wants_record else "I found a few topics that might help. Which one do you mean?"
    )
