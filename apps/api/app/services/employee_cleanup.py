"""
Physical deletion of confirmed-inactive employee projections (UAT
remediation round 2, item 2). The business owner has explicitly
authorized this after a verified full BambooHR sync - BambooHR itself
remains the source of history, the portal only needs the active
operational roster.

Never targets an "Unknown" status employee (app/services/employee_status.py
is_unknown_status) - only a positively confirmed Inactive/Terminated
value is purge-eligible. Never touches users/audit_events/view_as_sessions/
portal_preassignments - none of them reference employees.id at all.

Deletion order matters: every dependent table (no ondelete=CASCADE
anywhere on these FKs) must be cleared before the Employee row itself:
leave_requests -> leave_balance_snapshots -> manager_employee_assignments
-> employee_client_assignment_managers -> employee_client_assignments ->
employees.
(employee_bp_assignments was dropped entirely - see the migration that
removed the EmployeeBPAssignment model/table.)

employee_client_assignment_managers (added later by the client-manager
junction migration, c9d0e1f2a3b4) was missed when this module was first
written - deleting employee_client_assignments while a junction row still
referenced one hard-failed a live Dev sync with an IntegrityError
("FK__employee___emplo__22FF2F51") the instant a purge-eligible employee
had a current client-manager relationship. It has no ondelete=CASCADE
either, so it must be cleared explicitly, before its parent
employee_client_assignments row is deleted.

The caller (sync reconciliation, or the standalone maintenance script)
owns the transaction and all guard/threshold decisions - this module's
functions never guard anything themselves, so they stay simple and
independently testable.
"""
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.models.assignment import ManagerEmployeeAssignment
from app.models.audit import AuditEvent
from app.models.client_manager import EmployeeClientAssignmentManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest
from app.services.employee_status import CONFIRMED_INACTIVE_STATUSES


def find_confirmed_inactive_employees_for_purge(db: Session) -> list[Employee]:
    """Every Employee whose status positively resolves to Inactive/
    Terminated. Never includes an Unknown/blank status row - see
    count_unknown_status_employees for that separate reporting figure."""
    return db.query(Employee).filter(Employee.status.in_(CONFIRMED_INACTIVE_STATUSES)).all()


def count_unknown_status_employees(db: Session) -> int:
    """Reporting only - an Unknown-status count is never used to select
    purge targets, only surfaced as a data-quality exception."""
    from app.services.employee_status import ACTIVE_STATUS_CANONICAL

    return (
        db.query(Employee)
        .filter(
            Employee.status != ACTIVE_STATUS_CANONICAL,
            ~Employee.status.in_(CONFIRMED_INACTIVE_STATUSES),
        )
        .count()
    )


@dataclass
class PurgeReport:
    purged_bamboo_ids: list[str] = field(default_factory=list)
    employees_purged: int = 0
    leave_requests_removed: int = 0
    leave_balance_snapshots_removed: int = 0
    manager_employee_assignments_removed: int = 0
    employee_client_assignment_managers_removed: int = 0
    employee_client_assignments_removed: int = 0
    audit_events_recorded: int = 0


def purge_inactive_employees(
    db: Session,
    *,
    employees: list[Employee],
    actor_user_id: uuid.UUID,
    actor_note: str = "inactive_cleanup",
) -> PurgeReport:
    """
    Deletes every given Employee row and its dependents, in FK-safe
    order, inside the caller's transaction (this function never commits
    or rolls back - the caller decides). Records one AuditEvent per
    employee first, carrying only the bamboo_employee_id (never name,
    email, DOB, or any other personal data) - satisfies "an aggregate
    audit entry ... without retaining unnecessary personal information".
    actor_user_id is the admin who triggered the sync (live-sync path) or
    the resolved system/operator user (maintenance script) - AuditEvent.
    actor_user_id is a required FK, so this is never optional.
    """
    report = PurgeReport()
    now = datetime.now(UTC)

    for employee in employees:
        db.add(
            AuditEvent(
                actor_user_id=actor_user_id,
                action="employee.purge",
                correlation_id=str(employee.id),
                target_type="employee",
                target_id=str(employee.id),
                details={
                    "bamboo_employee_id": employee.bamboo_employee_id,
                    "reason": actor_note,
                    "removed_at": now.isoformat(),
                },
            )
        )
        report.audit_events_recorded += 1

        report.leave_requests_removed += (
            db.query(LeaveRequest).filter(LeaveRequest.employee_id == employee.id).delete()
        )
        report.leave_balance_snapshots_removed += (
            db.query(LeaveBalanceSnapshot).filter(LeaveBalanceSnapshot.employee_id == employee.id).delete()
        )
        report.manager_employee_assignments_removed += (
            db.query(ManagerEmployeeAssignment)
            .filter(ManagerEmployeeAssignment.employee_id == employee.id)
            .delete()
        )
        assignment_ids = [
            row.id
            for row in db.query(EmployeeClientAssignment.id)
            .filter(EmployeeClientAssignment.employee_id == employee.id)
            .all()
        ]
        if assignment_ids:
            report.employee_client_assignment_managers_removed += (
                db.query(EmployeeClientAssignmentManager)
                .filter(EmployeeClientAssignmentManager.employee_client_assignment_id.in_(assignment_ids))
                .delete(synchronize_session=False)
            )
        report.employee_client_assignments_removed += (
            db.query(EmployeeClientAssignment)
            .filter(EmployeeClientAssignment.employee_id == employee.id)
            .delete()
        )

        report.purged_bamboo_ids.append(employee.bamboo_employee_id)
        db.delete(employee)
        report.employees_purged += 1

    db.flush()
    return report
