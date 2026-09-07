import uuid
from datetime import date

from pydantic import BaseModel


class LeaveBalanceOut(BaseModel):
    leave_type_name: str
    as_of_date: date
    balance: float
    used_year_to_date: float
    units: str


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
