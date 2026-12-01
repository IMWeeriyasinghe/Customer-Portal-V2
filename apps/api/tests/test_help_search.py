"""Help Centre search engine: matching, confidence and determinism, on a small fixed catalogue."""
import pytest

from app.help_centre.features import FEATURES, FEATURES_BY_ID
from app.help_centre.search import (
    AMBIGUOUS_SCORE,
    HIGH_SCORE,
    MAX_QUERY_CHARS,
    SearchIndex,
    classify,
    within_edits,
)
from app.help_centre.service import HelpView
from app.help_centre.types import Article, Block


def _article(id_, title, body, *, questions=(), keywords=(), features=()):
    return Article(
        id=id_,
        title=title,
        summary=title,
        category="test",
        answer=body,
        blocks=(Block("body", "text", paragraphs=(body,)),),
        feature_ids=features,
        questions=questions,
        keywords=keywords,
    )


@pytest.fixture(scope="module")
def index() -> SearchIndex:
    articles = (
        _article(
            "leave-balances", "Understanding leave balances",
            "Accrued, taken, scheduled, current and available balance.",
            questions=("What does available balance mean?",), keywords=("toil", "leave balance"),
            features=("leave",),
        ),
        _article(
            "order", "Submit a merchandise request", "Choose an item and submit.",
            questions=("How do I order merchandise?",), keywords=("gift hamper", "gift voucher"),
            features=("merchandise",),
        ),
        _article(
            "track", "Track a merchandise request", "See the status in My Requests.",
            questions=("Where are my orders?",), keywords=("request status",), features=("my-requests",),
        ),
        _article(
            "calendar", "Using the calendar", "Public holidays by month.",
            keywords=("public holiday",), features=("calendar",),
        ),
    )
    return SearchIndex(HelpView({a.id: a for a in articles}, FEATURES_BY_ID, frozenset()))


def test_feature_ids_are_unique_and_destinations_are_fixed_portal_paths():
    assert len({f.id for f in FEATURES}) == len(FEATURES)
    for feature in FEATURES:
        assert feature.href.startswith("/") and not feature.href.startswith("//")
        assert "@" not in feature.href


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("How do I order merchandise?", "order"),
        ("hey could you please tell me how to order some merchandise", "order"),
        ("what does available leave balance mean", "leave-balances"),
        ("TOIL", "leave-balances"),
        ("public holidays", "calendar"),
        ("where are my orders", "track"),
    ],
)
def test_supported_questions_are_answered_with_high_confidence(index, query, expected):
    hits = index.search(query)
    assert hits[0].article_id == expected
    assert classify(hits) == "high"


def test_one_synonym_ranks_the_right_guide_first_without_claiming_certainty(index):
    hits = index.search("PTO")
    assert hits[0].article_id == "leave-balances"
    assert classify(hits) == "ambiguous"


@pytest.mark.parametrize("query", ["leeve balnce", "calender"])
def test_typos_find_the_article_but_are_never_high_confidence_alone(index, query):
    hits = index.search(query)
    assert hits[0].exactness == 0
    assert AMBIGUOUS_SCORE <= hits[0].score < HIGH_SCORE
    assert classify(hits) == "ambiguous"


def test_an_ambiguous_question_offers_both_topics(index):
    hits = index.search("show me requests")
    assert classify(hits) == "ambiguous"
    assert {h.article_id for h in hits[:2]} == {"order", "track"}


@pytest.mark.parametrize(
    "query",
    ["what is the weather in Paris", "", "   ", "???", "<script>alert(1)</script>", "write me a poem about cats"],
)
def test_unsupported_input_is_low_confidence(index, query):
    assert classify(index.search(query)) == "low"


def test_context_only_boosts_results_that_already_match(index):
    context = frozenset({"my-requests"})
    assert index.search("requests", context_feature_ids=context)[0].article_id == "track"
    assert index.search("what is the weather in Paris", context_feature_ids=context) == []
    # ...and never lifts a typo-only match into high confidence.
    typo = index.search("calender", context_feature_ids=frozenset({"calendar"}))
    assert typo[0].score < HIGH_SCORE


def test_results_are_deterministic_and_long_input_is_bounded(index):
    assert index.search("merchandise request") == index.search("merchandise request")
    long_query = "merchandise " * 5000
    assert index.search(long_query) == index.search(long_query[:MAX_QUERY_CHARS])


@pytest.mark.parametrize(
    ("a", "b", "limit", "expected"),
    [
        ("leave", "leaev", 1, True),
        ("balance", "balnce", 1, True),
        ("leave", "leave", 0, True),
        ("leave", "lease", 0, False),
        ("merchandise", "merchnadize", 2, True),
        ("team", "leave", 1, False),
    ],
)
def test_bounded_edit_distance(a, b, limit, expected):
    assert within_edits(a, b, limit) is expected
