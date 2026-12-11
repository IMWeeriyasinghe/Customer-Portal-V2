"""Team Member Leave Approval API shapes (v2.28.0, CP-03)."""
import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field

DisplayStatus = Literal[
    "pending_approval",
    "processing",
    "approved",
    "rejected",
    "cancelled",
    "confirmation_pending",
    "submission_failed",
]


class ApprovalClientOut(BaseModel):
    id: uuid.UUID
    name: str


class ApprovalDecisionOut(BaseModel):
    """The latest portal decision recorded for this request (ledger), if any.
    `outcome_confirmed` = BambooHR shows the final status; `actor_confirmed`
    = the ledger proves the portal user caused it (definitive 2xx to our own
    POST, or our unique reference in the manager note). `source` is "portal"
    only when both hold; otherwise "bamboohr" with no actor - BambooHR's
    last-changed user is never attributed to a portal user. `portal_attempted`
    marks a portal submission whose effect could not be attributed
    ("Decided in BambooHR - actor unconfirmed")."""

    decision: Literal["approve", "reject"] | None = None
    state: str | None = None
    actor_name: str | None = None
    decided_at: datetime | None = None
    source: Literal["portal", "bamboohr"] | None = None
    error_code: str | None = None
    outcome_confirmed: bool = False
    actor_confirmed: bool = False
    portal_attempted: bool = False


class LeaveApprovalRow(BaseModel):
    id: uuid.UUID
    bamboo_request_id: str
    employee_id: uuid.UUID
    employee_name: str
    # Primary client (the caller's acting context when there is one) and
    # every CURRENT client the caller is authorised to see this request under.
    client: ApprovalClientOut | None = None
    clients: list[ApprovalClientOut] = Field(default_factory=list)
    leave_type: str
    start_date: date
    end_date: date
    amount: float
    units: str
    submitted_at: datetime | None = None
    status: str
    display_status: DisplayStatus
    request_version: str
    can_act: bool
    decision: ApprovalDecisionOut | None = None


class LeaveApprovalSummary(BaseModel):
    pending: int
    approved: int
    rejected: int
    history_window_days: int


class LeaveApprovalListOut(BaseModel):
    rows: list[LeaveApprovalRow]
    total: int
    page: int
    page_size: int
    summary: LeaveApprovalSummary
    read_only: bool
    is_global: bool
    clients: list[ApprovalClientOut]
    leave_types: list[str]


class LeaveApprovalCountOut(BaseModel):
    enabled: bool
    pending: int


class LeaveDecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    request_version: str = Field(min_length=1, max_length=64)
    note: str | None = Field(default=None, max_length=500)


class LeaveDecisionOut(BaseModel):
    state: str
    code: str = ""
    message: str
    request: LeaveApprovalRow
