from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Header, Request, status
from sqlalchemy import or_, true
from sqlalchemy.orm import Session

from app.api.deps import (
    get_active_view_as_session,
    get_client_service_permissions,
    get_current_user,
    get_effective_user,
    get_permissions,
    get_scope,
    require_no_active_view_as,
)
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.models.assignment import DIJI_CS
from app.models.client import Client
from app.models.employee import Employee
from app.models.leave_approval import SYNTHETIC_PREFIX
from app.models.user import User
from app.models.view_as import TARGET_KIND_PROSPECTIVE, ViewAsSession
from app.repositories.announcement_reads import mark_announcements_read, read_announcement_ids
from app.repositories.employees import distinct_current_client_ids_for_employees
from app.repositories.tour_state import list_tour_states_for_user, upsert_tour_state
from app.schemas.me import ClientRelationshipOut, MeOut, TourStateOut, TourStateUpdateIn, ViewingAsOut
from app.schemas.whats_new import (
    WhatsNewAckIn,
    WhatsNewAckOut,
    WhatsNewFeatureOut,
    WhatsNewOut,
    WhatsNewReleaseOut,
)
from app.services.client_services import client_services_for_me
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.leave_approval import can_approve_leave
from app.services.leave_approval_synthetic import SYNTHETIC_CLIENT_KEY
from app.services.permissions import PermissionSet
from app.services.scope import Scope
from app.services.user_sessions import end_session
from app.whats_new.service import VisibleRelease, visible_feature_ids, visible_releases

router = APIRouter(prefix="/me", tags=["me"])


def _client_scope_kind(scope: Scope) -> str:
    """
    Role/assignment-type derived, never cardinality-derived (UAT Round 3
    §4 - a Client Manager with two client relationships is still
    "client", not "assigned"; Diji CS is "assigned" even with exactly one
    client). The "employee" branch is retained for any future relationship
    type that grants visible_employee_ids without a client_relationships
    entry (employee_bp_assignments, the one prior example of this shape,
    was removed entirely - Diji BP is now a display-only concept sourced
    from Employee.manager_name/manager_email).
    """
    if scope.full_admin:
        return "all"
    # org_wide_viewer: reads every EXTERNAL client (internal bench and
    # needs-review deliberately excluded), so its "clients" / "team members"
    # counts are an external-only span, not the raw active totals a Portal
    # Admin sees. A distinct bucket lets the dashboard label + tooltip say so
    # (2026-09 correction) without changing any count. Checked before the
    # relationship branches so a viewer who is ALSO e.g. a Client Manager
    # somewhere still reads as "org_wide" (the broader span).
    if scope.all_clients_read:
        return "org_wide"
    if any(r.assignment_type == DIJI_CS for r in scope.client_relationships):
        return "assigned"
    if scope.client_relationships:
        return "client"
    if scope.visible_employee_ids:
        return "employee"
    return "client"


@router.get("", response_model=MeOut)
def read_me(
    request: Request,
    current_user: User = Depends(get_effective_user),
    real_user: User = Depends(get_current_user),
    scope: Scope = Depends(get_scope),
    permission_set: PermissionSet = Depends(get_permissions),
    active_view_as: ViewAsSession | None = Depends(get_active_view_as_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MeOut:
    if scope.full_admin:
        # compute_scope() deliberately leaves visible_client_ids/
        # visible_employee_ids empty for Portal Admin (unbounded access is
        # represented by is_portal_admin=True, not by a populated set) -
        # for a real dashboard total, an admin's counts must reflect every
        # active client/employee, not the literal (empty) scope set.
        # v2.30.0: synthetic leave approval test rows are never counted.
        visible_client_count = (
            db.query(Client)
            .filter(
                Client.is_active == true(),
                or_(Client.source_key.is_(None), Client.source_key != SYNTHETIC_CLIENT_KEY),
            )
            .count()
        )
        employee_count_query = db.query(Employee).filter(
            Employee.status == ACTIVE_STATUS_CANONICAL,
            ~Employee.bamboo_employee_id.startswith(SYNTHETIC_PREFIX),
        )
        if scope.excluded_employee_ids:
            # v2.28.0 (CP-02): Back of House employees are not counted for
            # an administrator without employees.back_of_house.view.
            employee_count_query = employee_count_query.filter(Employee.id.notin_(scope.excluded_employee_ids))
        visible_employee_count = employee_count_query.count()
        represented_client_count = visible_client_count
    else:
        visible_client_count = len(scope.visible_client_ids)
        # scope.visible_employee_ids is assignment-relationship-derived only
        # (app/services/scope.py's compute_scope() never joins Employee at
        # all) - it can include a BambooHR-inactive employee whose
        # EmployeeClientAssignment row is still CURRENT. Intersect with the
        # canonical active-status predicate so this count matches every
        # other active-only surface (list_visible_employees, Leave's bulk
        # endpoints) rather than being a fourth, independently-wrong count.
        visible_employee_count = (
            0
            if not scope.visible_employee_ids
            else db.query(Employee.id)
            .filter(
                Employee.id.in_(scope.visible_employee_ids),
                Employee.status == ACTIVE_STATUS_CANONICAL,
                ~Employee.bamboo_employee_id.startswith(SYNTHETIC_PREFIX),
            )
            .count()
        )
        # Contextual metric (never an authorization grant - see
        # MeOut.represented_client_count's own docstring): distinct CURRENT
        # clients among the caller's own visible employees. For a Client
        # User/Manager/Diji CS this normally equals visible_client_count;
        # it is the only non-zero "Total Clients" signal a pure Business
        # Partner (visible_client_count=0 by design) has available.
        represented_client_count = len(
            distinct_current_client_ids_for_employees(db, scope.visible_employee_ids)
        )

    # A PROSPECTIVE session (Task 5) has no `users` row for
    # get_effective_user to resolve, so it falls back to the real admin
    # (current_user IS real_user in that case) - deliberately never shown
    # as the response identity. The prospective identity's own
    # email/display-name (recorded on the session at start time) are used
    # instead, with user_id left null.
    is_prospective = active_view_as is not None and active_view_as.target_kind == TARGET_KIND_PROSPECTIVE
    if is_prospective:
        resolved_user_id = None
        resolved_email = active_view_as.prospective_email_normalized or ""
        resolved_display_name = active_view_as.prospective_display_name or resolved_email
        resolved_is_portal_admin = False  # prospective PORTAL_ADMIN preview is unsupported (Task 5)
    else:
        resolved_user_id = current_user.id
        resolved_email = current_user.email
        resolved_display_name = current_user.display_name
        resolved_is_portal_admin = current_user.is_portal_admin

    return MeOut(
        user_id=resolved_user_id,
        email=resolved_email,
        display_name=resolved_display_name,
        is_portal_admin=resolved_is_portal_admin,
        client_relationships=[
            ClientRelationshipOut(
                client_id=r.client_id,
                assignment_type=r.assignment_type,
                manager_scope=r.manager_scope,
                source=r.source,
            )
            for r in scope.client_relationships
        ],
        visible_client_count=visible_client_count,
        visible_employee_count=visible_employee_count,
        represented_client_count=represented_client_count,
        client_scope_kind=_client_scope_kind(scope),
        is_business_partner=scope.derived_business_partner,
        viewing_as=(
            ViewingAsOut(
                session_id=active_view_as.id,
                actor_email=real_user.email,
                actor_display_name=real_user.display_name,
                target_email=resolved_email,
                target_display_name=resolved_display_name,
                expires_at=active_view_as.expires_at.isoformat(),
                is_prospective=is_prospective,
            )
            if active_view_as is not None
            else None
        ),
        roles=sorted(permission_set.roles),
        permissions=sorted(permission_set.permissions),
        app_session_id=getattr(request.state, "app_session_id", None),
        client_services=client_services_for_me(
            db,
            scope,
            get_client_service_permissions(permission_set, active_view_as),
            settings,
            view_as_active=active_view_as is not None,
        ),
        client_services_read_only=active_view_as is not None,
        # Team Member Leave Approval (CP-03): the REAL caller's own authority;
        # always false during View-As (no actionable indicators).
        can_approve_leave=(
            active_view_as is None and can_approve_leave(db, real_user, settings)
        ),
    )


@router.post("/session/end", status_code=status.HTTP_204_NO_CONTENT)
def end_my_session(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    app_session_id: str | None = Header(default=None, alias="X-App-Session"),
) -> None:
    """
    Explicit logout (Phase 6). Called best-effort by the SPA on signOut()
    (keepalive). Closes the caller's matching application session - or, with
    no X-App-Session header, every active session for the user - and writes
    one auth.session_ended (reason "logout") per row closed. Always 204: a
    logout must never appear to fail from the client's side.
    """
    end_session(db, user_id=current_user.id, session_id=app_session_id, reason="logout")
    return None


@router.get("/tours", response_model=list[TourStateOut])
def list_my_tour_states(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TourStateOut]:
    """
    Always the REAL authenticated user's own tour progress - never
    get_effective_user. A View-As session must never read or imply tour
    state belonging to the identity being previewed.
    """
    rows = list_tour_states_for_user(db, user_id=current_user.id)
    return [
        TourStateOut(
            tour_id=row.tour_id,
            status=row.status,
            last_step_index=row.last_step_index,
            completed_at=row.completed_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]


@router.post("/tours/{tour_id}", response_model=TourStateOut)
def update_my_tour_state(
    tour_id: str,
    body: TourStateUpdateIn,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TourStateOut:
    """
    Upserts the caller's own progress. Always writes under
    current_user.id (get_current_user, the real identity) - a client can
    never target another user's row because no user_id is ever accepted
    from the request body. Presentation-only: this endpoint grants no
    access of any kind, it just remembers what the viewer has been shown.
    """
    row = upsert_tour_state(
        db,
        user_id=current_user.id,
        tour_id=tour_id,
        status=body.status,
        last_step_index=body.last_step_index,
    )
    return TourStateOut(
        tour_id=row.tour_id,
        status=row.status,
        last_step_index=row.last_step_index,
        completed_at=row.completed_at,
        updated_at=row.updated_at,
    )


def _visible_whats_new(
    db: Session,
    scope: Scope,
    permission_set: PermissionSet,
    active_view_as: ViewAsSession | None,
    settings: Settings,
) -> list[VisibleRelease]:
    """The single applicability result every What's New surface reads from."""
    return visible_releases(
        scope=scope,
        permissions=permission_set,
        client_services=client_services_for_me(
            db,
            scope,
            get_client_service_permissions(permission_set, active_view_as),
            settings,
            view_as_active=active_view_as is not None,
        ),
        settings=settings,
        now=datetime.now(UTC),
    )


def _unread_count(releases: list[VisibleRelease], read_ids: set[str]) -> int:
    return sum(1 for vr in releases for vf in vr.features if vf.can_be_new and vf.feature.id not in read_ids)


@router.get("/whats-new", response_model=WhatsNewOut)
def read_whats_new(
    real_user: User = Depends(get_current_user),
    scope: Scope = Depends(get_scope),
    permission_set: PermissionSet = Depends(get_permissions),
    active_view_as: ViewAsSession | None = Depends(get_active_view_as_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WhatsNewOut:
    """
    Release announcements filtered server-side by the EFFECTIVE identity's
    access (View-As-aware, like /me) - an announcement the viewer cannot use
    is never returned, so it cannot be reached by URL or query manipulation.

    Read state is the REAL user's own and is not applied during View-As:
    a preview shows the target's announcements with nothing marked new, and
    never reads or writes either person's acknowledgements.
    """
    releases = _visible_whats_new(db, scope, permission_set, active_view_as, settings)
    read_only = active_view_as is not None
    read_ids = set() if read_only else read_announcement_ids(db, user_id=real_user.id)
    return WhatsNewOut(
        releases=[
            WhatsNewReleaseOut(
                id=vr.release.id,
                version=vr.release.version,
                title=vr.release.title,
                summary=vr.release.summary,
                released_on=vr.available_on,
                features=[
                    WhatsNewFeatureOut(
                        id=vf.feature.id,
                        title=vf.feature.title,
                        description=vf.feature.description,
                        category=vf.feature.category,
                        icon=vf.feature.icon,
                        route=vf.feature.route,
                        tour_id=vf.feature.tour_id,
                        doc_section_id=vf.feature.doc_section_id,
                        is_read=vf.feature.id in read_ids,
                        is_new=(not read_only) and vf.can_be_new and vf.feature.id not in read_ids,
                    )
                    for vf in vr.features
                ],
            )
            for vr in releases
        ],
        unread_count=0 if read_only else _unread_count(releases, read_ids),
        read_only=read_only,
    )


@router.post(
    "/whats-new/ack",
    response_model=WhatsNewAckOut,
    dependencies=[Depends(require_no_active_view_as)],
)
def acknowledge_whats_new(
    body: WhatsNewAckIn,
    real_user: User = Depends(get_current_user),
    scope: Scope = Depends(get_scope),
    permission_set: PermissionSet = Depends(get_permissions),
    active_view_as: ViewAsSession | None = Depends(get_active_view_as_session),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WhatsNewAckOut:
    """
    Marks announcements read for the REAL signed-in user only (no user id
    is accepted from the request). Only ids currently visible to the caller
    are recorded; anything else is ignored without saying whether it exists.
    Refused during View-As, so a preview can never acknowledge on anyone's
    behalf. Never touches tour state.
    """
    releases = _visible_whats_new(db, scope, permission_set, active_view_as, settings)
    allowed = visible_feature_ids(releases)
    wanted = allowed if body.all else allowed.intersection(body.announcement_ids)
    mark_announcements_read(db, user_id=real_user.id, announcement_ids=wanted)
    read_ids = read_announcement_ids(db, user_id=real_user.id)
    return WhatsNewAckOut(acknowledged=sorted(wanted), unread_count=_unread_count(releases, read_ids))
