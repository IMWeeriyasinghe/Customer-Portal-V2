import uuid
from datetime import UTC, datetime

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.models.assignment import CLIENT_MANAGER, CLIENT_USER
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.preassignment import (
    MANAGER_SCOPE_CLIENT_WIDE,
    MANAGER_SCOPE_TEAM_SCOPED,
    MODE_ADD,
    SOURCE_ADMIN,
    STATUS_CONVERTED,
    STATUS_PENDING,
    TEAM_MEMBER_STATUS_ACTIVE,
    TEAM_MEMBER_STATUS_REVOKED,
    PortalPreassignment,
    PortalPreassignmentEmployeeAssignment,
)
from app.models.preassignment_team_exclusion import (
    EXCLUSION_STATUS_ACTIVE as PREASSIGNMENT_EXCLUSION_STATUS_ACTIVE,
)
from app.models.preassignment_team_exclusion import (
    EXCLUSION_STATUS_RESTORED as PREASSIGNMENT_EXCLUSION_STATUS_RESTORED,
)
from app.models.preassignment_team_exclusion import (
    PortalPreassignmentTeamExclusion,
)

_CLIENT_MANDATORY_ROLES = (CLIENT_MANAGER, CLIENT_USER)


class PreassignmentAlreadyConvertedError(Exception):
    """Raised when a plain create would silently reset a CONVERTED row."""


class PreassignmentValidationError(Exception):
    """Raised for any server-side pre-assignment scope/team validation failure.

    ``code`` is a short, stable, non-sensitive machine identifier (safe to
    surface in a 422 response); ``message`` is a human-readable detail.
    """

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class PreassignmentNotEditableError(Exception):
    """Raised when a team-edit is attempted against a CONVERTED/REJECTED row."""


def list_preassignments(db: Session) -> list[PortalPreassignment]:
    return db.query(PortalPreassignment).order_by(PortalPreassignment.created_at.desc()).all()


def resolve_active_client(db: Session, client_id: uuid.UUID | None) -> Client | None:
    if not client_id:
        return None
    return db.query(Client).filter(Client.id == client_id, Client.is_active == true()).first()


def _active_employee_ids_for_client(
    db: Session, client_id: uuid.UUID, employee_ids: set[uuid.UUID]
) -> set[uuid.UUID]:
    if not employee_ids:
        return set()
    rows = (
        db.query(Employee.id)
        .join(EmployeeClientAssignment, EmployeeClientAssignment.employee_id == Employee.id)
        .filter(
            Employee.id.in_(employee_ids),
            Employee.status == "Active",
            EmployeeClientAssignment.client_id == client_id,
            EmployeeClientAssignment.status == "CURRENT",
        )
        .all()
    )
    return {row[0] for row in rows}


def validate_scope_and_team(
    db: Session,
    *,
    intended_role: str,
    client: Client | None,
    manager_scope: str | None,
    employee_ids: list[uuid.UUID],
) -> None:
    """
    Enforces the Required-behaviour §2/§3/§7 table. Independent of, and
    never trusting, any frontend validation. Raises
    PreassignmentValidationError with a short safe code on the first
    violation found.
    """
    if intended_role in _CLIENT_MANDATORY_ROLES and client is None:
        raise PreassignmentValidationError("client_required", "A valid active client is required for this role.")

    if intended_role != CLIENT_MANAGER:
        if manager_scope is not None:
            raise PreassignmentValidationError(
                "manager_scope_not_applicable",
                "Manager scope may only be set for a Client Manager pre-assignment.",
            )
        if employee_ids:
            raise PreassignmentValidationError(
                "employees_not_applicable",
                "Team members may only be selected for a Client Manager pre-assignment.",
            )
        return

    # intended_role == CLIENT_MANAGER
    if manager_scope not in (MANAGER_SCOPE_CLIENT_WIDE, MANAGER_SCOPE_TEAM_SCOPED):
        raise PreassignmentValidationError(
            "manager_scope_required",
            "A Client Manager pre-assignment requires an explicit Client-wide or Team-scoped access scope.",
        )

    if manager_scope == MANAGER_SCOPE_CLIENT_WIDE:
        if employee_ids:
            raise PreassignmentValidationError(
                "employees_not_applicable", "Team members cannot be selected for a Client-wide manager."
            )
        return

    # TEAM_SCOPED
    if not employee_ids:
        raise PreassignmentValidationError(
            "team_required", "At least one active team member must be selected for a Team-scoped manager."
        )

    deduped = set(employee_ids)
    if len(deduped) != len(employee_ids):
        raise PreassignmentValidationError(
            "duplicate_employees", "Duplicate team member selections are not allowed."
        )

    assert client is not None  # guaranteed by the client_required check above
    valid_ids = _active_employee_ids_for_client(db, client.id, deduped)
    invalid_ids = deduped - valid_ids
    if invalid_ids:
        raise PreassignmentValidationError(
            "invalid_employees",
            "One or more selected team members are inactive or do not belong to the selected client.",
        )


def _revoke_active_preassignment_exclusions(
    db: Session, preassignment_id: uuid.UUID
) -> list[uuid.UUID]:
    """
    Flips every ACTIVE PortalPreassignmentTeamExclusion for this
    preassignment to RESTORED - never deleted, same house convention as
    _replace_team's soft-revoke. restored_by_user_id is left NULL to mark
    this as a system-triggered invalidation (a client/role/scope change),
    never a deliberate admin Restore click - the same two-signal
    convention created_by_user_id already carries. Returns the affected
    employee_ids so the caller can audit
    preassignment_team_exclusion.invalidated_by_scope_change.
    """
    now = datetime.now(UTC)
    rows = (
        db.query(PortalPreassignmentTeamExclusion)
        .filter(
            PortalPreassignmentTeamExclusion.portal_preassignment_id == preassignment_id,
            PortalPreassignmentTeamExclusion.status == PREASSIGNMENT_EXCLUSION_STATUS_ACTIVE,
        )
        .all()
    )
    employee_ids: list[uuid.UUID] = []
    for row in rows:
        row.status = PREASSIGNMENT_EXCLUSION_STATUS_RESTORED
        row.restored_at = now
        row.restored_by_user_id = None
        employee_ids.append(row.employee_id)
    return employee_ids


def create_preassignment(
    db: Session,
    *,
    email: str,
    intended_role: str,
    client_id_hint: uuid.UUID | None,
    mode: str = MODE_ADD,
    source: str = SOURCE_ADMIN,
    reopen: bool = False,
    manager_scope: str | None = None,
    employee_ids: list[uuid.UUID] | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> PortalPreassignment:
    employee_ids = employee_ids or []
    client = resolve_active_client(db, client_id_hint)
    if client_id_hint is not None and client is None and intended_role in _CLIENT_MANDATORY_ROLES:
        raise PreassignmentValidationError("client_invalid", "The selected client is inactive or does not exist.")
    validate_scope_and_team(
        db, intended_role=intended_role, client=client, manager_scope=manager_scope, employee_ids=employee_ids
    )

    normalized = email.strip().lower()
    existing = db.query(PortalPreassignment).filter(PortalPreassignment.email_normalized == normalized).first()
    if existing:
        if existing.status == STATUS_CONVERTED and not reopen:
            # A converted intent has already taken effect. Silently
            # flipping it back to PENDING would let it re-activate on the
            # next login - an admin must explicitly reopen it.
            raise PreassignmentAlreadyConvertedError(
                "A converted pre-assignment already exists for this email; reopen it explicitly to reissue."
            )
        old_role = existing.intended_role
        old_client_hint = existing.client_id_hint
        old_scope = existing.manager_scope
        new_client_hint = str(client_id_hint) if client_id_hint else None

        existing.intended_role = intended_role
        existing.client_id_hint = new_client_hint
        existing.status = STATUS_PENDING
        existing.mode = mode
        existing.source = source
        existing.manager_scope = manager_scope
        existing.converted_at = None
        existing.converted_user_id = None

        # Preassignment-lifecycle matrix (v2.10.0): a client change, a
        # role change away from CLIENT_MANAGER, or a scope change away
        # from TEAM_SCOPED each invalidate every ACTIVE pre-login
        # exclusion for this row - an exclusion naming a BambooHR
        # relationship under the OLD client/role/scope would otherwise be
        # meaningless (CLIENT_WIDE shows everyone) or structurally unsafe
        # to carry forward to a different client. CLIENT_WIDE -> TEAM_SCOPED
        # deliberately does NOT restore anything (no code path here either
        # - by design, matching the "admin reselects from scratch" rule).
        invalidation_trigger = None
        if old_client_hint != new_client_hint:
            invalidation_trigger = "client_changed"
        elif old_role == CLIENT_MANAGER and intended_role != CLIENT_MANAGER:
            invalidation_trigger = "role_changed"
        elif old_scope == MANAGER_SCOPE_TEAM_SCOPED and manager_scope != MANAGER_SCOPE_TEAM_SCOPED:
            invalidation_trigger = "scope_changed_to_client_wide"

        invalidated_employee_ids: list[uuid.UUID] = []
        if invalidation_trigger:
            invalidated_employee_ids = _revoke_active_preassignment_exclusions(db, existing.id)

        _replace_team(db, existing, employee_ids=employee_ids, actor_user_id=actor_user_id)
        db.commit()
        db.refresh(existing)
        # Transient, non-persisted - read by the router to emit
        # preassignment_team_exclusion.invalidated_by_scope_change without
        # widening this function's return type for every other caller.
        existing._exclusion_invalidation = (  # type: ignore[attr-defined]
            {"trigger": invalidation_trigger, "employee_ids": invalidated_employee_ids}
            if invalidation_trigger and invalidated_employee_ids
            else None
        )
        return existing

    row = PortalPreassignment(
        email=email,
        email_normalized=normalized,
        intended_role=intended_role,
        client_id_hint=str(client_id_hint) if client_id_hint else None,
        status=STATUS_PENDING,
        mode=mode,
        source=source,
        manager_scope=manager_scope,
    )
    db.add(row)
    db.flush()
    _replace_team(db, row, employee_ids=employee_ids, actor_user_id=actor_user_id)
    db.commit()
    db.refresh(row)
    # A brand-new row always starts with zero inherited exclusions (new PK
    # - old exclusion rows, if any existed under a prior row for this same
    # email, are FK'd to the OLD PK and automatically unreachable here).
    row._exclusion_invalidation = None  # type: ignore[attr-defined]
    return row


def _replace_team(
    db: Session,
    preassignment: PortalPreassignment,
    *,
    employee_ids: list[uuid.UUID],
    actor_user_id: uuid.UUID | None,
) -> None:
    """Full-replace of the ACTIVE team-member set (revokes unselected rows; idempotent for unchanged ids)."""
    existing_rows = (
        db.query(PortalPreassignmentEmployeeAssignment)
        .filter(
            PortalPreassignmentEmployeeAssignment.portal_preassignment_id == preassignment.id,
            PortalPreassignmentEmployeeAssignment.status == TEAM_MEMBER_STATUS_ACTIVE,
        )
        .all()
    )
    existing_ids = {r.employee_id for r in existing_rows}
    wanted_ids = set(employee_ids)

    now = datetime.now(UTC)
    for row in existing_rows:
        if row.employee_id not in wanted_ids:
            row.status = TEAM_MEMBER_STATUS_REVOKED
            row.revoked_at = now
            row.revoked_by_user_id = actor_user_id

    for employee_id in wanted_ids - existing_ids:
        db.add(
            PortalPreassignmentEmployeeAssignment(
                portal_preassignment_id=preassignment.id,
                employee_id=employee_id,
                status=TEAM_MEMBER_STATUS_ACTIVE,
                created_by_user_id=actor_user_id,
            )
        )


def list_team_members(db: Session, preassignment_id: uuid.UUID) -> list[PortalPreassignmentEmployeeAssignment]:
    return (
        db.query(PortalPreassignmentEmployeeAssignment)
        .filter(
            PortalPreassignmentEmployeeAssignment.portal_preassignment_id == preassignment_id,
            PortalPreassignmentEmployeeAssignment.status == TEAM_MEMBER_STATUS_ACTIVE,
        )
        .all()
    )


def update_pending_team(
    db: Session,
    *,
    preassignment: PortalPreassignment,
    manager_scope: str | None,
    employee_ids: list[uuid.UUID],
    actor_user_id: uuid.UUID | None,
) -> PortalPreassignment:
    """Edits a pending Team-scoped pre-assignment's scope/team before conversion (refuses CONVERTED/REJECTED)."""
    if preassignment.status not in (STATUS_PENDING, "APPROVED"):
        raise PreassignmentNotEditableError(
            "Only a PENDING or APPROVED pre-assignment's team can be edited."
        )

    old_scope = preassignment.manager_scope
    effective_scope = manager_scope if manager_scope is not None else preassignment.manager_scope
    client = resolve_active_client(
        db, uuid.UUID(preassignment.client_id_hint) if preassignment.client_id_hint else None
    )
    validate_scope_and_team(
        db,
        intended_role=preassignment.intended_role,
        client=client,
        manager_scope=effective_scope,
        employee_ids=employee_ids,
    )

    preassignment.manager_scope = effective_scope

    # TEAM_SCOPED -> CLIENT_WIDE invalidates every ACTIVE exclusion
    # (CLIENT_WIDE shows the whole roster - an exclusion has no meaning).
    # CLIENT_WIDE -> TEAM_SCOPED deliberately restores nothing (same rule
    # as create_preassignment's upsert path; the admin reselects/re-hides
    # from scratch). A plain team-replace with no scope change (the common
    # case) leaves exclusions completely untouched.
    invalidated_employee_ids: list[uuid.UUID] = []
    if old_scope == MANAGER_SCOPE_TEAM_SCOPED and effective_scope != MANAGER_SCOPE_TEAM_SCOPED:
        invalidated_employee_ids = _revoke_active_preassignment_exclusions(db, preassignment.id)

    _replace_team(db, preassignment, employee_ids=employee_ids, actor_user_id=actor_user_id)
    db.commit()
    db.refresh(preassignment)
    preassignment._exclusion_invalidation = (  # type: ignore[attr-defined]
        {"trigger": "scope_changed_to_client_wide", "employee_ids": invalidated_employee_ids}
        if invalidated_employee_ids
        else None
    )
    return preassignment


def update_preassignment_status(
    db: Session, *, preassignment_id: uuid.UUID, status: str
) -> PortalPreassignment | None:
    row = db.query(PortalPreassignment).filter(PortalPreassignment.id == preassignment_id).first()
    if not row:
        return None
    row.status = status
    if status == STATUS_PENDING:
        # Reopen: clear conversion provenance so a fresh conversion is
        # recorded next time.
        row.converted_at = None
        row.converted_user_id = None
    db.commit()
    db.refresh(row)
    return row
