"""
Team Member Leave Approval endpoints (v2.28.0, CP-03) - /api/v1/leave/approvals.

Every endpoint 404s while LEAVE_APPROVAL_UI_ENABLED is off (the count
endpoint answers {enabled: false} so navigation can poll it safely).

Authorisation is computed server-side on every request from the caller's
own relationships (app/services/leave_approval.py) - a client id supplied
by the browser only ever NARROWS the list and is validated against that
authority. A request outside the caller's authority, or of a Back of House /
unconfirmed-department team member, is a 404 (existence never leaks).

View-As is strictly read-only: the list/detail show the TARGET's authority
with can_act=false; decision and check-status are refused (403); the
actionable count is 0.
"""
import uuid
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.deps import get_active_view_as_session, get_current_user, get_effective_user
from app.core.config import Settings, get_settings
from app.core.db import get_db
from app.integrations.bamboo.client import BambooHRClient
from app.integrations.bamboo.time_off import STATUS_REQUESTED
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveRequest, LeaveType
from app.models.leave_approval import (
    ACTIVE_STATES,
    ATTRIBUTION_PORTAL,
    SNAPSHOT_BACKFILLED,
    SNAPSHOT_CAPTURED,
    STATE_CONFIRMED,
    STATE_FAILED,
    STATE_SUBMITTING,
    STATE_UNKNOWN,
    SYNTHETIC_PREFIX,
    LeaveApprovalDecision,
)
from app.models.user import User
from app.models.view_as import ViewAsSession
from app.schemas.leave_approvals import (
    ApprovalClientOut,
    ApprovalDecisionOut,
    LeaveApprovalCountOut,
    LeaveApprovalListOut,
    LeaveApprovalRow,
    LeaveApprovalSummary,
    LeaveDecisionIn,
    LeaveDecisionOut,
    SyntheticCleanupOut,
    SyntheticSeedOut,
)
from app.services.audit import record_audit_event
from app.services.leave_approval import (
    ApprovalAuthority,
    DecisionError,
    authorised_client_ids,
    compute_approval_authority,
    current_client_ids,
    decidable_employee_ids,
    employee_display_name,
    resolve_request_authority,
    resolve_unknown,
    submit_decision,
)
from app.services.leave_approval_provenance import (
    Viewer,
    history_for_request,
    is_synthetic,
    provenance_for_requests,
)
from app.services.leave_approval_synthetic import (
    SYNTHETIC_CLIENT_NAME,
    SimulatedBambooClient,
    SyntheticRefused,
    cleanup_synthetic_data,
    seed_synthetic_data,
    synthetic_refusal,
)
from app.services.notifications.leave_approval_inbox import resolve_inbox_items

router = APIRouter(prefix="/leave/approvals", tags=["leave-approvals"])

PAGE_SIZE = 10
HISTORY_WINDOW_DAYS = 90
_STATUS_FILTERS = {
    "pending": ("requested",),
    "approved": ("approved",),
    "rejected": ("denied", "declined"),
    "cancelled": ("canceled", "cancelled", "superceded", "superseded"),
}


def get_leave_approval_bamboo_client(
    settings: Settings = Depends(get_settings),
) -> Iterator[BambooHRClient | None]:
    """Overridable in tests. None when BambooHR is not configured here."""
    if not settings.bamboo_company_domain or not settings.bamboo_api_key:
        yield None
        return
    client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
    try:
        yield client
    finally:
        client.close()


def _require_enabled(settings: Settings) -> None:
    if not settings.leave_approval_ui_enabled:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _error(code: str, http_status: int, message: str, request: LeaveApprovalRow | None = None) -> HTTPException:
    detail: dict = {"error_code": code, "message": message}
    if request is not None:
        detail["request"] = request.model_dump(mode="json")
    return HTTPException(status_code=http_status, detail=detail)


def _display_status(request: LeaveRequest, latest: LeaveApprovalDecision | None) -> str:
    if latest is not None and latest.state == STATE_SUBMITTING:
        return "processing"
    if latest is not None and latest.state == STATE_UNKNOWN:
        return "confirmation_pending"
    s = (request.status or "").lower()
    if s == STATUS_REQUESTED:
        return "submission_failed" if latest is not None and latest.state == STATE_FAILED else "pending_approval"
    if s == "approved":
        return "approved"
    if s in ("denied", "declined"):
        return "rejected"
    return "cancelled"


def _latest_decisions(db: Session, request_ids: list[uuid.UUID]) -> dict[uuid.UUID, LeaveApprovalDecision]:
    if not request_ids:
        return {}
    out: dict[uuid.UUID, LeaveApprovalDecision] = {}
    rows = (
        db.query(LeaveApprovalDecision)
        .filter(LeaveApprovalDecision.leave_request_id.in_(request_ids))
        .order_by(LeaveApprovalDecision.decided_at)
        .all()
    )
    for row in rows:
        out[row.leave_request_id] = row
    return out


def _decision_out(
    db: Session, request: LeaveRequest, latest: LeaveApprovalDecision | None
) -> ApprovalDecisionOut | None:
    final = (request.status or "").lower() != STATUS_REQUESTED
    if latest is not None and latest.state == STATE_CONFIRMED:
        # The final status is confirmed; the ACTOR only when the ledger holds
        # positive evidence (see app/services/leave_approval.py).
        if latest.actor_attribution == ATTRIBUTION_PORTAL:
            # v2.29.0: the immutable snapshot, never the user's current name.
            # v2.30.0: a backfilled snapshot (or a fallback to the current
            # users record) is flagged as not verified.
            actor_name = latest.actor_name
            verified = (latest.actor_snapshot_source or SNAPSHOT_CAPTURED) != SNAPSHOT_BACKFILLED
            if not actor_name:
                actor = db.get(User, latest.actor_user_id)
                actor_name = (actor.display_name or actor.email) if actor else None
                verified = False
            return ApprovalDecisionOut(
                decision=latest.decision,
                state=latest.state,
                actor_name=actor_name or None,
                decided_at=latest.completed_at or latest.decided_at,
                source="portal",
                outcome_confirmed=True,
                actor_confirmed=True,
                actor_verified=verified,
            )
        return ApprovalDecisionOut(
            decision=latest.decision,
            state=latest.state,
            decided_at=request.bamboo_updated_at or latest.completed_at,
            source="bamboohr_sync",
            outcome_confirmed=True,
            actor_confirmed=False,
            portal_attempted=True,
        )
    if latest is not None and latest.state in (*ACTIVE_STATES, STATE_FAILED) and not final:
        return ApprovalDecisionOut(decision=latest.decision, state=latest.state, decided_at=latest.decided_at,
                                   error_code=latest.error_category or None)
    if final and request.status in ("approved", "denied", "declined"):
        return ApprovalDecisionOut(source="bamboohr_sync", decided_at=request.bamboo_updated_at,
                                   outcome_confirmed=True, actor_confirmed=False)
    return None


def _clients_out(
    db: Session, authority: ApprovalAuthority, request: LeaveRequest, current: set[uuid.UUID]
) -> tuple[ApprovalClientOut | None, list[ApprovalClientOut]]:
    """(primary client, every authorised CURRENT client by name). Resolved from
    the employee's current client assignments - the same source the rest of
    the Leave area uses - never from LeaveRequest.client_id, which is often
    NULL and may be stale. Nothing is written back."""
    ids = authorised_client_ids(authority, request.employee_id, current)
    if not ids:
        return None, []
    clients = db.query(Client).filter(Client.id.in_(ids)).order_by(Client.name).all()
    out = [ApprovalClientOut(id=c.id, name=c.name) for c in clients]
    ctx = authority.client_context(request.employee_id, current, preferred=request.client_id)
    primary = next((c for c in out if ctx and c.id == ctx[0]), out[0] if out else None)
    return primary, out


def _viewer(authority: ApprovalAuthority) -> Viewer:
    """Internal (emails, roles, BambooHR identities) only for the Super
    Administrator; a customer sees portal approver NAMES under its own clients."""
    return Viewer(internal=authority.is_super, client_ids=frozenset(authority.per_client))


def _row(
    db: Session,
    authority: ApprovalAuthority,
    request: LeaveRequest,
    latest: LeaveApprovalDecision | None,
    *,
    read_only: bool,
    settings: Settings | None = None,
    with_history: bool = False,
) -> LeaveApprovalRow:
    employee = db.get(Employee, request.employee_id)
    leave_type = db.get(LeaveType, request.leave_type_id)
    current = current_client_ids(db, request.employee_id)
    display = _display_status(request, latest)
    synthetic = is_synthetic(request.bamboo_request_id)
    if settings is None:
        decidable_here = True
    elif synthetic:
        decidable_here = synthetic_refusal(settings) is None
    else:
        # Write-back off: real requests are shown but never actionable.
        decidable_here = bool(settings.bamboo_leave_writeback_enabled)
    can_act = (
        not read_only
        and (request.status or "").lower() == STATUS_REQUESTED
        and display in ("pending_approval", "submission_failed")
        and decidable_here
    )
    viewer = _viewer(authority)
    prov = provenance_for_requests(db, [request], viewer).get(request.id)
    primary, clients = _clients_out(db, authority, request, current)
    return LeaveApprovalRow(
        id=request.id,
        bamboo_request_id=request.bamboo_request_id,
        employee_id=request.employee_id,
        employee_name=employee_display_name(employee) if employee else "",
        has_photo=bool(employee and employee.photo_url),
        client=primary,
        clients=clients,
        leave_type=leave_type.name if leave_type else "",
        start_date=request.start_date,
        end_date=request.end_date,
        amount=float(request.amount or 0),
        units=request.units or "hours",
        submitted_at=request.bamboo_created_at,
        status=(request.status or "").lower(),
        display_status=display,
        request_version=request.request_version or "",
        can_act=can_act,
        decision=_decision_out(db, request, latest),
        provenance=prov.as_dict() if prov else None,
        history=history_for_request(db, request, viewer) if with_history else None,
        synthetic=synthetic,
    )


def _context(
    db: Session, settings: Settings, real_user: User, effective_user: User, session: ViewAsSession | None
) -> tuple[ApprovalAuthority, bool]:
    read_only = session is not None
    authority = compute_approval_authority(db, effective_user if read_only else real_user, settings)
    return authority, read_only


def _authorised_employee_ids(
    db: Session, authority: ApprovalAuthority, client_id: uuid.UUID | None
) -> set[uuid.UUID]:
    ids = decidable_employee_ids(db, authority) or set()
    if client_id is None:
        return ids
    in_client = {
        r[0]
        for r in db.query(EmployeeClientAssignment.employee_id).filter(
            EmployeeClientAssignment.client_id == client_id, EmployeeClientAssignment.status == "CURRENT"
        )
    }
    if authority.is_super:
        return ids & in_client
    if client_id not in authority.per_client:
        return set()
    return ids & in_client & authority.per_client[client_id][1]


def _history_cutoff() -> datetime:
    return datetime.now(UTC) - timedelta(days=HISTORY_WINDOW_DAYS)


def _changed_at():
    return func.coalesce(LeaveRequest.bamboo_updated_at, LeaveRequest.updated_at)


@router.get("", response_model=LeaveApprovalListOut)
def list_leave_approvals(
    status_filter: str = Query(
        default="pending", alias="status", pattern="^(pending|approved|rejected|cancelled|all)$"
    ),
    q: str | None = Query(default=None, max_length=100),
    leave_type: str | None = Query(default=None, max_length=128),
    date_from: date | None = None,
    date_to: date | None = None,
    client_id: uuid.UUID | None = None,
    page: int = Query(default=1, ge=1, le=10_000),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    effective_user: User = Depends(get_effective_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> LeaveApprovalListOut:
    _require_enabled(settings)
    authority, read_only = _context(db, settings, real_user, effective_user, session)
    if not authority.has_any:
        raise _error("not_authorised", 403, "You are not authorised to review team member leave requests.")

    base_ids = _authorised_employee_ids(db, authority, None)
    scoped_ids = _authorised_employee_ids(db, authority, client_id)

    def base_query(ids: set[uuid.UUID]):
        if not ids:
            return db.query(LeaveRequest).filter(False)
        return db.query(LeaveRequest).filter(LeaveRequest.employee_id.in_(ids))

    cutoff = _history_cutoff()
    # v2.30.0: genuine counts never include synthetic test requests; those
    # are reported separately (clearly labelled) below.
    summary_q = base_query(scoped_ids).filter(~LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX))
    syn_q = base_query(scoped_ids).filter(LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX))
    summary = LeaveApprovalSummary(
        pending=summary_q.filter(LeaveRequest.status == STATUS_REQUESTED).count(),
        approved=summary_q.filter(LeaveRequest.status == "approved", _changed_at() >= cutoff).count(),
        rejected=summary_q.filter(
            LeaveRequest.status.in_(_STATUS_FILTERS["rejected"]), _changed_at() >= cutoff
        ).count(),
        history_window_days=HISTORY_WINDOW_DAYS,
        synthetic_pending=syn_q.filter(LeaveRequest.status == STATUS_REQUESTED).count(),
        synthetic_approved=syn_q.filter(LeaveRequest.status == "approved", _changed_at() >= cutoff).count(),
        synthetic_rejected=syn_q.filter(
            LeaveRequest.status.in_(_STATUS_FILTERS["rejected"]), _changed_at() >= cutoff
        ).count(),
    )

    query = base_query(scoped_ids).join(Employee, Employee.id == LeaveRequest.employee_id)
    if status_filter != "all":
        query = query.filter(LeaveRequest.status.in_(_STATUS_FILTERS[status_filter]))
    if status_filter != "pending":
        query = query.filter(or_(LeaveRequest.status == STATUS_REQUESTED, _changed_at() >= cutoff))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(Employee.preferred_name).like(like),
                func.lower(Employee.display_name).like(like),
                func.lower(Employee.first_name).like(like),
                func.lower(Employee.last_name).like(like),
            )
        )
    if leave_type:
        query = query.join(LeaveType, LeaveType.id == LeaveRequest.leave_type_id).filter(
            LeaveType.name == leave_type
        )
    if date_from:
        query = query.filter(LeaveRequest.end_date >= date_from)
    if date_to:
        query = query.filter(LeaveRequest.start_date <= date_to)

    total = query.count()
    if status_filter == "pending":
        query = query.order_by(LeaveRequest.start_date.asc(), LeaveRequest.id)
    else:
        query = query.order_by(_changed_at().desc(), LeaveRequest.id)
    page_rows = query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE).all()
    latest = _latest_decisions(db, [r.id for r in page_rows])

    # Client filter options: the Super Administrator sees every client with an
    # eligible employee; a customer only their own authorised clients.
    if authority.is_super:
        client_ids = {
            r[0]
            for r in db.query(EmployeeClientAssignment.client_id).filter(
                EmployeeClientAssignment.status == "CURRENT",
                EmployeeClientAssignment.employee_id.in_(base_ids or {uuid.UUID(int=0)}),
            )
        }
    else:
        client_ids = {cid for cid, (_, ids) in authority.per_client.items() if ids}
    clients = (
        db.query(Client).filter(Client.id.in_(client_ids)).order_by(Client.name).all() if client_ids else []
    )
    type_names = sorted(
        {
            r[0]
            for r in db.query(LeaveType.name)
            .join(LeaveRequest, LeaveRequest.leave_type_id == LeaveType.id)
            .filter(LeaveRequest.employee_id.in_(base_ids or {uuid.UUID(int=0)}))
        }
    )

    return LeaveApprovalListOut(
        rows=[_row(db, authority, r, latest.get(r.id), read_only=read_only, settings=settings) for r in page_rows],
        total=total,
        page=page,
        page_size=PAGE_SIZE,
        summary=summary,
        read_only=read_only,
        is_global=authority.is_super,
        clients=[ApprovalClientOut(id=c.id, name=c.name) for c in clients],
        leave_types=type_names,
        writeback_enabled=bool(settings.bamboo_leave_writeback_enabled),
        synthetic_enabled=synthetic_refusal(settings) is None,
    )


@router.get("/count", response_model=LeaveApprovalCountOut)
def count_leave_approvals(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> LeaveApprovalCountOut:
    """Actionable pending count for the Leave nav badge and the Dashboard tile.
    Always 0 during View-As (no actionable indicators while impersonating)."""
    if not settings.leave_approval_ui_enabled:
        return LeaveApprovalCountOut(enabled=False, pending=0)
    if session is not None:
        return LeaveApprovalCountOut(enabled=True, pending=0)
    authority = compute_approval_authority(db, real_user, settings)
    if not authority.has_any:
        return LeaveApprovalCountOut(enabled=True, pending=0)
    ids = decidable_employee_ids(db, authority) or set()
    if not ids:
        return LeaveApprovalCountOut(enabled=True, pending=0)
    pending_q = db.query(LeaveRequest.id).filter(
        LeaveRequest.employee_id.in_(ids), LeaveRequest.status == STATUS_REQUESTED
    )
    # v2.30.0: the badge / Dashboard tile count genuine requests only.
    synthetic_pending = pending_q.filter(LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX)).count()
    pending_requests = pending_q.filter(~LeaveRequest.bamboo_request_id.startswith(SYNTHETIC_PREFIX)).all()
    request_ids = [r[0] for r in pending_requests]
    in_flight = set()
    if request_ids:
        in_flight = {
            r[0]
            for r in db.query(LeaveApprovalDecision.leave_request_id).filter(
                LeaveApprovalDecision.leave_request_id.in_(request_ids),
                LeaveApprovalDecision.state.in_(ACTIVE_STATES),
            )
        }
    return LeaveApprovalCountOut(
        enabled=True, pending=len(set(request_ids) - in_flight), synthetic_pending=synthetic_pending
    )


def _load_authorised(
    db: Session, authority: ApprovalAuthority, request_id: uuid.UUID
) -> tuple[LeaveRequest, uuid.UUID | None, str]:
    request = db.get(LeaveRequest, request_id)
    if request is None:
        raise _error("not_found", 404, "Leave request not found.")
    resolved = resolve_request_authority(db, authority, request)
    if resolved is None:
        raise _error("not_found", 404, "Leave request not found.")
    _employee, client_id, kind = resolved
    return request, client_id, kind


@router.get("/{request_id}", response_model=LeaveApprovalRow)
def get_leave_approval(
    request_id: uuid.UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    effective_user: User = Depends(get_effective_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> LeaveApprovalRow:
    _require_enabled(settings)
    authority, read_only = _context(db, settings, real_user, effective_user, session)
    if not authority.has_any:
        raise _error("not_authorised", 403, "You are not authorised to review team member leave requests.")
    request, _client_id, _kind = _load_authorised(db, authority, request_id)
    latest = _latest_decisions(db, [request.id]).get(request.id)
    return _row(db, authority, request, latest, read_only=read_only, settings=settings, with_history=True)


def _require_actionable_caller(
    db: Session, settings: Settings, real_user: User, session: ViewAsSession | None
) -> ApprovalAuthority:
    _require_enabled(settings)
    if session is not None:
        raise _error("view_as_read_only", 403, "Leave decisions are not available while viewing as another user.")
    authority = compute_approval_authority(db, real_user, settings)
    if not authority.has_any:
        raise _error("not_authorised", 403, "You are not authorised to approve or reject team member leave.")
    return authority


def _settle_inbox(db: Session, request: LeaveRequest) -> None:
    """v2.31.0: once a request is no longer actionable, every approver's
    in-app notification for it becomes resolved. Best effort - a failure here
    never affects the decision (the next sync / read resolves it anyway)."""
    try:
        if resolve_inbox_items(db, request_ids={request.id}):
            db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


@router.post("/{request_id}/decision", response_model=LeaveDecisionOut)
def decide_leave_request(
    request_id: uuid.UUID,
    body: LeaveDecisionIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
    bamboo: BambooHRClient | None = Depends(get_leave_approval_bamboo_client),
):
    authority = _require_actionable_caller(db, settings, real_user, session)
    request, client_id, kind = _load_authorised(db, authority, request_id)

    def current_row() -> LeaveApprovalRow:
        db.refresh(request)
        return _row(db, authority, request, _latest_decisions(db, [request.id]).get(request.id), read_only=False,
                    settings=settings, with_history=True)

    if (request.status or "").lower() != STATUS_REQUESTED:
        raise _error("already_handled", 409, "This request has already been handled.", current_row())
    synthetic = is_synthetic(request.bamboo_request_id)
    if synthetic:
        # Never the real client: a SYN- request only ever meets the simulator.
        bamboo = SimulatedBambooClient(db)
    elif bamboo is None:
        raise _error("bamboo_not_configured", 503, "BambooHR is not configured in this environment.")
    client = db.get(Client, client_id) if client_id else None
    try:
        outcome = submit_decision(
            db,
            client=bamboo,
            settings=settings,
            request=request,
            actor=real_user,
            client_id=client_id,
            client_name=client.name if client else "",
            authority_kind=kind,
            decision=body.decision,
            note=(body.note or "").strip(),
            request_version=body.request_version,
        )
    except DecisionError as exc:
        db.commit()
        _settle_inbox(db, request)
        raise _error(exc.code, exc.http_status, exc.message, current_row()) from None
    db.commit()
    _settle_inbox(db, request)
    row = current_row()
    if outcome.state == STATE_CONFIRMED and synthetic:
        verb = "approved" if body.decision == "approve" else "rejected"
        message = f"Synthetic test request {verb}. Synthetic test - BambooHR not changed."
    elif outcome.state == STATE_CONFIRMED:
        verb = "approved" if body.decision == "approve" else "rejected"
        message = f"Leave request {verb}. BambooHR has been updated."
    else:
        message = "BambooHR has not yet confirmed this decision. We will check again - do not resubmit."
    payload = LeaveDecisionOut(state=outcome.state, code=outcome.code, message=message, request=row)
    return JSONResponse(status_code=outcome.http_status, content=payload.model_dump(mode="json"))


@router.post("/{request_id}/check-status", response_model=LeaveApprovalRow)
def check_leave_decision_status(
    request_id: uuid.UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
    bamboo: BambooHRClient | None = Depends(get_leave_approval_bamboo_client),
) -> LeaveApprovalRow:
    authority = _require_actionable_caller(db, settings, real_user, session)
    request, _client_id, _kind = _load_authorised(db, authority, request_id)
    if is_synthetic(request.bamboo_request_id):
        bamboo = SimulatedBambooClient(db)
    if bamboo is None:
        raise _error("bamboo_not_configured", 503, "BambooHR is not configured in this environment.")
    try:
        resolve_unknown(db, bamboo, request)
    except Exception as exc:
        db.rollback()
        raise _error("bamboo_unavailable", 503, "BambooHR could not be reached. Try again shortly.") from exc
    db.commit()
    _settle_inbox(db, request)
    db.refresh(request)
    return _row(db, authority, request, _latest_decisions(db, [request.id]).get(request.id), read_only=False,
                    settings=settings, with_history=True)


# --------------------------------------------------------------------------- #
# Synthetic DEV acceptance-test data (v2.29.0) - Portal Administrator only    #
# --------------------------------------------------------------------------- #
def _require_synthetic_admin(real_user: User, session: ViewAsSession | None, db: Session) -> None:
    from app.models.rbac import ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR
    from app.services.permissions import compute_permissions

    if session is not None:
        raise _error("view_as_read_only", 403, "Not available while viewing as another user.")
    roles = compute_permissions(db, real_user).roles
    if not (ROLE_PORTAL_ADMINISTRATOR in roles or ROLE_PORTAL_SUPER_ADMINISTRATOR in roles):
        raise _error("not_authorised", 403, "Only a Portal Administrator can manage synthetic test data.")


@router.post("/synthetic/seed", response_model=SyntheticSeedOut)
def seed_synthetic(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> SyntheticSeedOut:
    """Creates the "[Synthetic] Leave Approval Demo" data set (idempotent).
    404 unless synthetic data is allowed here (never in uat/prod)."""
    if synthetic_refusal(settings):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    _require_synthetic_admin(real_user, session, db)
    try:
        result = seed_synthetic_data(db, settings, actor=real_user)
    except SyntheticRefused:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found") from None
    record_audit_event(
        db, actor_user_id=real_user.id, action="leave_approval.synthetic_seeded",
        correlation_id=str(uuid.uuid4()), target_type="client", target_id=str(result.client_id),
        details={"synthetic": True, "employees": result.employees, "requests": result.requests,
                 "created": result.created},
        commit=False,
    )
    db.commit()
    return SyntheticSeedOut(client_id=result.client_id, client_name=SYNTHETIC_CLIENT_NAME,
                            employees=result.employees, requests=result.requests, created=result.created)


@router.delete("/synthetic", response_model=SyntheticCleanupOut)
def cleanup_synthetic(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    real_user: User = Depends(get_current_user),
    session: ViewAsSession | None = Depends(get_active_view_as_session),
) -> SyntheticCleanupOut:
    """Removes every synthetic row. Allowed outside uat/prod even when the
    flag is off, so leftovers can always be cleaned up."""
    if synthetic_refusal(settings) == "synthetic_refused_in_environment":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    _require_synthetic_admin(real_user, session, db)
    removed = cleanup_synthetic_data(db, settings)
    record_audit_event(
        db, actor_user_id=real_user.id, action="leave_approval.synthetic_cleaned_up",
        correlation_id=str(uuid.uuid4()), details={"synthetic": True, "removed": removed}, commit=False,
    )
    db.commit()
    return SyntheticCleanupOut(removed=removed)
