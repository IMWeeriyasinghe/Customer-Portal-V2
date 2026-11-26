"""
Pre-login ("prospective") Team Visibility hide/restore - repository layer
(v2.10.0).

Pre-login mirror of app/repositories/team_member_exclusions.py, keyed to a
PortalPreassignment instead of a real UserClientAssignment - see
app/models/preassignment_team_exclusion.py's module docstring and the
approved plan's Part 1a for the full rationale. Centralizes every
validation the spec requires so the admin API route stays a thin HTTP
adapter, exactly like the post-login module this one mirrors.
"""
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.assignment import CLIENT_MANAGER
from app.models.employee import Employee
from app.models.preassignment import (
    MANAGER_SCOPE_TEAM_SCOPED,
    STATUS_APPROVED,
    STATUS_PENDING,
    TEAM_MEMBER_STATUS_ACTIVE,
    PortalPreassignment,
    PortalPreassignmentEmployeeAssignment,
)
from app.models.preassignment_team_exclusion import (
    EXCLUSION_STATUS_ACTIVE,
    EXCLUSION_STATUS_RESTORED,
    PortalPreassignmentTeamExclusion,
)
from app.services.provisioning import resolve_preassignment_client_hint
from app.services.scope import _bamboo_client_manager_employee_ids


class PreassignmentNotEditableError(Exception):
    """The preassignment is not PENDING/APPROVED, or is not a TEAM_SCOPED CLIENT_MANAGER row."""


class PreassignmentClientUnresolvedError(Exception):
    """The preassignment's client_id_hint does not resolve to a real, active client."""


class InactiveEmployeeError(Exception):
    pass


class NotProspectiveBambooDerivedError(Exception):
    """
    The employee is not currently BambooHR-derived (Client-Manager-sourced)
    for this preassignment's email + client. Hide is reserved for a
    currently-eligible BambooHR-derived target - mirrors the post-login
    PortalOnlyMemberError gate (_is_bamboo_derived) exactly, one layer
    earlier.
    """


def _require_editable_team_scoped_preassignment(db: Session, portal_preassignment_id: uuid.UUID):
    preassignment = (
        db.query(PortalPreassignment).filter(PortalPreassignment.id == portal_preassignment_id).first()
    )
    if not preassignment:
        raise ValueError("Preassignment not found")
    if preassignment.status not in (STATUS_PENDING, STATUS_APPROVED):
        raise PreassignmentNotEditableError(
            "Only a PENDING or APPROVED pre-assignment can have its prospective team visibility edited."
        )
    if preassignment.intended_role != CLIENT_MANAGER:
        raise PreassignmentNotEditableError(
            "Only a Client Manager pre-assignment has a prospective team to manage."
        )
    effective_scope = preassignment.manager_scope or "CLIENT_WIDE"
    if effective_scope != MANAGER_SCOPE_TEAM_SCOPED:
        raise PreassignmentNotEditableError(
            "Only a Team-scoped Client Manager pre-assignment has BambooHR-derived members to hide/restore."
        )
    client = resolve_preassignment_client_hint(db, preassignment)
    if client is None:
        raise PreassignmentClientUnresolvedError("This pre-assignment's client could not be resolved.")
    return preassignment, client


def _is_prospective_bamboo_derived(
    db: Session, *, email_normalized: str, client_id: uuid.UUID, employee_id: uuid.UUID
) -> bool:
    return employee_id in _bamboo_client_manager_employee_ids(
        db, email_normalized=email_normalized, client_id=client_id
    )


def hide_preassignment_team_member(
    db: Session,
    *,
    portal_preassignment_id: uuid.UUID,
    employee_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    reason: str | None = None,
) -> tuple[PortalPreassignmentTeamExclusion, bool]:
    """
    Creates (or reactivates) an ACTIVE pre-login exclusion for this
    preassignment / employee pair. Idempotent: re-hiding an already-hidden
    employee returns the existing row with created=False.

    Hide only ever accepts a currently-eligible BambooHR-derived employee
    (NotProspectiveBambooDerivedError otherwise) - mirrors the post-login
    hide_team_member's PortalOnlyMemberError gate, enforced server-side
    regardless of what the frontend offers.
    """
    preassignment, client = _require_editable_team_scoped_preassignment(db, portal_preassignment_id)

    employee = db.query(Employee).filter(Employee.id == employee_id).first()
    if not employee or employee.status != "Active":
        raise InactiveEmployeeError("Employee is not active")

    existing = (
        db.query(PortalPreassignmentTeamExclusion)
        .filter(
            PortalPreassignmentTeamExclusion.portal_preassignment_id == portal_preassignment_id,
            PortalPreassignmentTeamExclusion.employee_id == employee_id,
        )
        .first()
    )
    if existing and existing.status == EXCLUSION_STATUS_ACTIVE:
        return existing, False

    if not _is_prospective_bamboo_derived(
        db, email_normalized=preassignment.email_normalized, client_id=client.id, employee_id=employee_id
    ):
        raise NotProspectiveBambooDerivedError(
            "This employee is not currently BambooHR-derived for this manager+client - "
            "hide only applies to a currently-eligible BambooHR-derived relationship."
        )

    if existing:
        existing.status = EXCLUSION_STATUS_ACTIVE
        existing.reason = reason
        existing.created_by_user_id = actor_user_id
        existing.restored_by_user_id = None
        existing.restored_at = None
        db.commit()
        db.refresh(existing)
        return existing, True

    row = PortalPreassignmentTeamExclusion(
        portal_preassignment_id=portal_preassignment_id,
        employee_id=employee_id,
        status=EXCLUSION_STATUS_ACTIVE,
        reason=reason,
        created_by_user_id=actor_user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, True


def restore_preassignment_team_member(
    db: Session, *, exclusion_id: uuid.UUID, actor_user_id: uuid.UUID
) -> PortalPreassignmentTeamExclusion | None:
    """Idempotent: restoring an already-restored row is a no-op that returns the row unchanged."""
    row = (
        db.query(PortalPreassignmentTeamExclusion)
        .filter(PortalPreassignmentTeamExclusion.id == exclusion_id)
        .first()
    )
    if not row:
        return None
    if row.status == EXCLUSION_STATUS_ACTIVE:
        row.status = EXCLUSION_STATUS_RESTORED
        row.restored_by_user_id = actor_user_id
        row.restored_at = datetime.now(UTC)
        db.commit()
        db.refresh(row)
    return row


@dataclass
class ProspectiveEffectiveTeamMember:
    employee_id: uuid.UUID
    in_bamboo: bool
    portal_added: bool
    portal_added_assignment_id: uuid.UUID | None
    hidden: bool
    exclusion_id: uuid.UUID | None
    effective_visible: bool
    source_label: str


def list_preassignment_effective_team(
    db: Session, *, portal_preassignment_id: uuid.UUID
) -> list[ProspectiveEffectiveTeamMember]:
    """
    The full prospective roster for one pending TEAM_SCOPED CLIENT_MANAGER
    preassignment, including hidden members (so the admin UI can offer
    Restore). Centralizes the identical union/subtraction arithmetic
    app/services/scope.py and app/services/derived_access.py's
    compute_prospective_scope use, so this admin view and the real
    prospective preview never disagree.
    """
    preassignment, client = _require_editable_team_scoped_preassignment(db, portal_preassignment_id)

    bamboo_ids = _bamboo_client_manager_employee_ids(
        db, email_normalized=preassignment.email_normalized, client_id=client.id
    )

    portal_rows = (
        db.query(PortalPreassignmentEmployeeAssignment)
        .filter(
            PortalPreassignmentEmployeeAssignment.portal_preassignment_id == portal_preassignment_id,
            PortalPreassignmentEmployeeAssignment.status == TEAM_MEMBER_STATUS_ACTIVE,
        )
        .all()
    )
    portal_added_map = {row.employee_id: row.id for row in portal_rows}

    exclusion_rows = (
        db.query(PortalPreassignmentTeamExclusion)
        .filter(
            PortalPreassignmentTeamExclusion.portal_preassignment_id == portal_preassignment_id,
            PortalPreassignmentTeamExclusion.status == EXCLUSION_STATUS_ACTIVE,
        )
        .all()
    )
    hidden_map = {row.employee_id: row.id for row in exclusion_rows}

    all_employee_ids = bamboo_ids | set(portal_added_map) | set(hidden_map)

    result: list[ProspectiveEffectiveTeamMember] = []
    for employee_id in all_employee_ids:
        in_bamboo = employee_id in bamboo_ids
        portal_added = employee_id in portal_added_map
        hidden = employee_id in hidden_map
        effective_visible = (in_bamboo or portal_added) and not hidden

        if hidden:
            label = "Hidden by portal"
        elif in_bamboo and portal_added:
            label = "BambooHR + Portal added"
        elif portal_added:
            label = "Portal added"
        else:
            label = "BambooHR default"

        result.append(
            ProspectiveEffectiveTeamMember(
                employee_id=employee_id,
                in_bamboo=in_bamboo,
                portal_added=portal_added,
                portal_added_assignment_id=portal_added_map.get(employee_id),
                hidden=hidden,
                exclusion_id=hidden_map.get(employee_id),
                effective_visible=effective_visible,
                source_label=label,
            )
        )
    return result
