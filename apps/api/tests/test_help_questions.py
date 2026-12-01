"""
Independent question sets for search and the Portal Assistant.

The approved target is 95% correct top answers. Each set was locked before it
was first scored, and neither has been used for tuning:

- Set 4: 215 of 240 (89.6%) when first scored, now 224 (93.3%). BELOW TARGET.
- Set 5: 172 of 180 (95.6%), scored once, after the matcher was final.

The target is shown for each set. Set 4 is a strict expected failure, so its
gap stays visible, and the suite fails if it reaches 95% without this being
updated. FLOORS only stop results getting worse. See docs/help/AUTHORING.md.
"""
import hashlib
from pathlib import Path

import pytest

from app.help_centre.assistant import reply
from app.help_centre.catalogue import ARTICLES
from app.help_centre.features import FEATURES_BY_ID
from app.help_centre.search import AMBIGUOUS_SCORE, SearchIndex, normalise, tokenise
from app.help_centre.service import HelpView

_DIR = Path(__file__).parent / "help_questions"
TARGET = 0.95
SETS = ("verification", "verification_5")
FLOORS = {"verification": 224, "verification_5": 172}
_UNSUPPORTED = ("verification_unsupported", "verification_5_unsupported", "tuning_unsupported")
# The locked files. Changing one makes its recorded result meaningless.
_SHA1 = {
    "verification": "228fe67bc414bb2cb3f9fbede710dfa5e8ee732b",
    "verification_unsupported": "bb107c8426ecf368a6a17f024bb2def3e035e91f",
    "verification_5": "8653ab72ae5f96c2b0a7d96e7a2f9bfda30c858b",
    "verification_5_unsupported": "5277057aa3fc2edfb026b9b83f356447b984160c",
}


def _lines(name: str) -> list[str]:
    text = (_DIR / name).read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("#")]


def _supported(name: str) -> list[tuple[list[str], str]]:
    out = []
    for line in _lines(f"{name}.txt"):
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


@pytest.mark.parametrize("name", _SHA1)
def test_locked_sets_have_not_changed(name):
    text = (_DIR / f"{name}.txt").read_text(encoding="utf-8")
    # usedforsecurity=False: this only detects an accidental edit.
    assert hashlib.sha1(text.encode(), usedforsecurity=False).hexdigest() == _SHA1[name]


@pytest.mark.parametrize("name", SETS)
def test_each_set_covers_every_guide_at_least_three_times(name):
    ids = [accepted[0] for accepted, _q in _supported(name)]
    assert {a.id for a in ARTICLES} == set(ids)
    assert all(ids.count(i) >= 3 for i in set(ids))


@pytest.mark.parametrize("name", SETS)
def test_verification_questions_are_not_in_any_guide(name):
    written = {
        " ".join(tokenise(p))
        for a in ARTICLES
        for p in (a.title, *a.questions, *a.examples, *a.keywords, *a.synonyms)
    }
    assert [q for _ids, q in _supported(name) if " ".join(tokenise(q)) in written] == []


def test_no_unsupported_question_is_in_two_sets():
    seen = [normalise(q) for name in _UNSUPPORTED for q in _lines(f"{name}.txt")]
    assert len(seen) == len(set(seen))


def _accuracy(ask, name: str) -> tuple[int, int]:
    questions = _supported(name)
    return sum(_correct(ask(q), accepted) for accepted, q in questions), len(questions)


@pytest.mark.parametrize("name", [
    pytest.param("verification", marks=pytest.mark.xfail(
        strict=True, reason="Set 4 scores 93.3%, below the approved 95% target",
    )),
    "verification_5",
])
def test_approved_95_percent_target(ask, name):
    correct, total = _accuracy(ask, name)
    assert correct / total >= TARGET, f"{correct} of {total}"


@pytest.mark.parametrize("name", SETS)
def test_accuracy_does_not_get_worse(ask, name):
    assert _accuracy(ask, name)[0] >= FLOORS[name]


@pytest.mark.parametrize("name", SETS)
def test_no_supported_question_gets_a_confident_wrong_answer(ask, name):
    wrong = [
        q for accepted, q in _supported(name)
        if (r := ask(q)).kind in ("answer", "navigate") and not _correct(r, accepted)
    ]
    assert wrong == []


@pytest.mark.parametrize("name", _UNSUPPORTED)
def test_unsupported_questions_never_get_a_confident_answer(ask, name):
    assert [q for q in _lines(f"{name}.txt") if ask(q).kind in ("answer", "navigate")] == []


def test_the_same_question_always_gets_the_same_reply(ask):
    assert all(ask(q) == ask(q) for name in SETS for _ids, q in _supported(name)[::10])


def test_choices_are_never_an_empty_list():
    # The assistant drops choices that score below 0.3.
    assert AMBIGUOUS_SCORE > 0.3
