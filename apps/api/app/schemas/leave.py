import uuid
from datetime import date

from pydantic import BaseModel

from app.schemas.leave_approvals import ApprovalProvenanceOut


class LeaveBalanceOut(BaseModel):
    leave_type_name: str
    as_of_date: date
    balance: float
    used_year_to_date: float
    units: str
    # BambooHR's own accrual metrics, same unit as `balance`. None = not
    # supplied by BambooHR / not yet synced - never a fabricated 0.
    # Adjustments/Policy are synced but deliberately not exposed.
    time_accrued: float | None = None
    available_balance: float | None = None
    time_scheduled: float | None = None
    balance_effective_date: date | None = None


class LeaveRequestOut(BaseModel):
    leave_type_name: str
    bamboo_request_id: str
    status: str
    start_date: date
    end_date: date
    amount: float
    units: str


class TeamLeaveTypeBalance(BaseModel):
    leave_type_name: str
    balance: float
    used_year_to_date: float
    units: str
    # See LeaveBalanceOut for the accrual-field contract.
    as_of_date: date | None = None
    time_accrued: float | None = None
    available_balance: float | None = None
    time_scheduled: float | None = None
    balance_effective_date: date | None = None


class ClientRef(BaseModel):
    """One of an employee's CURRENT client relationships, resolved by the
    same authoritative source Assigned Team uses
    (app.repositories.employees.visible_client_relationships_for_employees)
    - never the denormalized, independently-resolved LeaveBalanceSnapshot/
    LeaveRequest.client_id column, which can go stale/null after a
    transient BambooHR sync fetch failure (the root cause of the Leave
    blank-Client investigation this schema change fixes)."""

    id: uuid.UUID
    name: str


class TeamBalanceRow(BaseModel):
    employee_id: uuid.UUID
    employee_number: str = ""
    # `employee_name` is the resolved, preferred-aware presentation name;
    # first_name / last_name / preferred_name are the raw values so the
    # dashboard's on-page filter can match a person by their legal name
    # even when shown by their Preferred Name.
    employee_name: str
    first_name: str = ""
    last_name: str = ""
    preferred_name: str = ""
    has_photo: bool = False
    # Every one of this employee's CURRENT client assignments, authoritative
    # (see ClientRef docstring). An employee with no CURRENT assignment at
    # all (e.g. a future starter) gets an empty list, never a guessed value.
    clients: list[ClientRef] = []
    # --- Compatibility fields, derived from `clients` above - never a
    # silent "first client wins". `client_name` is every current client's
    # name, comma-joined (a multi-client employee's full relationship is
    # always visible, never truncated to one); `client_id` is populated
    # only when the employee has EXACTLY one current client (None for zero
    # or more than one, rather than arbitrarily picking one of several).
    # `is_internal_bench`/`classification` are best-effort single-value
    # summaries (True if ANY current client is bench; the first
    # non-"external" classification, else the first client's own) - no
    # current frontend consumer depends on these being precise for a
    # multi-client employee.
    client_id: uuid.UUID | None = None
    client_name: str | None = None
    is_internal_bench: bool = False
    classification: str = "external"
    balances: list[TeamLeaveTypeBalance] = []


class RecentRequestRow(BaseModel):
    employee_id: uuid.UUID
    employee_number: str = ""
    employee_name: str
    first_name: str = ""
    last_name: str = ""
    preferred_name: str = ""
    has_photo: bool = False
    # See TeamBalanceRow above for the exact same clients/compat-field contract.
    clients: list[ClientRef] = []
    client_id: uuid.UUID | None = None
    client_name: str | None = None
    is_internal_bench: bool = False
    classification: str = "external"
    leave_type_name: str
    bamboo_request_id: str
    status: str
    start_date: date
    end_date: date
    amount: float
    units: str
    # Inclusive calendar-day count (start..end), matching legacy's
    # calculateDurationDays - independent of the request's own units,
    # used for the "Avg Duration" KPI and the table's Duration column.
    duration_days: int
    # v2.29.0 approval provenance (approved / rejected only; None for
    # pending and cancelled). Filtered for the viewer - see
    # app/services/leave_approval_provenance.py.
    request_id: uuid.UUID | None = None
    approval: ApprovalProvenanceOut | None = None
    # v2.30.0: synthetic DEV test request - shown (labelled) but never counted.
    synthetic: bool = False
