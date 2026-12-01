"""Integrity checks over the real Help Centre catalogue. A broken reference fails CI."""
import re
from collections import Counter

import pytest

from app.core.config import Settings
from app.help_centre.catalogue import ARTICLES, CATEGORY_LABELS
from app.help_centre.features import FEATURES, FEATURES_BY_ID
from app.help_centre.search import SearchIndex
from app.help_centre.service import HelpView
from app.models.rbac import ALL_PERMISSIONS, FIXED_GRANTABLE_ROLES

_IDS = {a.id for a in ARTICLES}
_SLUG = re.compile(r"^[a-z0-9.-]+$")


def _rules(rule):
    yield rule
    for nested in rule.any_of:
        yield from _rules(nested)


def test_article_ids_are_unique_slugs():
    assert [i for i, n in Counter(a.id for a in ARTICLES).items() if n > 1] == []
    assert all(_SLUG.match(i) for i in _IDS)


@pytest.mark.parametrize("article", ARTICLES, ids=lambda a: a.id)
def test_article_is_complete_and_its_references_resolve(article):
    assert article.title and article.summary and article.answer and article.blocks
    assert len(article.questions) >= 3, "each article needs at least three example questions"
    assert article.category in CATEGORY_LABELS
    assert set(article.feature_ids) <= set(FEATURES_BY_ID)
    assert set(article.related) <= _IDS - {article.id}
    block_ids = [b.id for b in article.blocks]
    assert len(block_ids) == len(set(block_ids)) and all(_SLUG.match(b) for b in block_ids)


@pytest.mark.parametrize("article", ARTICLES, ids=lambda a: a.id)
def test_each_block_has_the_content_its_kind_renders(article):
    field = {
        "text": "paragraphs", "note": "paragraphs", "warning": "paragraphs", "steps": "steps",
        "controls": "controls", "statuses": "entries", "faq": "entries", "troubleshooting": "entries",
        "figure": "figure_id", "diagram": "stages",
    }
    for block in article.blocks:
        assert getattr(block, field[block.kind]), f"{article.id}#{block.id} is an empty {block.kind} block"


def test_audience_rules_use_real_permissions_and_settings():
    rules = [f.applies for f in FEATURES]
    rules += [a.applies for a in ARTICLES] + [b.applies for a in ARTICLES for b in a.blocks]
    for top in rules:
        for rule in _rules(top):
            assert set(rule.any_permissions + rule.all_permissions) <= set(ALL_PERMISSIONS)
            assert set(rule.roles) <= set(FIXED_GRANTABLE_ROLES)
            assert all(hasattr(Settings(environment="test"), name) for name in rule.requires_settings)


def test_content_has_no_markup_or_email_addresses():
    for article in ARTICLES:
        text = repr(article)
        assert not re.search(r"<[a-z/!]", text, re.IGNORECASE), article.id
        assert not re.search(r"[\w.+-]+@[\w-]+\.\w+", text), article.id


def test_every_example_question_finds_its_own_article_first():
    index = SearchIndex(HelpView({a.id: a for a in ARTICLES}, FEATURES_BY_ID, frozenset()))
    wrong = {
        question: hits[0].article_id if (hits := index.search(question)) else None
        for article in ARTICLES
        for question in article.questions
        if not (found := index.search(question)) or found[0].article_id != article.id
    }
    assert wrong == {}


def test_every_original_user_guide_id_still_exists():
    """Existing /help?section= links, What's New entries and tours depend on these ids."""
    original = {
        "dashboard", "assigned-team", "leave", "calendar", "access-lookup", "team-assignments",
        "team-exclusions", "management-overview", "access-relationships", "portal-invitations", "entra-match",
        "impersonation", "dashboard-content", "data-synchronization", "data-explorer", "audit-log",
        "product-tours-help",
    }
    assert len(original) == 17
    assert original - _IDS == set()
