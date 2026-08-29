from fastapi import APIRouter, Depends
from sqlalchemy import true
from sqlalchemy.orm import Session

from app.api.deps import get_active_view_as_session, get_current_user, get_effective_user, get_scope
from app.core.db import get_db
from app.models.assignment import DIJI_CS
from app.models.client import Client
from app.models.employee import Employee
from app.models.user import User
from app.models.view_as import ViewAsSession
from app.repositories.employees import distinct_current_client_ids_for_employees
from app.schemas.me import ClientRelationshipOut, MeOut, ViewingAsOut
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.scope import Scope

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
    if scope.is_portal_admin:
        return "all"
    if any(r.assignment_type == DIJI_CS for r in scope.client_relationships):
        return "assigned"
    if scope.client_relationships:
        return "client"
    if scope.visible_employee_ids:
        return "employee"
    return "client"


@router.get("", response_model=MeOut)
def read_me(
    current_user: User = Depends(get_effective_user),
    real_user: User = Depends(get_current_user),
    scope: Scope = Depends(get_scope),
    active_view_as: ViewAsSession | None = Depends(get_active_view_as_session),
    db: Session = Depends(get_db),
) -> MeOut:
    if scope.is_portal_admin:
        # compute_scope() deliberately leaves visible_client_ids/
        # visible_employee_ids empty for Portal Admin (unbounded access is
        # represented by is_portal_admin=True, not by a populated set) -
        # for a real dashboard total, an admin's counts must reflect every
        # active client/employee, not the literal (empty) scope set.
        visible_client_count = db.query(Client).filter(Client.is_active == true()).count()
        visible_employee_count = (
            db.query(Employee).filter(Employee.status == ACTIVE_STATUS_CANONICAL).count()
        )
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
            .filter(Employee.id.in_(scope.visible_employee_ids), Employee.status == ACTIVE_STATUS_CANONICAL)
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

    return MeOut(
        user_id=current_user.id,
        email=current_user.email,
        display_name=current_user.display_name,
        is_portal_admin=current_user.is_portal_admin,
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
                target_email=current_user.email,
                target_display_name=current_user.display_name,
                expires_at=active_view_as.expires_at.isoformat(),
            )
            if active_view_as is not None
            else None
        ),
    )
