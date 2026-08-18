import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import require_portal_admin
from app.core.db import get_db
from app.models.assignment import STATUS_REVOKED, UserClientAssignment
from app.models.audit import AuditEvent
from app.models.client import Client
from app.models.sync import SyncRun
from app.models.user import User
from app.models.view_as import ViewAsSession
from app.repositories.assignments import grant_client_assignment, revoke_client_assignment
from app.repositories.employee_bp_assignments import grant_bp_assignment, revoke_bp_assignment
from app.repositories.manager_employee_assignments import (
    SameClientValidationError,
    add_team_member,
    revoke_team_member,
)
from app.schemas.admin import (
    AddTeamMemberRequest,
    AdminClientOut,
    AdminUserOut,
    AuditEventOut,
    EmployeeBPAssignmentOut,
    GrantBPAssignmentRequest,
    GrantUserClientAssignmentRequest,
    ManagerEmployeeAssignmentOut,
    PatchUserClientAssignmentRequest,
    RelationshipOut,
    SyncRunOut,
    UserClientAssignmentOut,
)
from app.services.audit import record_audit_event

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
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> list[AdminUserOut]:
    users = db.query(User).order_by(User.email).all()
    return [
        AdminUserOut(
            id=u.id, email=u.email, display_name=u.display_name,
            is_portal_admin=u.is_portal_admin, is_active=u.is_active,
        )
        for u in users
    ]


@router.get("/clients", response_model=list[AdminClientOut])
def list_clients(
    admin: User = Depends(require_portal_admin),
    db: Session = Depends(get_db),
) -> list[AdminClientOut]:
    clients = db.query(Client).order_by(Client.name).all()
    return [AdminClientOut(id=c.id, name=c.name, is_active=c.is_active) for c in clients]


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
