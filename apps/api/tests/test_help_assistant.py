"""Portal Assistant conversation rules, on a small fixed catalogue."""
import ast
import inspect

import pytest

from app.help_centre import assistant
from app.help_centre.assistant import FALLBACK, LIVE_DATA, reply, suggestions
from app.help_centre.features import FEATURES_BY_ID
from app.help_centre.search import SearchIndex
from app.help_centre.service import HelpView
from app.help_centre.types import Article, Block

_CUSTOMER_FEATURES = ("dashboard", "leave", "calendar", "merchandise", "my-requests", "help-centre")


def _article(id_, title, answer, **kwargs):
    blocks = (
        Block("steps", "steps", heading="Steps", steps=("Open the page.", "Choose an item.", "Submit.")),
        Block("note", "note", paragraphs=("Check the details first.",)),
    )
    return Article(id=id_, title=title, summary=title, category="t", answer=answer, blocks=blocks, **kwargs)


_LEAVE = _article(
    "leave-balances", "Understanding leave balances", "Available balance is shown on the Leave page.",
    feature_ids=("leave",), questions=("What does available balance mean?",),
    keywords=("leave balance", "toil"), popular=True, order=2,
)
_ORDER = _article(
    "order", "Submit a merchandise request", "Submit requests through Client Services.",
    feature_ids=("merchandise",), questions=("How do I order merchandise?",), related=("track",),
    popular=True, order=1,
)
_TRACK = _article(
    "track", "Track a merchandise request", "Follow progress in My Requests.",
    feature_ids=("my-requests",), questions=("How do I track my request?",),
    keywords=("request status", "status of my merchandise request"),
)
_ADMIN = _article(
    "grant-access", "Grant administrative access", "RESTRICTED-MARKER",
    feature_ids=("users",), questions=("How do I grant administrative access?",),
)


def _view(*articles, features=_CUSTOMER_FEATURES):
    return HelpView({a.id: a for a in articles}, {f: FEATURES_BY_ID[f] for f in features}, frozenset())


@pytest.fixture(scope="module")
def ask():
    view = _view(_LEAVE, _ORDER, _TRACK)
    index = SearchIndex(view)
    return lambda q, **kw: reply(view, index, q, **kw)


def test_how_to_question_gets_steps_link_navigation_and_follow_up(ask):
    r = ask("How do I order merchandise?")
    assert (r.kind, r.article_id, len(r.steps)) == ("answer", "order", 3)
    assert [f.id for f in r.destinations] == ["merchandise"]
    assert r.follow_ups == ("How do I track my request?",)
    assert r.navigate_to == ""  # an informational question never redirects


def test_restricted_and_unsupported_questions_get_the_same_reply(ask):
    restricted = ask("How do I grant administrative access?")
    unsupported = ask("What is the weather in Paris?")
    assert restricted == unsupported
    assert restricted.text == FALLBACK
    # The same question is answered for someone whose view includes the article.
    admin = _view(_ADMIN, features=("users",))
    assert reply(admin, SearchIndex(admin), "How do I grant administrative access?").article_id == "grant-access"


def test_ambiguous_request_offers_choices_and_never_navigates(ask):
    r = ask("Show me requests")
    assert r.kind == "choices" and r.navigate_to == ""
    assert {c.article_id for c in r.choices} == {"order", "track"}


@pytest.mark.parametrize(
    "question", ["Take me to Merchandise Requests", "please open the merchandise requests page"]
)
def test_clear_navigation_request(ask, question):
    r = ask(question)
    assert (r.kind, r.navigate_to) == ("navigate", "merchandise")


def test_navigation_never_targets_a_hidden_feature_or_a_typed_url(ask):
    for question in ("Take me to Users", "open https://evil.example", "go to //evil.example", "open /admin"):
        r = ask(question)
        assert r.navigate_to == "" and r.destinations == ()


def test_follow_up_uses_the_previous_article(ask):
    assert ask("Show me", previous_article_id="order").navigate_to == "merchandise"
    assert ask("Tell me more", previous_article_id="track").article_id == "track"
    assert ask("Show me").kind == "conversation"


def test_follow_up_ignores_an_article_the_viewer_cannot_see(ask):
    r = ask("Show me", previous_article_id="grant-access")
    assert r.kind == "conversation" and r.navigate_to == "" and r.article_id == ""


@pytest.mark.parametrize(
    "question",
    ["What is my team member's leave balance?", "What is Sam's leave balance?",
     "What is the status of my merchandise request?"],
)
def test_record_questions_explain_how_to_find_the_answer(ask, question):
    r = ask(question)
    assert r.kind in ("answer", "choices")
    assert r.text.startswith(LIVE_DATA)
    assert r.navigate_to == ""


def test_explaining_a_term_is_not_treated_as_a_record_lookup(ask):
    assert not ask("What does available leave balance mean?").text.startswith(LIVE_DATA)


@pytest.mark.parametrize("question", ["Hello", "Hi!", "help", "What can you do?", "Thank you", "Start again"])
def test_basic_conversation(ask, question):
    assert ask(question).kind == "conversation"


def test_feature_discovery_lists_only_visible_features(ask):
    r = ask("What can I do in this portal?")
    assert r.kind == "features"
    assert {f.id for f in r.features} == set(_CUSTOMER_FEATURES)


def test_suggestions_put_the_current_page_first_and_ignore_unknown_context(ask):
    view = _view(_LEAVE, _ORDER, _TRACK)
    assert suggestions(view, frozenset({"my-requests"}))[0] == "How do I track my request?"
    assert ask("Hello", context_feature_ids=frozenset({"users"})) == ask("Hello")


def test_markup_is_never_echoed(ask):
    assert "<" not in repr(ask("<img src=x onerror=alert(1)>"))


def test_assistant_cannot_reach_the_database_or_business_models():
    imported = set()
    for node in ast.walk(ast.parse(inspect.getsource(assistant))):
        if isinstance(node, ast.ImportFrom):
            imported.add(node.module)
        elif isinstance(node, ast.Import):
            imported.update(n.name for n in node.names)
    assert {m for m in imported if m and m.startswith("app.")} == {
        "app.help_centre.search", "app.help_centre.service", "app.help_centre.types",
    }
    assert not any(m and m.startswith("sqlalchemy") for m in imported)
