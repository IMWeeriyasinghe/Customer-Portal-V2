"""
Independent question set for search and the Portal Assistant.

verification.txt was locked before it was scored and has never been used for
tuning. The release target is 95% correct top answers. THE MEASURED RESULT IS
89.6% (215 of 240), SO THE TARGET IS NOT MET. MEASURED_FLOOR only stops the
result getting worse: it is not the acceptance target. See docs/help/AUTHORING.md.
"""
from pathlib import Path

import pytest

from app.help_centre.assistant import reply
from app.help_centre.catalogue import ARTICLES
from app.help_centre.features import FEATURES_BY_ID
from app.help_centre.search import AMBIGUOUS_SCORE, SearchIndex, normalise, tokenise
from app.help_centre.service import HelpView

_DIR = Path(__file__).parent / "help_questions"
MEASURED_FLOOR = 215


def _lines(name: str) -> list[str]:
    text = (_DIR / name).read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def _supported() -> list[tuple[list[str], str]]:
    out = []
    for line in _lines("verification.txt"):
        ids, *questions = (part.strip() for part in line.split("|"))
        out += [(ids.split(","), q) for q in questions]
    return out


@pytest.fixture(scope="module")
def ask():
    view = HelpView({a.id: a for a in ARTICLES}, dict(FEATURES_BY_ID), frozenset())
    index = SearchIndex(view)
    return lambda question: reply(view, index, question)


def _top(r) -> str:
    return r.article_id or (r.choices[0].article_id if r.kind == "choices" else "")


def _correct(r, accepted: list[str]) -> bool:
    if r.kind == "navigate":  # it opened the page this guide is about
        feature_ids = next(a for a in ARTICLES if a.id == accepted[0]).feature_ids
        return r.navigate_to in feature_ids
    return _top(r) in accepted


def test_the_set_covers_every_guide_at_least_three_times():
    ids = [accepted[0] for accepted, _q in _supported()]
    assert {a.id for a in ARTICLES} == set(ids)
    assert len(ids) >= 240 and all(ids.count(i) >= 3 for i in set(ids))


def test_verification_questions_are_not_in_any_guide():
    written = {
        " ".join(tokenise(p))
        for a in ARTICLES
        for p in (a.title, *a.questions, *a.examples, *a.keywords, *a.synonyms)
    }
    copied = [q for _ids, q in _supported() if " ".join(tokenise(q)) in written]
    assert copied == []
    tuning = {normalise(q) for q in _lines("tuning_unsupported.txt")}
    assert [q for q in _lines("verification_unsupported.txt") if normalise(q) in tuning] == []


def test_accuracy_does_not_fall_below_the_measured_result(ask):
    correct = sum(_correct(ask(q), accepted) for accepted, q in _supported())
    assert correct >= MEASURED_FLOOR


@pytest.mark.parametrize("name", ["verification_unsupported.txt", "tuning_unsupported.txt"])
def test_unsupported_questions_never_get_a_confident_answer(ask, name):
    assert [q for q in _lines(name) if ask(q).kind in ("answer", "navigate")] == []


def test_the_same_question_always_gets_the_same_reply(ask):
    assert all(ask(q) == ask(q) for _ids, q in _supported()[::10])


def test_choices_are_never_an_empty_list():
    # The assistant drops choices that score below 0.3.
    assert AMBIGUOUS_SCORE > 0.3
