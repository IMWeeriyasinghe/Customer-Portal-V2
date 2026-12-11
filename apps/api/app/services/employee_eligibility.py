"""
Single home of the Back of House / Front of House employee eligibility rule
(v2.28.0, CP-02/CP-03). Every visibility, leave-approval and notification
path MUST call these functions - never re-derive the rule elsewhere.

Back of House = BambooHR employee Department "Dijital Team" (normalised).
This is the employee's DEPARTMENT, never Client.classification ("dijital_team"
client rows) and never the Internal Bench pseudo-client.

Fail-closed: an employee whose department has not been synced (NULL) is
never treated as confirmed Front of House.
"""
import uuid
from collections.abc import Iterable

from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations.bamboo.upsert_rules import normalize_key
from app.models.employee import Employee
from app.models.rbac import PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW

BACK_OF_HOUSE_DEPARTMENTS: frozenset[str] = frozenset({normalize_key("Dijital Team")})


def is_back_of_house(department: str | None) -> bool:
    """True when the department is a Back of House department. NULL/blank -> False
    (use is_confirmed_front_of_house for eligibility, which treats NULL as unknown)."""
    if not department:
        return False
    return normalize_key(department) in BACK_OF_HOUSE_DEPARTMENTS


# v2.30.0: department values that say nothing about the team member's
# house. Never approval-eligible (fail-closed), like NULL.
UNKNOWN_DEPARTMENTS: frozenset[str] = frozenset(
    normalize_key(v) for v in ("unknown", "n/a", "na", "none", "-", "tbc", "tbd")
)


def is_unknown_department(department: str | None) -> bool:
    """NULL, blank/whitespace, or a placeholder such as "Unknown"."""
    if department is None or not department.strip():
        return True
    return normalize_key(department) in UNKNOWN_DEPARTMENTS


def is_confirmed_front_of_house(department: str | None) -> bool:
    """Eligible for Team Member Leave Approval: a known, synced department that
    is not Back of House. NULL, blank and placeholder departments ("Unknown")
    are never eligible (v2.30.0 - blank used to count as Front of House)."""
    if is_unknown_department(department):
        return False
    return not is_back_of_house(department)


def back_of_house_employee_ids(db: Session) -> set[uuid.UUID]:
    """Every employee id hidden by the exclusion: Back of House departments plus
    never-synced (NULL) departments (fail-closed)."""
    rows = db.query(Employee.id, Employee.department).filter(
        or_(Employee.department.is_(None), Employee.department != "")
    )
    return {emp_id for emp_id, dept in rows if dept is None or is_back_of_house(dept)}


def can_view_back_of_house(permissions: Iterable[str]) -> bool:
    return PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW in set(permissions)


def exclusion_active(settings: Settings | None = None) -> bool:
    return bool((settings or get_settings()).back_of_house_exclusion_enabled)


def hidden_employee_ids_for(
    db: Session, permissions: Iterable[str], settings: Settings | None = None
) -> set[uuid.UUID]:
    """The employee ids a caller with these (effective) permissions must not see.
    Empty when the exclusion flag is off or the caller holds the Back of House permission."""
    if not exclusion_active(settings) or can_view_back_of_house(permissions):
        return set()
    return back_of_house_employee_ids(db)
