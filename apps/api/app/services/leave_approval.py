"""
Team Member Leave Approval (v2.28.0, CP-03).

The Customer Portal is an ADDITIONAL, optional approval channel for Front of
House team member leave. The native BambooHR approval workflow is untouched;
BambooHR is always the source of truth for a request's status. A portal
decision is FINAL: it is submitted with ``bypass=true``.

This module owns:

* ``compute_approval_authority`` - WHO may decide WHICH requests. Super
  Administrator (role ``portal_super_administrator``): every eligible Front of
  House request, any client. Otherwise only the caller's own ACTIVE external
  relationships: Client User / Client Manager (client-wide) -> the client's
  current employees; Client Manager (team-scoped) -> its effective team
  (portal selections + BambooHR client-manager links - active Hide
  exclusions); derived Client Manager grant -> its BambooHR team. Ordinary
  Portal Administrator, Diji CS, Business Partner and Organisation-wide
  Viewer confer nothing. Client ids from the browser are never trusted.
* eligibility (``app/services/employee_eligibility.py`` is the only Back of
  House rule; NULL department is never eligible).
* the decision state machine and reconciliation. A POST to BambooHR is made
  at most once per ledger row and never retried automatically; an uncertain
  outcome becomes ``unknown`` and is resolved only by READING BambooHR.
  Attribution of a BambooHR outcome to a portal user comes only from this
  module's own ledger, never from BambooHR's lastChangedByUserId alone.

Outcome vs actor
----------------
"The request reached the decision's final status" (``state`` confirmed) and
"the portal user caused it" (``actor_attribution``) are recorded separately.
A matching final status is NOT proof the portal caused it - someone may have
made the same decision natively in BambooHR. ``actor_attribution`` is
``portal`` only when (a) BambooHR answered this row's own POST with a
definitive 2xx, or (b) after an ambiguous write, the live request's manager
note carries this row's unique portal reference (``Ref CP-<12 hex>``, derived
from the row's random correlation id, written by our POST and by nothing
else). Otherwise a matching final
status is recorded as confirmed with attribution ``unconfirmed`` and shown
as "Observed via BambooHR sync - approval source unverified" (v2.30.0).

Reconciliation policy (ambiguous outcomes)
------------------------------------------
An ``unknown`` row keeps the request's in-flight key, so NO new portal
decision can be submitted for the request while it exists. It settles:

* to ``confirmed`` as soon as any read shows the decision's final status
  (attribution as above);
* to ``superseded`` as soon as any read shows a different non-requested
  status (decided elsewhere - never attributed);
* to ``failed`` (which releases the key and allows a fresh, re-reviewed
  attempt) ONLY when ALL of these hold - one GET that still shows
  ``requested`` right after an ambiguous write proves nothing, because
  BambooHR may still be applying it:
    1. at least ``UNKNOWN_QUIET_PERIOD`` has elapsed since the decision;
    2. at least ``UNKNOWN_MIN_PENDING_READS`` reads, each at least
       ``UNKNOWN_READ_SPACING`` after the previous counted one, showed the
       request still ``requested``;
    3. at least one of those reads came from a later BambooHR sync run
       (independent of the user's own check-status calls);
    4. every counted read saw the SAME request version (BambooHR
       ``updated`` and the reviewed fields unchanged). A changed version
       restarts the count.
  Until then the row stays ``unknown`` ("confirmation pending"); the
  request can always still be decided natively in BambooHR.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations.bamboo.client import (
    BambooHRClient,
    BambooHRError,
    BambooHRWriteError,
    BambooHRWriteOutcomeUnknown,
)
from app.integrations.bamboo.time_off import (
    FINAL_STATUS_FOR_DECISION,
    STATUS_REQUESTED,
    ParsedTimeOffRequest,
    as_utc,
    parse_time_off_row,
)
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, CLIENT_WIDE, STATUS_ACTIVE, UserClientAssignment
from app.models.derived_access import GRANT_ACTIVE, KIND_CLIENT_MANAGER, DerivedAccessGrant
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveRequest
from app.models.leave_approval import (
    ACTIVE_STATES,
    ATTRIBUTION_PORTAL,
    ATTRIBUTION_UNCONFIRMED,
    ORIGIN_CUSTOMER_PORTAL,
    STATE_CONFIRMED,
    STATE_FAILED,
    STATE_SUBMITTING,
    STATE_SUPERSEDED,
    STATE_UNKNOWN,
    SYNTHETIC_PREFIX,
    LeaveApprovalDecision,
)
from app.models.rbac import ROLE_PORTAL_SUPER_ADMINISTRATOR
from app.models.user import User
from app.repositories.rbac import active_role_keys_for_user
from app.services.audit import record_audit_event
from app.services.derived_access_config import resolve_effective_config
from app.services.display_name import resolve_display_name
from app.services.employee_eligibility import is_confirmed_front_of_house
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.scope import (
    _bamboo_client_manager_employee_ids,
    _current_employee_ids_for_client,
    _hidden_team_member_employee_ids,
    _team_scoped_employee_ids,
    compute_scope,
    internal_bench_client_ids,
    resolve_team_scoped_employee_ids,
)

logger = logging.getLogger(__name__)

AUTHORITY_SUPER = "super_administrator"
AUTHORITY_CLIENT_MANAGER = "client_manager"
AUTHORITY_CLIENT_USER = "client_user"
AUTHORITY_DERIVED_CLIENT_MANAGER = "derived_client_manager"
_AUTHORITY_RANK = {AUTHORITY_CLIENT_MANAGER: 3, AUTHORITY_CLIENT_USER: 2, AUTHORITY_DERIVED_CLIENT_MANAGER: 1}

# A `submitting` row older than this is a crashed request, not an in-flight one.
SUBMITTING_STALE_AFTER = timedelta(minutes=10)

# Ambiguous-outcome reconciliation policy (see module docstring).
UNKNOWN_QUIET_PERIOD = timedelta(minutes=30)
UNKNOWN_MIN_PENDING_READS = 3
UNKNOWN_READ_SPACING = timedelta(minutes=5)
READ_SOURCE_LIVE = "live"
READ_SOURCE_SYNC = "sync"


# --------------------------------------------------------------------------- #
# Authority                                                                   #
# --------------------------------------------------------------------------- #
@dataclass
class ApprovalAuthority:
    user_id: uuid.UUID | None
    is_super: bool = False
    # client_id -> (authority kind, employee ids this caller may decide for)
    per_client: dict[uuid.UUID, tuple[str, set[uuid.UUID]]] = field(default_factory=dict)

    @property
    def has_any(self) -> bool:
        return self.is_super or any(ids for _, ids in self.per_client.values())

    def employee_ids(self) -> set[uuid.UUID]:
        out: set[uuid.UUID] = set()
        for _, ids in self.per_client.values():
            out |= ids
        return out

    def client_context(
        self, employee_id: uuid.UUID, current_client_ids: set[uuid.UUID], preferred: uuid.UUID | None = None
    ) -> tuple[uuid.UUID | None, str] | None:
        """The (client, authority) this caller acts under for an employee, or
        None when not authorised. Only CURRENT client assignments count."""
        matches = [
            (cid, kind)
            for cid, (kind, ids) in self.per_client.items()
            if cid in current_client_ids and employee_id in ids
        ]
        if matches:
            matches.sort(key=lambda m: (m[0] != preferred, -_AUTHORITY_RANK.get(m[1], 0)))
            return matches[0]
        if self.is_super:
            return (preferred if preferred in current_client_ids else None, AUTHORITY_SUPER)
        return None


def _merge(per_client: dict, client_id: uuid.UUID, kind: str, ids: set[uuid.UUID]) -> None:
    if client_id in per_client:
        old_kind, old_ids = per_client[client_id]
        best = old_kind if _AUTHORITY_RANK.get(old_kind, 0) >= _AUTHORITY_RANK.get(kind, 0) else kind
        per_client[client_id] = (best, old_ids | ids)
    else:
        per_client[client_id] = (kind, set(ids))


def compute_approval_authority(db: Session, user: User, settings: Settings | None = None) -> ApprovalAuthority:
    settings = settings or get_settings()
    authority = ApprovalAuthority(user_id=user.id)
    if not user.is_active:
        return authority
    if ROLE_PORTAL_SUPER_ADMINISTRATOR in active_role_keys_for_user(db, user.id):
        authority.is_super = True

    bench = internal_bench_client_ids(db)
    team_assignment_by_client: dict[uuid.UUID, uuid.UUID] = {}
    assignments = (
        db.query(UserClientAssignment)
        .filter(
            UserClientAssignment.user_id == user.id,
            UserClientAssignment.status == STATUS_ACTIVE,
            UserClientAssignment.assignment_type.in_((CLIENT_USER, CLIENT_MANAGER)),
        )
        .all()
    )
    for a in assignments:
        if a.client_id in bench:
            continue
        if a.assignment_type == CLIENT_USER:
            _merge(authority.per_client, a.client_id, AUTHORITY_CLIENT_USER,
                   _current_employee_ids_for_client(db, a.client_id))
        elif a.manager_scope == CLIENT_WIDE:
            _merge(authority.per_client, a.client_id, AUTHORITY_CLIENT_MANAGER,
                   _current_employee_ids_for_client(db, a.client_id))
        else:
            team_assignment_by_client[a.client_id] = a.id
            ids = resolve_team_scoped_employee_ids(
                db,
                client_id=a.client_id,
                email_normalized=user.email_normalized,
                portal_selected_employee_ids=_team_scoped_employee_ids(db, a.id),
                user_client_assignment_id=a.id,
            )
            _merge(authority.per_client, a.client_id, AUTHORITY_CLIENT_MANAGER, ids)

    if resolve_effective_config(db, settings).read_enabled and user.derived_access_quarantined_at is None:
        grants = (
            db.query(DerivedAccessGrant)
            .filter(
                DerivedAccessGrant.user_id == user.id,
                DerivedAccessGrant.status == GRANT_ACTIVE,
                DerivedAccessGrant.kind == KIND_CLIENT_MANAGER,
            )
            .all()
        )
        for grant in grants:
            if grant.client_id is None or grant.client_id in bench:
                continue
            ids = _bamboo_client_manager_employee_ids(
                db, email_normalized=user.email_normalized, client_id=grant.client_id
            )
            # Dual coverage: an active Hide on the portal relationship for the
            # same client applies to the derived source too (same rule as scope).
            if grant.client_id in team_assignment_by_client:
                ids -= _hidden_team_member_employee_ids(db, team_assignment_by_client[grant.client_id])
            _merge(authority.per_client, grant.client_id, AUTHORITY_DERIVED_CLIENT_MANAGER, ids)

    if authority.per_client:
        # Never wider than what the caller may SEE (this is where any
        # visibility rule, e.g. the Back of House exclusion, also applies).
        scope = compute_scope(db, user, settings=settings)
        if not scope.unrestricted:
            visible = set(scope.visible_employee_ids)
            authority.per_client = {
                cid: (kind, ids & visible) for cid, (kind, ids) in authority.per_client.items()
            }
    return authority


def can_approve_leave(db: Session, user: User, settings: Settings | None = None) -> bool:
    """The functional capability (mirrors `leave.approve`): UI flag on and any authority."""
    settings = settings or get_settings()
    if not settings.leave_approval_ui_enabled:
        return False
    return compute_approval_authority(db, user, settings).has_any


# --------------------------------------------------------------------------- #
# Eligibility                                                                 #
# --------------------------------------------------------------------------- #
def current_client_ids(db: Session, employee_id: uuid.UUID) -> set[uuid.UUID]:
    rows = (
        db.query(EmployeeClientAssignment.client_id)
        .filter(EmployeeClientAssignment.employee_id == employee_id, EmployeeClientAssignment.status == "CURRENT")
        .all()
    )
    return {r[0] for r in rows}


def employee_display_name(employee: Employee) -> str:
    return resolve_display_name(
        employee.preferred_name, employee.display_name, employee.first_name, employee.last_name
    )


def employee_is_eligible(employee: Employee | None) -> bool:
    """Active and confirmed Front of House (NULL department is never eligible)."""
    return (
        employee is not None
        and employee.status == ACTIVE_STATUS_CANONICAL
        and is_confirmed_front_of_house(employee.department)
    )


def eligible_employee_ids(db: Session) -> set[uuid.UUID]:
    rows = db.query(Employee.id, Employee.department).filter(Employee.status == ACTIVE_STATUS_CANONICAL).all()
    return {emp_id for emp_id, dept in rows if is_confirmed_front_of_house(dept)}


def decidable_employee_ids(db: Session, authority: ApprovalAuthority) -> set[uuid.UUID] | None:
    """Eligible employees this authority covers; None = every eligible employee (Super)."""
    eligible = eligible_employee_ids(db)
    if authority.is_super:
        return eligible
    return authority.employee_ids() & eligible


def authorised_client_ids(
    authority: ApprovalAuthority, employee_id: uuid.UUID, current: set[uuid.UUID]
) -> set[uuid.UUID]:
    """The employee's CURRENT clients this caller may see the request under:
    every current client for the Super Administrator, otherwise only the
    caller's own authorised clients. Never derived from the (often NULL,
    possibly stale) LeaveRequest.client_id."""
    if authority.is_super:
        return set(current)
    return {cid for cid, (_, ids) in authority.per_client.items() if cid in current and employee_id in ids}


def resolve_request_authority(
    db: Session, authority: ApprovalAuthority, request: LeaveRequest
) -> tuple[Employee, uuid.UUID | None, str] | None:
    """(employee, client context, authority kind) when this caller may act on the
    request's employee - else None (callers answer 404, never leaking existence)."""
    employee = db.get(Employee, request.employee_id)
    if not employee_is_eligible(employee):
        return None
    ctx = authority.client_context(employee.id, current_client_ids(db, employee.id), preferred=request.client_id)
    if ctx is None:
        return None
    return employee, ctx[0], ctx[1]


# --------------------------------------------------------------------------- #
# Write-back guard                                                            #
# --------------------------------------------------------------------------- #
def writeback_test_request_ids(settings: Settings) -> set[str]:
    raw = settings.bamboo_leave_writeback_test_request_ids or ""
    return {part.strip() for part in raw.split(",") if part.strip()}


def writeback_refusal(settings: Settings, bamboo_request_id: str) -> str | None:
    """None when a real BambooHR write may be attempted for this request id."""
    if not settings.bamboo_leave_writeback_enabled:
        return "writeback_disabled"
    allowed = writeback_test_request_ids(settings)
    if (settings.environment or "").strip().lower() != "prod":
        if str(bamboo_request_id) not in allowed:
            return "writeback_not_permitted_for_request"
    elif allowed and str(bamboo_request_id) not in allowed:
        return "writeback_not_permitted_for_request"
    return None


# --------------------------------------------------------------------------- #
# Decision state machine                                                      #
# --------------------------------------------------------------------------- #
class DecisionError(Exception):
    def __init__(self, code: str, http_status: int, message: str, *, decision_id: uuid.UUID | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.http_status = http_status
        self.message = message
        self.decision_id = decision_id


@dataclass
class DecisionOutcome:
    state: str
    decision: LeaveApprovalDecision
    code: str = ""
    http_status: int = 200


def apply_live_to_request(request: LeaveRequest, live: ParsedTimeOffRequest) -> None:
    """Refresh the local mirror from an authoritative live read (never older data)."""
    stored = as_utc(request.bamboo_updated_at)
    if stored is not None and live.updated_at is not None and live.updated_at < stored:
        return
    request.status = live.status
    if live.start_date:
        request.start_date = live.start_date
    if live.end_date:
        request.end_date = live.end_date
    request.amount = live.amount
    request.units = live.units
    if live.created_at:
        request.bamboo_created_at = live.created_at
    if live.updated_at:
        request.bamboo_updated_at = live.updated_at
    request.bamboo_last_changed_by = live.last_changed_by or None
    request.approve_action = live.approve_action
    request.bypass_action = live.bypass_action
    request.request_version = live.version


def _audit(db: Session, row: LeaveApprovalDecision, action: str, extra: dict | None = None) -> None:
    details = {
        "decision": row.decision,
        "state": row.state,
        "bamboo_request_id": row.bamboo_request_id,
        "employee_id": str(row.employee_id),
        "client_id": str(row.client_id) if row.client_id else None,
        "actor_authority": row.actor_authority,
        "bamboo_http_status": row.bamboo_http_status,
        "error_category": row.error_category,
        "confirmed_bamboo_status": row.confirmed_bamboo_status,
        "note_present": bool(row.note),
        # v2.29.0 provenance (snapshot taken before the BambooHR call).
        "origin": row.origin,
        "actor_name": row.actor_name,
        "actor_email": row.actor_email,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "confirmation_status": row.state,
        "outcome": row.confirmed_bamboo_status or None,
        "actor_attribution": row.actor_attribution or None,
        "integration_actor": row.integration_actor or None,
        "correlation_id": row.correlation_id,
        "synthetic": str(row.bamboo_request_id).startswith(SYNTHETIC_PREFIX),
    }
    if extra:
        details.update(extra)
    record_audit_event(
        db,
        actor_user_id=row.actor_user_id,
        action=action,
        correlation_id=row.correlation_id,
        target_type="leave_request",
        target_id=str(row.leave_request_id),
        details=details,
        commit=False,
    )


def _finish(
    db: Session,
    row: LeaveApprovalDecision,
    state: str,
    *,
    error: str = "",
    http_status: int | None = None,
    confirmed_status: str = "",
    commit: bool = True,
) -> None:
    row.state = state
    if state not in ACTIVE_STATES:
        row.active_key = None
        row.completed_at = datetime.now(UTC)
    if error:
        row.error_category = error
    if http_status is not None:
        row.bamboo_http_status = http_status
    if confirmed_status:
        row.confirmed_bamboo_status = confirmed_status
    _audit(db, row, f"leave_approval.{state}")
    if commit:
        db.commit()
    else:
        db.flush()


def _read_live(client: BambooHRClient, bamboo_request_id: str) -> ParsedTimeOffRequest | None:
    raw = client.get_time_off_request(bamboo_request_id)
    return parse_time_off_row(raw) if raw else None


def reserve_decision(
    db: Session,
    *,
    request: LeaveRequest,
    actor: User,
    client_id: uuid.UUID | None,
    authority_kind: str,
    decision: str,
    note: str,
    request_version: str,
) -> LeaveApprovalDecision:
    """Atomic reservation: the UNIQUE active_key admits one in-flight decision per request."""
    now = datetime.now(UTC)
    _expire_stale_submitting(db, request.id, now)
    row = LeaveApprovalDecision(
        leave_request_id=request.id,
        active_key=str(request.id),
        bamboo_request_id=request.bamboo_request_id,
        employee_id=request.employee_id,
        client_id=client_id,
        actor_user_id=actor.id,
        actor_authority=authority_kind,
        decision=decision,
        note=(note or "")[:1024],
        request_version=request_version,
        state=STATE_SUBMITTING,
        correlation_id=str(uuid.uuid4()),
        decided_at=now,
        # Immutable snapshot of the authenticated human actor (v2.29.0).
        origin=ORIGIN_CUSTOMER_PORTAL,
        actor_name=(actor.display_name or actor.email or "")[:255],
        actor_email=(actor.email or "")[:320],
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise DecisionError(
            "decision_in_progress", 409, "Another decision for this request is already being processed."
        ) from exc
    _audit(db, row, "leave_approval.submitting")
    db.commit()
    return row


def _expire_stale_submitting(db: Session, leave_request_id: uuid.UUID, now: datetime) -> None:
    """A `submitting` row abandoned by a crashed worker becomes `unknown` (never
    deleted): the outcome must still be reconciled by reading BambooHR."""
    rows = (
        db.query(LeaveApprovalDecision)
        .filter(
            LeaveApprovalDecision.leave_request_id == leave_request_id,
            LeaveApprovalDecision.state == STATE_SUBMITTING,
        )
        .all()
    )
    for row in rows:
        if as_utc(row.decided_at) and as_utc(row.decided_at) < now - SUBMITTING_STALE_AFTER:
            row.state = STATE_UNKNOWN
            row.error_category = row.error_category or "abandoned_submission"
            db.commit()


def portal_reference(row: LeaveApprovalDecision) -> str:
    """The unique marker our POST writes into BambooHR's manager note.

    The employee can read the note, so it carries no internal identifier:
    12 hex characters of the row's random correlation UUID (48 random bits -
    ample to tell one decision's note from any other), no user, request,
    employee or client id, and nothing secret."""
    return "Ref CP-" + str(row.correlation_id).replace("-", "")[:12].upper()


def _manager_note(
    actor: User, decision: str, authority_kind: str, client_name: str, note: str, reference: str
) -> str:
    """Professional, employee-visible note: who decided (and for which client)
    in the Customer Portal, the approver's optional comment, and the short
    reference. ``authority_kind`` (internal role wording) is deliberately not
    shown."""
    del authority_kind
    who = actor.display_name or actor.email
    verb = "Approved" if decision == "approve" else "Rejected"
    context = f" ({client_name})" if client_name else ""
    base = f"{verb} in the Customer Portal by {who}{context}."
    suffix = f" {reference}"
    body = f"{base} {note}".strip() if note else base
    # The reference must survive truncation: it is the attribution evidence.
    return body[: 1024 - len(suffix)] + suffix


def submit_decision(
    db: Session,
    *,
    client: BambooHRClient,
    settings: Settings,
    request: LeaveRequest,
    actor: User,
    client_id: uuid.UUID | None,
    client_name: str,
    authority_kind: str,
    decision: str,
    note: str,
    request_version: str,
) -> DecisionOutcome:
    """Steps 8-17 of the agreed decision sequence (authorisation already done by the caller)."""
    if decision not in FINAL_STATUS_FOR_DECISION:
        raise DecisionError("invalid_decision", 422, "Decision must be 'approve' or 'reject'.")
    from app.services.leave_approval_synthetic import SimulatedBambooClient, synthetic_refusal

    if str(request.bamboo_request_id).startswith(SYNTHETIC_PREFIX):
        # Synthetic DEV test data: ONLY the simulated client, never BambooHR.
        reason = synthetic_refusal(settings)
        if reason or not isinstance(client, SimulatedBambooClient):
            raise DecisionError(reason or "synthetic_requires_simulator", 409,
                                "Synthetic test requests can only be decided in a non-production "
                                "environment with synthetic data enabled.")
        refusal = None
    elif isinstance(client, SimulatedBambooClient):
        raise DecisionError("synthetic_requires_simulator", 409,
                            "The simulated BambooHR client only handles synthetic test requests.")
    else:
        refusal = writeback_refusal(settings, request.bamboo_request_id)
    if refusal:
        # Checked BEFORE reserving: a refused write never leaves an in-flight row.
        raise DecisionError(
            refusal, 409,
            "BambooHR write-back is not enabled for this request in this environment."
            if refusal != "writeback_disabled" else "BambooHR write-back is currently disabled.",
        )

    row = reserve_decision(
        db, request=request, actor=actor, client_id=client_id, authority_kind=authority_kind,
        decision=decision, note=note, request_version=request_version,
    )

    try:
        live = _read_live(client, request.bamboo_request_id)
    except BambooHRError:
        _finish(db, row, STATE_FAILED, error="bamboo_unavailable")
        raise DecisionError("bamboo_unavailable", 503, "BambooHR could not be reached. Nothing was submitted.",
                            decision_id=row.id) from None

    if live is None:
        _finish(db, row, STATE_SUPERSEDED, error="not_found_in_bamboo")
        raise DecisionError("already_handled", 409, "This request is no longer available in BambooHR.",
                            decision_id=row.id)
    apply_live_to_request(request, live)
    if live.status != STATUS_REQUESTED:
        _finish(db, row, STATE_SUPERSEDED, error="already_handled", confirmed_status=live.status)
        raise DecisionError("already_handled", 409, "This request has already been handled in BambooHR.",
                            decision_id=row.id)
    if live.version != request_version:
        _finish(db, row, STATE_SUPERSEDED, error="request_changed")
        raise DecisionError("request_changed", 409,
                            "This request changed since you opened it. Review the updated details.",
                            decision_id=row.id)
    can_act = live.approve_action if decision == "approve" else (live.deny_action or live.approve_action)
    if not can_act or not live.bypass_action:
        _finish(db, row, STATE_FAILED, error="integration_not_authorised")
        raise DecisionError("integration_not_authorised", 409,
                            "The portal's BambooHR integration is not authorised to finalise this request.",
                            decision_id=row.id)

    post = client.approve_time_off_request if decision == "approve" else client.deny_time_off_request
    try:
        post(request.bamboo_request_id,
             note=_manager_note(actor, decision, authority_kind, client_name, note, portal_reference(row)),
             bypass=True)
    except BambooHRWriteError as exc:
        if exc.status_code == 409:
            try:
                fresh = _read_live(client, request.bamboo_request_id)
            except BambooHRError:
                fresh = None
            if fresh is not None:
                apply_live_to_request(request, fresh)
            _finish(db, row, STATE_FAILED, error="bamboo_conflict", http_status=409,
                    confirmed_status=fresh.status if fresh else "")
            raise DecisionError("already_handled", 409, "BambooHR reports this request was already handled.",
                                decision_id=row.id) from None
        _finish(db, row, STATE_FAILED, error="bamboo_refused", http_status=exc.status_code)
        raise DecisionError("bamboo_refused", 502, "BambooHR refused the decision. Nothing was changed.",
                            decision_id=row.id) from None
    except BambooHRWriteOutcomeUnknown:
        row.error_category = "outcome_unknown"
        _finish(db, row, STATE_UNKNOWN)
        return DecisionOutcome(state=STATE_UNKNOWN, decision=row, code="confirmation_pending", http_status=202)

    # A definitive 2xx to OUR POST: the actor is established now, before the
    # confirming read (persisted first so a crash cannot lose the evidence).
    row.bamboo_http_status = 200
    row.actor_attribution = ATTRIBUTION_PORTAL
    db.commit()
    return _confirm(db, client, request, row)


def _confirm(
    db: Session, client: BambooHRClient, request: LeaveRequest, row: LeaveApprovalDecision
) -> DecisionOutcome:
    expected = FINAL_STATUS_FOR_DECISION[row.decision]
    try:
        live = _read_live(client, request.bamboo_request_id)
    except BambooHRError:
        live = None
    if live is not None:
        apply_live_to_request(request, live)
    if live is not None and live.status in expected:
        row.integration_actor = (live.last_changed_by or "")[:64]
        _finish(db, row, STATE_CONFIRMED, confirmed_status=live.status)
        return DecisionOutcome(state=STATE_CONFIRMED, decision=row)
    row.error_category = "confirmation_pending"
    if live is not None and live.status == STATUS_REQUESTED:
        _observe_pending(row, live.version, READ_SOURCE_LIVE, datetime.now(UTC))
    _finish(db, row, STATE_UNKNOWN, confirmed_status=live.status if live else "")
    return DecisionOutcome(state=STATE_UNKNOWN, decision=row, code="confirmation_pending", http_status=202)


def resolve_unknown(db: Session, client: BambooHRClient, request: LeaveRequest) -> LeaveApprovalDecision | None:
    """Reconciles the request's in-flight (`unknown`) ledger row by READING
    BambooHR, under the module's reconciliation policy: the decision's final
    status -> confirmed (actor attributed only with evidence); another final
    status -> superseded (never attributed); still requested -> one counted
    observation (the row fails only once the whole policy is met)."""
    row = (
        db.query(LeaveApprovalDecision)
        .filter(LeaveApprovalDecision.leave_request_id == request.id, LeaveApprovalDecision.state == STATE_UNKNOWN)
        .order_by(LeaveApprovalDecision.decided_at.desc())
        .first()
    )
    if row is None:
        return None
    live = _read_live(client, request.bamboo_request_id)
    if live is None:
        _finish(db, row, STATE_SUPERSEDED, error="not_found_in_bamboo")
        return row
    apply_live_to_request(request, live)
    _settle_unknown(
        db, row, live.status, version=live.version, source=READ_SOURCE_LIVE,
        evidence=portal_reference(row) in (live.manager_note or ""),
    )
    return row


def _observe_pending(row: LeaveApprovalDecision, version: str, source: str, now: datetime) -> None:
    """Counts one 'still requested' read toward the failure threshold."""
    if (row.pending_version or "") != (version or ""):
        # Something changed in BambooHR: the evidence so far no longer applies.
        row.pending_version = version or ""
        row.pending_reads = 0
        row.pending_sync_reads = 0
        row.last_pending_read_at = None
    last = as_utc(row.last_pending_read_at)
    if last is None or now - last >= UNKNOWN_READ_SPACING:
        row.pending_reads = (row.pending_reads or 0) + 1
        row.last_pending_read_at = now
        if source == READ_SOURCE_SYNC:
            row.pending_sync_reads = (row.pending_sync_reads or 0) + 1
    elif source == READ_SOURCE_SYNC and not row.pending_sync_reads:
        # Too close to the previous read to count again, but it still proves a
        # sync run independently observed the same version.
        row.pending_sync_reads = 1


def pending_policy_met(row: LeaveApprovalDecision, now: datetime) -> bool:
    decided = as_utc(row.decided_at) or now
    return (
        now - decided >= UNKNOWN_QUIET_PERIOD
        and (row.pending_reads or 0) >= UNKNOWN_MIN_PENDING_READS
        and (row.pending_sync_reads or 0) >= 1
    )


def _settle_unknown(
    db: Session,
    row: LeaveApprovalDecision,
    bamboo_status: str,
    *,
    version: str,
    source: str,
    evidence: bool = False,
    now: datetime | None = None,
    commit: bool = True,
) -> None:
    now = now or datetime.now(UTC)
    expected = FINAL_STATUS_FOR_DECISION.get(row.decision, ())
    if bamboo_status in expected:
        if row.actor_attribution != ATTRIBUTION_PORTAL:
            row.actor_attribution = ATTRIBUTION_PORTAL if evidence else ATTRIBUTION_UNCONFIRMED
        _finish(db, row, STATE_CONFIRMED, confirmed_status=bamboo_status, commit=commit)
    elif bamboo_status == STATUS_REQUESTED:
        _observe_pending(row, version, source, now)
        if pending_policy_met(row, now):
            _finish(db, row, STATE_FAILED, error="not_applied", commit=commit)
        elif commit:
            db.commit()
        else:
            db.flush()
    else:
        _finish(
            db, row, STATE_SUPERSEDED, error="handled_elsewhere", confirmed_status=bamboo_status, commit=commit
        )


def reconcile_open_decisions(db: Session) -> dict[str, int]:
    """Sync-time reconciliation (no BambooHR call - uses the just-synced status
    and version as one 'sync' read under the reconciliation policy). An
    abandoned `submitting` row is first turned into `unknown`. No manager note
    is available here, so a matching final status settles with attribution
    "unconfirmed" unless the POST already got a definitive 2xx. Runs inside
    the sync's own transaction: flushes only, never commits."""
    counts = {"confirmed": 0, "failed": 0, "superseded": 0, "unknown": 0}
    now = datetime.now(UTC)
    rows = db.query(LeaveApprovalDecision).filter(LeaveApprovalDecision.state.in_(ACTIVE_STATES)).all()
    for row in rows:
        if row.state == STATE_SUBMITTING and (as_utc(row.decided_at) or now) > now - SUBMITTING_STALE_AFTER:
            continue
        request = db.get(LeaveRequest, row.leave_request_id)
        if request is None:
            continue
        if row.state == STATE_SUBMITTING:
            row.state = STATE_UNKNOWN
            row.error_category = row.error_category or "abandoned_submission"
        _settle_unknown(
            db, row, (request.status or "").lower(), version=request.request_version or "",
            source=READ_SOURCE_SYNC, now=now, commit=False,
        )
        counts[row.state] = counts.get(row.state, 0) + 1
    return counts


def release_active_key_for_terminal_rows(db: Session) -> None:
    """Defensive: a terminal row must never keep the in-flight key."""
    db.execute(
        update(LeaveApprovalDecision)
        .where(LeaveApprovalDecision.state.not_in(ACTIVE_STATES), LeaveApprovalDecision.active_key.is_not(None))
        .values(active_key=None)
    )


__all__ = [
    "AUTHORITY_CLIENT_MANAGER",
    "AUTHORITY_CLIENT_USER",
    "AUTHORITY_DERIVED_CLIENT_MANAGER",
    "AUTHORITY_SUPER",
    "ApprovalAuthority",
    "DecisionError",
    "DecisionOutcome",
    "authorised_client_ids",
    "can_approve_leave",
    "compute_approval_authority",
    "current_client_ids",
    "decidable_employee_ids",
    "employee_display_name",
    "employee_is_eligible",
    "pending_policy_met",
    "portal_reference",
    "reconcile_open_decisions",
    "resolve_request_authority",
    "resolve_unknown",
    "submit_decision",
    "writeback_refusal",
]
