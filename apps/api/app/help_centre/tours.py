"""
Guided tour definitions, filtered for one viewer before delivery.

Tour ids are stable forever: saved progress (user_tour_states) and What's New
refer to them. `target` is a data-tour value in the web app, never a selector.
A step the viewer may not see is removed, not hidden, so the step count is
always correct.
"""
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import Literal

from app.help_centre import features as f
from app.help_centre.service import Viewer
from app.models import rbac as p
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, DIJI_CS
from app.services.content_applicability import Applicability

# A release tour is listed while it is within the window OR carries one of the
# newest release dates. Both are measured over EVERY release tour, including
# ones this viewer cannot see, so the answer never depends on their access.
RECENT_DAYS = 14
RECENT_COUNT = 3


@dataclass(frozen=True)
class TourStep:
    id: str
    target: str
    heading: str
    body: str
    route: str = ""
    placement: Literal["top", "bottom", "left", "right", "auto"] = "auto"
    article_id: str = ""
    applies: Applicability = field(default_factory=Applicability)


@dataclass(frozen=True)
class Tour:
    id: str
    title: str
    type: Literal["onboarding", "release"]
    category: Literal["getting-started", "whats-new", "team-access", "leave", "management"]
    steps: tuple[TourStep, ...]
    released_at: date | None = None
    applies: Applicability = field(default_factory=Applicability)


@dataclass(frozen=True)
class VisibleTour:
    tour: Tour
    # False: an older release tour that can still be replayed from What's New,
    # but is neither offered automatically nor listed under Guided Tours.
    listed: bool


_WELCOME = "Welcome to the Customer Portal"

_BASELINE: tuple[TourStep, ...] = (
    TourStep("nav-dashboard", "nav-dashboard", "Dashboard",
             "Your home page, with a quick summary of what you can see.", "/", "right", "dashboard"),
    TourStep("dashboard-hero", "dashboard-hero", "Announcements",
             "Featured announcements appear here.", "/", "bottom"),
    TourStep("nav-staff", "nav-staff", "Assigned Team",
             "Everyone you can see, in one searchable list.", "/staff", "right", "assigned-team"),
    TourStep("staff-table", "staff-table", "Team directory",
             "Select a person to see the details available to you.", "/staff", "top"),
    TourStep("nav-leave", "nav-leave", "Leave",
             "Balances and requests for the people you can see.", "/leave", "right", "leave"),
    TourStep("leave-balances", "leave-balances", "Leave balances",
             "Balances come from BambooHR. Select a person to see each leave type.", "/leave", "top",
             "leave-balances"),
    TourStep("nav-calendar", "nav-calendar", "Calendar",
             "Public holidays by month. For team leave, use the Leave page.", "/calendar", "right", "calendar"),
)


def _finish(step_id: str) -> TourStep:
    return TourStep(step_id, "user-menu-product-tours", "You're all set",
                    "To replay this tour, open your profile menu, select Help, then Guided Tours.", "", "bottom",
                    "product-tours-help")


def _management_step(step_id: str, tab: str, heading: str, body: str, article_id: str) -> TourStep:
    return TourStep(step_id, f"admin-{tab}", heading, body, f"/admin?tab={tab}", "bottom", article_id)


TOURS: tuple[Tour, ...] = (
    Tour(
        "onboarding-portal-admin", _WELCOME, "onboarding", "getting-started",
        (
            *_BASELINE,
            TourStep("nav-management", "nav-management", "Management",
                     "Manage access, content, invitations and more.", "/admin", "right"),
            _management_step("admin-overview", "overview", "Overview",
                             "A summary of the areas you manage.", "management-overview"),
            _management_step("admin-access", "access", "Access & Relationships",
                             "Review users, their permissions and their client relationships.",
                             "access-relationships"),
            _management_step("admin-team", "team", "Team Assignments",
                             "Manage teams for Team-scoped Client Managers, and prepare access before first "
                             "sign-in.", "team-assignments"),
            _finish("finish-portal-admin"),
        ),
        applies=Applicability(is_portal_admin=True),
    ),
    Tour(
        "onboarding-diji-cs", _WELCOME, "onboarding", "getting-started",
        (
            *_BASELINE,
            TourStep("cross-client-visibility", "nav-staff", "Your clients",
                     "This list covers every client assigned to you. Use the client filter to narrow it down.",
                     "/staff", "right", "assigned-team"),
            _finish("finish-diji-cs"),
        ),
        applies=Applicability(assignment_types=(DIJI_CS,)),
    ),
    Tour(
        "onboarding-client-manager", _WELCOME, "onboarding", "getting-started",
        (*_BASELINE, _finish("finish-client-manager")),
        applies=Applicability(assignment_types=(CLIENT_MANAGER,)),
    ),
    Tour(
        "onboarding-client-user", _WELCOME, "onboarding", "getting-started",
        (*_BASELINE, _finish("finish-client-user")),
        applies=Applicability(assignment_types=(CLIENT_USER,)),
    ),
    Tour(
        "release-2.10.0-team-visibility", "What's new: Team Visibility controls", "release", "whats-new",
        (
            TourStep("intro", "nav-management", "What's new in team visibility",
                     "See the tools for checking access and managing teams.", "/admin?tab=overview", "right"),
            TourStep("access-lookup", "access-lookup", "Access Lookup",
                     "Check what is already known about a person's access. It is read-only.",
                     "/admin?tab=access", "bottom", "access-lookup",
                     Applicability(any_permissions=f.ACCESS_LOOKUP)),
            TourStep("team-assignments", "team-assignments", "Team Assignments",
                     "Review who each Team-scoped Client Manager can see.", "/admin?tab=team", "bottom",
                     "team-assignments", Applicability(any_permissions=f.TEAM)),
            TourStep("team-assignments-exclusions", "team-assignments-exclusions", "Hide and restore",
                     "Change whether one manager can see someone on their BambooHR team. BambooHR itself "
                     "does not change.", "/admin?tab=team", "bottom", "team-exclusions",
                     Applicability(any_permissions=(p.PERM_TEAM_ASSIGNMENTS_MANAGE,
                                                    p.PERM_TEAM_ASSIGNMENTS_MANAGE_EXCLUSIONS))),
        ),
        released_at=date(2026, 9, 15),
        applies=Applicability(
            any_permissions=(p.PERM_ACCESS_LOOKUP_VIEW, p.PERM_TEAM_ASSIGNMENTS_VIEW)
        ),
    ),
    Tour(
        "release-2.13.0-entra-directory-match", "What's new: Entra Directory Match", "release", "whats-new",
        (
            TourStep("intro", "nav-management", "What's new: Entra Directory Match",
                     "Portal Invitations can check whether a person has a Microsoft Entra record.",
                     "/admin?tab=invitations", "right"),
            TourStep("refresh-directory", "invitations-refresh-directory", "Refresh directory",
                     "Updates the Microsoft Entra details used for matching. It does not give anyone access.",
                     "/admin?tab=invitations", "bottom", "entra-match"),
            TourStep("entra-match-filter", "invitations-entra-match-filter", "Match results",
                     "Matched means a record was found. Not checked means no directory synchronization has "
                     "succeeded yet. None means one has, but no match was found.",
                     "/admin?tab=invitations", "bottom", "entra-match"),
        ),
        released_at=date(2026, 10, 12),
        applies=Applicability(any_permissions=f.INVITATIONS),
    ),
    Tour(
        "release-2.14.0-product-tours-help", "What's new: Guided Tours and Help", "release", "whats-new",
        (
            TourStep("intro", "nav-dashboard", "Guided Tours and Help",
                     "Use step-by-step tours and a searchable User Guide to learn the portal.", "/", "right"),
            TourStep("find-it", "user-menu-product-tours", "Where to find them",
                     "Open your profile menu and select Help. You can replay any available tour, even after "
                     "finishing or skipping it.", "/", "bottom", "product-tours-help"),
        ),
        released_at=date(2026, 10, 13),
    ),
)


def is_listed(tour: Tour, all_tours: Iterable[Tour], today: date) -> bool:
    if tour.type != "release":
        return True
    if tour.released_at is None:
        return False
    if timedelta(0) <= today - tour.released_at <= timedelta(days=RECENT_DAYS):
        return True
    newest = sorted({t.released_at for t in all_tours if t.type == "release" and t.released_at}, reverse=True)
    return tour.released_at in newest[:RECENT_COUNT]


def visible_tours(
    viewer: Viewer, article_ids: Iterable[str], *, today: date, tours: tuple[Tour, ...] = TOURS
) -> list[VisibleTour]:
    """`article_ids` are the articles this viewer can open: any other Learn more link is removed."""
    readable = set(article_ids)
    out: list[VisibleTour] = []
    for tour in tours:
        if not viewer.can_see(tour.applies):
            continue
        steps = tuple(
            step if step.article_id in readable else replace(step, article_id="")
            for step in tour.steps
            if viewer.can_see(step.applies)
        )
        if steps:
            out.append(VisibleTour(replace(tour, steps=steps), is_listed(tour, tours, today)))
    return out
