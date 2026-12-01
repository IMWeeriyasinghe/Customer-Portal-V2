"""Guided tour integrity and the recency rule (previously in the web app's releaseLifecycle tests)."""
import re
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from app.help_centre.catalogue import ARTICLES
from app.help_centre.tours import TOURS, Tour, TourStep, is_listed
from app.whats_new.catalogue import RELEASES

NOW = date(2026, 12, 1)
_STEP = (TourStep("s", "t", "h", "b"),)


def _release(tour_id: str, released_at: date | None) -> Tour:
    return Tour(tour_id, tour_id, "release", "whats-new", _STEP, released_at=released_at)


def test_the_seven_saved_tour_ids_never_change():
    assert {t.id for t in TOURS} == {
        "onboarding-portal-admin", "onboarding-diji-cs", "onboarding-client-manager", "onboarding-client-user",
        "release-2.10.0-team-visibility", "release-2.13.0-entra-directory-match",
        "release-2.14.0-product-tours-help",
    }
    assert len(TOURS) == 7


def test_steps_are_unique_and_link_to_real_articles_and_portal_paths():
    articles = {a.id for a in ARTICLES}
    for tour in TOURS:
        assert len({s.id for s in tour.steps}) == len(tour.steps), tour.id
        for step in tour.steps:
            assert step.article_id == "" or step.article_id in articles, (tour.id, step.id)
            assert step.route == "" or (step.route.startswith("/") and not step.route.startswith("//"))


def test_whats_new_refers_only_to_real_tours_and_articles():
    tours, articles = {t.id for t in TOURS}, {a.id for a in ARTICLES}
    for feature in (f for r in RELEASES for f in r.features):
        assert feature.tour_id is None or feature.tour_id in tours
        assert feature.doc_section_id is None or feature.doc_section_id in articles


def test_the_calendar_step_does_not_claim_to_show_leave():
    steps = [s for t in TOURS for s in t.steps if s.id == "nav-calendar"]
    assert steps and all("approved leave" not in s.body.lower() for s in steps)


@pytest.mark.parametrize(("age", "listed"), [(0, True), (14, True), (15, False), (-1, False)])
def test_a_release_tour_is_listed_for_fourteen_days(age, listed):
    # Three newer dates use up the "newest" allowance, so only the window can list this tour.
    newer = [_release(f"new{i}", NOW + timedelta(days=10 + i)) for i in range(3)]
    tour = _release("tour", NOW - timedelta(days=age))
    assert is_listed(tour, [tour, *newer], NOW) is listed


def test_the_three_newest_release_dates_stay_listed_after_the_window():
    tours = [_release(str(i), NOW - timedelta(days=30 * i)) for i in range(1, 6)]
    assert [is_listed(t, tours, NOW) for t in tours] == [True, True, True, False, False]


def test_onboarding_never_expires_and_an_undated_release_is_never_listed():
    assert is_listed(Tour("o", "o", "onboarding", "getting-started", _STEP), [], NOW)
    assert not is_listed(_release("undated", None), [], NOW)


def test_every_step_targets_an_element_and_page_that_exist_in_the_web_app():
    """A renamed data-tour value or page would otherwise leave a step pointing at nothing."""
    web = Path(__file__).resolve().parents[2] / "web"
    source = {f: f.read_text(encoding="utf-8") for f in (web / "components").rglob("*.tsx")}
    targets = {t for text in source.values() for t in re.findall(r'data-tour="([\w-]+)"', text)}

    sidebar = source[web / "components/shell/Sidebar.tsx"]
    nav = re.search(r"DATA_TOUR_BY_HREF[^{]*\{(.*?)\};", sidebar, re.DOTALL)
    admin = source[web / "components/AdminView.tsx"]
    tabs = re.search(r"const ADMIN_CATEGORIES = \[(.*?)\n\]", admin, re.DOTALL)
    assert nav and tabs, "the sidebar or Management tab list moved: update this test"
    targets |= set(re.findall(r':\s*"([\w-]+)"', nav[1]))
    tab_ids = set(re.findall(r'\bid:\s*"([\w-]+)"', tabs[1]))
    targets |= {f"admin-{t}" for t in tab_ids}

    for step in (s for t in TOURS for s in t.steps):
        assert step.target in targets, step.id
        path, _, query = step.route.partition("?")
        if path:
            assert (web / "app" / path.strip("/") / "page.tsx").exists(), step.route
        tab = parse_qs(query).get("tab")
        assert tab is None or tab[0] in tab_ids, step.route
