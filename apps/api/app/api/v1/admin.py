import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import require_portal_admin
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.integrations.bamboo.client import BambooHRClient, BambooHRError, sanitize_bamboo_error
from app.integrations.bamboo.source import build_sync_input
from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_USER,
    DIJI_CS,
    STATUS_REVOKED,
    EmployeeBPAssignment,
    UserClientAssignment,
)
from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.employee import Employee
from app.models.preassignment import STATUS_APPROVED, STATUS_REJECTED
from app.models.sync import SyncRun
from app.models.user import User
from app.models.view_as import ViewAsSession
from app.repositories.announcements_admin import (
    create_announcement,
    delete_announcement,
    list_all_announcements,
    update_announcement,
)
from app.repositories.assignments import grant_client_assignment, revoke_client_assignment
from app.repositories.employee_bp_assignments import grant_bp_assignment, revoke_bp_assignment
from app.repositories.employees import current_client_for_employee
from app.repositories.manager_employee_assignments import (
    SameClientValidationError,
    add_team_member,
    revoke_team_member,
)
from app.repositories.preassignments import (
    create_preassignment,
    list_preassignments,
    update_preassignment_status,
)
from app.schemas.admin import (
    AddTeamMemberRequest,
    AdminClientOut,
    AdminEmployeeOut,
    AdminUserBPAssignmentOut,
    AdminUserDetailOut,
    AdminUserOut,
    AdminUserRelationshipOut,
    AnnouncementAdminOut,
    AuditEventOut,
    CreateAnnouncementRequest,
    CreatePreassignmentRequest,
    EmployeeBPAssignmentOut,
    GrantBPAssignmentRequest,
    GrantUserClientAssignmentRequest,
    ManagerEmployeeAssignmentOut,
    PatchPreassignmentRequest,
    PatchUserActiveRequest,
    PatchUserClientAssignmentRequest,
    PreassignmentOut,
    RelationshipOut,
    SyncRunOut,
    UpdateAnnouncementRequest,
    UserClientAssignmentOut,
)
from app.services.audit import record_audit_event
from app.services.provisioning import PORTAL_ADMIN_ROLE
from app.services.scope import Scope
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, run_full_sync

router = APIRouter(prefix="/admin", tags=["admin"])


class StartViewAsRequest(BaseModel):
    target_user_id: uuid.UUID
    reason: str


class ViewAsSessionOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    target_user_id: uuid.UUID
    reason: str
    started_at: datetime
    ended_at: datetime | None


@router.post("/view-as", response_model=ViewAsSessionOut, status_code=status.HTTP_201_CREATED)
def start_view_as(
    payload: StartViewAsRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> ViewAsSessionOut:
    """
    Starts an audited view-as session. The authenticated actor always
    remains the Portal Admin (FLOW.md §5) — this never mutates the caller's
    own identity, only records a server-side session an authorization
    dependency can later consult to compute an *effective* scope on top of
    the admin's own.
    """
    if not payload.reason.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="A reason is required to start view-as"
        )

    target = db.query(User).filter(User.id == payload.target_user_id).first()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target user not found")

    session = ViewAsSession(
        actor_user_id=admin.id,
        target_user_id=target.id,
        reason=payload.reason.strip(),
        started_at=datetime.now(UTC),
    )
    db.add(session)
    db.commit()
    db.refresh(session)

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="view_as.start",
        correlation_id=str(session.id),
        target_type="user",
        target_id=str(target.id),
        details={"reason": session.reason},
    )

    return ViewAsSessionOut(
        id=session.id,
        actor_user_id=session.actor_user_id,
        target_user_id=session.target_user_id,
        reason=session.reason,
        started_at=session.started_at,
        ended_at=session.ended_at,
    )


@router.delete("/view-as/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def end_view_as(
    session_id: uuid.UUID,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> None:
    session = (
        db.query(ViewAsSession)
        .filter(ViewAsSession.id == session_id, ViewAsSession.actor_user_id == admin.id)
        .first()
    )
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="View-as session not found")

    if session.ended_at is None:
        session.ended_at = datetime.now(UTC)
        db.commit()

        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="view_as.end",
            correlation_id=str(session.id),
            target_type="user",
            target_id=str(session.target_user_id),
        )


# ---------------------------------------------------------------------------
# Users / clients / relationships (FLOW.md §8 P0 admin capabilities, Gate 5)
# ---------------------------------------------------------------------------


@router.get("/users", response_model=list[AdminUserOut])
def list_users(
    q: str | None = Query(default=None, description="Search over email and display name"),
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> list[AdminUserOut]:
    query = db.query(User)
    if q:
        from sqlalchemy import func, or_

        like = f"%{q.strip().lower()}%"
        query = query.filter(or_(func.lower(User.email).like(like), func.lower(User.display_name).like(like)))
    users = query.order_by(User.email).all()
    return [
        AdminUserOut(
            id=u.id, email=u.email, display_name=u.display_name,
            is_portal_admin=u.is_portal_admin, is_active=u.is_active,
        )
        for u in users
    ]


@router.get("/users/{user_id}", response_model=AdminUserDetailOut)
def get_user_detail(
    user_id: uuid.UUID,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> AdminUserDetailOut:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    relationship_rows = (
        db.query(UserClientAssignment, Client.name)
        .join(Client, Client.id == UserClientAssignment.client_id)
        .filter(UserClientAssignment.user_id == user.id)
        .order_by(UserClientAssignment.status, Client.name)
        .all()
    )
    bp_rows = (
        db.query(EmployeeBPAssignment, Employee.display_name)
        .join(Employee, Employee.id == EmployeeBPAssignment.employee_id)
        .filter(EmployeeBPAssignment.user_id == user.id)
        .order_by(EmployeeBPAssignment.status)
        .all()
    )

    return AdminUserDetailOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        is_portal_admin=user.is_portal_admin,
        is_active=user.is_active,
        entra_object_id=user.entra_object_id,
        relationships=[
            AdminUserRelationshipOut(
                id=a.id, client_id=a.client_id, client_name=client_name, assignment_type=a.assignment_type,
                manager_scope=a.manager_scope, status=a.status, revoked_at=a.revoked_at,
            )
            for a, client_name in relationship_rows
        ],
        bp_assignments=[
            AdminUserBPAssignmentOut(
                id=bp.id, employee_id=bp.employee_id, employee_display_name=employee_name, status=bp.status,
            )
            for bp, employee_name in bp_rows
        ],
    )


@router.patch("/users/{user_id}/active", response_model=AdminUserOut)
def patch_user_active(
    user_id: uuid.UUID,
    payload: PatchUserActiveRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> AdminUserOut:
    """
    Activate/deactivate a portal user. A deactivated user is rejected at
    authentication time (app/api/deps.py: account_deactivated) regardless
    of any relationship they still hold - this never deletes the user or
    their relationship history (FLOW.md §10: revoke/deactivate, not
    delete).
    """
    if user_id == admin.id and not payload.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="You cannot deactivate your own account"
        )

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.is_active != payload.is_active:
        user.is_active = payload.is_active
        db.commit()
        db.refresh(user)
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="user.activate" if payload.is_active else "user.deactivate",
            correlation_id=str(user.id),
            target_type="user",
            target_id=str(user.id),
        )

    return AdminUserOut(
        id=user.id, email=user.email, display_name=user.display_name,
        is_portal_admin=user.is_portal_admin, is_active=user.is_active,
    )


@router.get("/clients", response_model=list[AdminClientOut])
def list_clients(
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> list[AdminClientOut]:
    clients = db.query(Client).order_by(Client.name).all()
    return [
        AdminClientOut(id=c.id, name=c.name, is_active=c.is_active, is_internal_bench=c.is_internal_bench)
        for c in clients
    ]


@router.get("/employees", response_model=list[AdminEmployeeOut])
def list_employees(
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> list[AdminEmployeeOut]:
    """Global employee list for admin use (picking a team member/BP target) — not scope-filtered."""
    admin_scope = Scope(user_id=admin.id, is_portal_admin=True)
    employees = db.query(Employee).order_by(Employee.display_name).all()
    out = []
    for e in employees:
        client_id, client_name, is_bench = current_client_for_employee(db, admin_scope, e.id)
        out.append(
            AdminEmployeeOut(
                id=e.id, display_name=e.display_name, bamboo_employee_id=e.bamboo_employee_id,
                job_title=e.job_title, status=e.status, client_id=client_id, client_name=client_name,
                is_internal_bench=is_bench,
            )
        )
    return out


@router.get("/relationships", response_model=list[RelationshipOut])
def list_relationships(
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> list[RelationshipOut]:
    rows = (
        db.query(UserClientAssignment, User.email, Client.name)
        .join(User, User.id == UserClientAssignment.user_id)
        .join(Client, Client.id == UserClientAssignment.client_id)
        .order_by(UserClientAssignment.status, User.email)
        .all()
    )
    return [
        RelationshipOut(
            id=assignment.id,
            user_id=assignment.user_id,
            user_email=user_email,
            client_id=assignment.client_id,
            client_name=client_name,
            assignment_type=assignment.assignment_type,
            manager_scope=assignment.manager_scope,
            status=assignment.status,
            revoked_at=assignment.revoked_at,
        )
        for assignment, user_email, client_name in rows
    ]


@router.post(
    "/user-client-assignments", response_model=UserClientAssignmentOut, status_code=status.HTTP_201_CREATED
)
def create_user_client_assignment(
    payload: GrantUserClientAssignmentRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> UserClientAssignmentOut:
    assignment, created = grant_client_assignment(
        db,
        user_id=payload.user_id,
        client_id=payload.client_id,
        assignment_type=payload.assignment_type,
        manager_scope=payload.manager_scope,
        granted_by_user_id=admin.id,
    )
    if created:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="user_client_assignment.grant",
            correlation_id=str(assignment.id),
            target_type="user_client_assignment",
            target_id=str(assignment.id),
            details={"assignment_type": assignment.assignment_type},
        )
    return UserClientAssignmentOut(
        id=assignment.id,
        user_id=assignment.user_id,
        client_id=assignment.client_id,
        assignment_type=assignment.assignment_type,
        manager_scope=assignment.manager_scope,
        status=assignment.status,
    )


@router.patch("/user-client-assignments/{assignment_id}", response_model=UserClientAssignmentOut)
def patch_user_client_assignment(
    assignment_id: uuid.UUID,
    payload: PatchUserClientAssignmentRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> UserClientAssignmentOut:
    if payload.status != STATUS_REVOKED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Only status={STATUS_REVOKED!r} is supported"
        )

    assignment = revoke_client_assignment(db, assignment_id=assignment_id, revoked_by_user_id=admin.id)
    if not assignment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Relationship not found")

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="user_client_assignment.revoke",
        correlation_id=str(assignment.id),
        target_type="user_client_assignment",
        target_id=str(assignment.id),
    )
    return UserClientAssignmentOut(
        id=assignment.id,
        user_id=assignment.user_id,
        client_id=assignment.client_id,
        assignment_type=assignment.assignment_type,
        manager_scope=assignment.manager_scope,
        status=assignment.status,
    )


@router.post(
    "/manager-employee-assignments",
    response_model=ManagerEmployeeAssignmentOut,
    status_code=status.HTTP_201_CREATED,
)
def create_manager_employee_assignment(
    payload: AddTeamMemberRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> ManagerEmployeeAssignmentOut:
    try:
        row, created = add_team_member(
            db, user_client_assignment_id=payload.user_client_assignment_id, employee_id=payload.employee_id
        )
    except SameClientValidationError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    if created:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="manager_employee_assignment.grant",
            correlation_id=str(row.id),
            target_type="manager_employee_assignment",
            target_id=str(row.id),
        )
    return ManagerEmployeeAssignmentOut(
        id=row.id, user_client_assignment_id=row.user_client_assignment_id,
        employee_id=row.employee_id, status=row.status,
    )


@router.patch("/manager-employee-assignments/{assignment_id}", response_model=ManagerEmployeeAssignmentOut)
def patch_manager_employee_assignment(
    assignment_id: uuid.UUID,
    payload: PatchUserClientAssignmentRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> ManagerEmployeeAssignmentOut:
    if payload.status != STATUS_REVOKED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Only status={STATUS_REVOKED!r} is supported"
        )

    row = revoke_team_member(db, assignment_id=assignment_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Team member assignment not found")

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="manager_employee_assignment.revoke",
        correlation_id=str(row.id),
        target_type="manager_employee_assignment",
        target_id=str(row.id),
    )
    return ManagerEmployeeAssignmentOut(
        id=row.id, user_client_assignment_id=row.user_client_assignment_id,
        employee_id=row.employee_id, status=row.status,
    )


@router.post(
    "/employee-bp-assignments", response_model=EmployeeBPAssignmentOut, status_code=status.HTTP_201_CREATED
)
def create_employee_bp_assignment(
    payload: GrantBPAssignmentRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> EmployeeBPAssignmentOut:
    row, created = grant_bp_assignment(db, user_id=payload.user_id, employee_id=payload.employee_id)
    if created:
        record_audit_event(
            db,
            actor_user_id=admin.id,
            action="employee_bp_assignment.grant",
            correlation_id=str(row.id),
            target_type="employee_bp_assignment",
            target_id=str(row.id),
        )
    return EmployeeBPAssignmentOut(id=row.id, user_id=row.user_id, employee_id=row.employee_id, status=row.status)


@router.patch("/employee-bp-assignments/{assignment_id}", response_model=EmployeeBPAssignmentOut)
def patch_employee_bp_assignment(
    assignment_id: uuid.UUID,
    payload: PatchUserClientAssignmentRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> EmployeeBPAssignmentOut:
    if payload.status != STATUS_REVOKED:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"Only status={STATUS_REVOKED!r} is supported"
        )

    row = revoke_bp_assignment(db, assignment_id=assignment_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="BP assignment not found")

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="employee_bp_assignment.revoke",
        correlation_id=str(row.id),
        target_type="employee_bp_assignment",
        target_id=str(row.id),
    )
    return EmployeeBPAssignmentOut(id=row.id, user_id=row.user_id, employee_id=row.employee_id, status=row.status)


@router.get("/audit-events", response_model=list[AuditEventOut])
def list_audit_events(
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
    limit: int = 100,
) -> list[AuditEventOut]:
    rows = db.query(AuditEvent).order_by(AuditEvent.created_at.desc()).limit(min(limit, 500)).all()
    return [
        AuditEventOut(
            id=r.id,
            actor_user_id=r.actor_user_id,
            action=r.action,
            correlation_id=r.correlation_id,
            target_type=r.target_type,
            target_id=r.target_id,
            details=r.details,
            created_at=r.created_at,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Portal preassignments (approved access intent before first Entra login)
# ---------------------------------------------------------------------------


def _preassignment_out(row) -> PreassignmentOut:
    return PreassignmentOut(
        id=row.id, email=row.email, intended_role=row.intended_role,
        client_id_hint=row.client_id_hint, status=row.status,
    )


@router.get("/preassignments", response_model=list[PreassignmentOut])
def list_preassignments_endpoint(
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> list[PreassignmentOut]:
    rows = list_preassignments(db)
    return [_preassignment_out(r) for r in rows]


_VALID_PREASSIGNMENT_ROLES = (CLIENT_USER, CLIENT_MANAGER, DIJI_CS, "DIJI_BP", PORTAL_ADMIN_ROLE)


@router.post("/preassignments", response_model=PreassignmentOut, status_code=status.HTTP_201_CREATED)
def create_preassignment_endpoint(
    payload: CreatePreassignmentRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> PreassignmentOut:
    if payload.intended_role not in _VALID_PREASSIGNMENT_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"intended_role must be one of {_VALID_PREASSIGNMENT_ROLES}",
        )
    row = create_preassignment(
        db, email=payload.email, intended_role=payload.intended_role, client_id_hint=payload.client_id_hint
    )
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="preassignment.create",
        correlation_id=str(row.id),
        target_type="portal_preassignment",
        target_id=str(row.id),
        details={"email": row.email, "intended_role": row.intended_role},
    )
    return _preassignment_out(row)


@router.patch("/preassignments/{preassignment_id}", response_model=PreassignmentOut)
def patch_preassignment_endpoint(
    preassignment_id: uuid.UUID,
    payload: PatchPreassignmentRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> PreassignmentOut:
    if payload.status not in (STATUS_APPROVED, STATUS_REJECTED):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"status must be {STATUS_APPROVED!r} or {STATUS_REJECTED!r}",
        )
    row = update_preassignment_status(db, preassignment_id=preassignment_id, status=payload.status)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preassignment not found")

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action=f"preassignment.{payload.status.lower()}",
        correlation_id=str(row.id),
        target_type="portal_preassignment",
        target_id=str(row.id),
    )
    return _preassignment_out(row)


# ---------------------------------------------------------------------------
# Portal announcements (Dashboard hero/news content management)
# ---------------------------------------------------------------------------


def _announcement_out(row) -> AnnouncementAdminOut:
    return AnnouncementAdminOut(
        id=row.id, title=row.title, subtitle=row.subtitle, cta_label=row.cta_label, cta_url=row.cta_url,
        image_url=row.image_url, display_area=row.display_area, sort_order=row.sort_order,
        is_active=row.is_active, start_date=row.start_date, end_date=row.end_date,
    )


@router.get("/announcements", response_model=list[AnnouncementAdminOut])
def list_announcements_endpoint(
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> list[AnnouncementAdminOut]:
    return [_announcement_out(r) for r in list_all_announcements(db)]


@router.post("/announcements", response_model=AnnouncementAdminOut, status_code=status.HTTP_201_CREATED)
def create_announcement_endpoint(
    payload: CreateAnnouncementRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> AnnouncementAdminOut:
    if payload.display_area not in ("Hero", "News"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="display_area must be 'Hero' or 'News'"
        )

    row = create_announcement(db, created_by_user_id=admin.id, **payload.model_dump())
    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="announcement.create",
        correlation_id=str(row.id),
        target_type="portal_announcement",
        target_id=str(row.id),
        details={"title": row.title, "display_area": row.display_area},
    )
    return _announcement_out(row)


@router.patch("/announcements/{announcement_id}", response_model=AnnouncementAdminOut)
def update_announcement_endpoint(
    announcement_id: uuid.UUID,
    payload: UpdateAnnouncementRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> AnnouncementAdminOut:
    row = update_announcement(db, announcement_id=announcement_id, **payload.model_dump(exclude_unset=True))
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="announcement.update",
        correlation_id=str(row.id),
        target_type="portal_announcement",
        target_id=str(row.id),
    )
    return _announcement_out(row)


@router.delete("/announcements/{announcement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_announcement_endpoint(
    announcement_id: uuid.UUID,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> None:
    deleted = delete_announcement(db, announcement_id=announcement_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Announcement not found")

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="announcement.delete",
        correlation_id=str(announcement_id),
        target_type="portal_announcement",
        target_id=str(announcement_id),
    )


class TriggerSyncRequest(BaseModel):
    dry_run: bool = False


@router.post("/sync-runs", response_model=SyncRunOut, status_code=status.HTTP_201_CREATED)
def trigger_sync_run(
    payload: TriggerSyncRequest,
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> SyncRunOut:
    """
    Manual BambooHR synchronization, triggered from the admin UI.
    Read-only against BambooHR throughout; writes (when dry_run=False) go
    through the same idempotent orchestrator scripts/live_bamboo_sync.py
    uses - created/updated/unchanged counts per stage are in step_results,
    duplicate-safe by construction (source_key/natural-key upserts).
    Any BambooHR error is sanitized (the configured API key scrubbed)
    before it reaches the SyncRun row, the audit log, or this response -
    never the raw exception text.
    """
    if not settings.bamboo_company_domain or not settings.bamboo_api_key:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="BambooHR is not configured on this server (BAMBOO_COMPANY_DOMAIN/BAMBOO_API_KEY)",
        )

    client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
    try:
        try:
            sync_input, _report = build_sync_input(client, db)
        except BambooHRError as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=sanitize_bamboo_error(str(exc), api_key=settings.bamboo_api_key),
            ) from exc

        mode = MODE_DRY_RUN if payload.dry_run else MODE_LIVE
        result = run_full_sync(db, sync_input, mode=mode)
    finally:
        client.close()

    sanitized_error = sanitize_bamboo_error(result.sanitized_error or "", api_key=settings.bamboo_api_key)

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="sync_run.trigger",
        correlation_id=result.correlation_id,
        target_type="sync_run",
        target_id=str(result.id) if result.id else result.correlation_id,
        details={"mode": mode, "status": result.status},
    )

    return SyncRunOut(
        id=result.id or uuid.uuid4(),
        correlation_id=result.correlation_id,
        status=result.status,
        mode=result.mode,
        started_at=result.started_at,
        completed_at=result.completed_at,
        step_results=result.step_results or {},
        sanitized_error=sanitized_error,
    )


@router.get("/sync-runs", response_model=list[SyncRunOut])
def list_sync_runs(
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
    limit: int = 50,
) -> list[SyncRunOut]:
    rows = db.query(SyncRun).order_by(SyncRun.started_at.desc()).limit(min(limit, 200)).all()
    return [
        SyncRunOut(
            id=r.id,
            correlation_id=r.correlation_id,
            status=r.status,
            mode=r.mode,
            started_at=r.started_at,
            completed_at=r.completed_at,
            step_results=r.step_results,
            sanitized_error=r.sanitized_error,
        )
        for r in rows
    ]
