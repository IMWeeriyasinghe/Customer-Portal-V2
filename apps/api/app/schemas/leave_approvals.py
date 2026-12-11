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
    only when both hold; otherwise "bamboohr_sync" with no actor: the status
    was OBSERVED via the BambooHR sync and its approval source is unverified
    (v2.30.0 - never "Decided in BambooHR"). BambooHR's last-changed user is
    never attributed to anyone. `portal_attempted` marks a portal submission
    whose effect could not be attributed. `actor_verified` is False when the
    actor name is not a verified decision-time snapshot."""

    decision: Literal["approve", "reject"] | None = None
    state: str | None = None
    actor_name: str | None = None
    decided_at: datetime | None = None
    source: Literal["portal", "bamboohr_sync"] | None = None
    error_code: str | None = None
    outcome_confirmed: bool = False
    actor_confirmed: bool = False
    portal_attempted: bool = False
    actor_verified: bool = True


ApprovalOrigin = Literal["customer_portal", "bamboohr", "unverified"]


class ApprovalProvenanceOut(BaseModel):
    """v2.29.0 approval origin + approver, filtered for the viewer (see
    app/services/leave_approval_provenance.py). Present only for approved /
    rejected requests. ``approver_email`` / ``approver_role`` only for
    internal viewers; a BambooHR user's identity only for internal viewers."""

    origin: ApprovalOrigin
    origin_label: str
    decision: Literal["approve", "reject"] | None = None
    approver_name: str | None = None
    approver_email: str | None = None
    approver_role: str | None = None
    approver_note: str = ""
    decided_at: datetime | None = None
    confirmation: str = ""
    synthetic: bool = False
    synthetic_label: str = ""
    # v2.30.0 - see app/services/leave_approval_provenance.Provenance.
    evidence: str = ""
    approver_verified: bool = True
    approver_snapshot_note: str = ""
    approver_user_id: uuid.UUID | None = None
    correlation_id: str | None = None
    last_modified_by_name: str | None = None
    last_modified_by_email: str | None = None


class ApprovalHistoryEvent(BaseModel):
    at: datetime | None = None
    kind: str
    label: str
    available: bool = True
    actor_name: str | None = None
    actor_email: str | None = None
    actor_role: str | None = None
    actor_unavailable_reason: str | None = None
    note: str | None = None
    state: str | None = None
    synthetic: bool = False
    # v2.30.0 timeline metadata.
    source: str | None = None
    actor_type: str | None = None
    actor_verified: bool = True
    actor_snapshot_note: str | None = None
    last_modified_by_name: str | None = None
    last_modified_by_email: str | None = None


class LeaveApprovalRow(BaseModel):
    id: uuid.UUID
    bamboo_request_id: str
    employee_id: uuid.UUID
    employee_name: str
    # v2.30.0: true -> GET /staff/{employee_id}/photo (authorised); never a raw URL.
    has_photo: bool = False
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
    provenance: ApprovalProvenanceOut | None = None
    history: list[ApprovalHistoryEvent] | None = None
    # v2.29.0: SYN- request (DEV acceptance testing) - decided only through
    # the simulated BambooHR client; never a genuine BambooHR outcome.
    synthetic: bool = False


class LeaveApprovalSummary(BaseModel):
    pending: int
    approved: int
    rejected: int
    history_window_days: int
    # v2.30.0: synthetic test requests, never included in the genuine counts above.
    synthetic_pending: int = 0
    synthetic_approved: int = 0
    synthetic_rejected: int = 0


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
    # v2.29.0: False -> UI shows the write-back-disabled banner and disables
    # Approve/Reject on real requests (the API refuses them regardless).
    writeback_enabled: bool = True
    synthetic_enabled: bool = False


class SyntheticSeedOut(BaseModel):
    client_id: uuid.UUID
    client_name: str
    employees: int
    requests: int
    created: bool


class SyntheticCleanupOut(BaseModel):
    removed: dict[str, int]


class LeaveApprovalCountOut(BaseModel):
    enabled: bool
    pending: int
    # v2.30.0: labelled separately; never part of `pending` (badge / Dashboard).
    synthetic_pending: int = 0


class LeaveDecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    request_version: str = Field(min_length=1, max_length=64)
    note: str | None = Field(default=None, max_length=500)


class LeaveDecisionOut(BaseModel):
    state: str
    code: str = ""
    message: str
    request: LeaveApprovalRow


# --------------------------------------------------------------------------- #
# v2.31.0 in-app leave approval notifications                                 #
# --------------------------------------------------------------------------- #
class LeaveNotificationOut(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    team_member: str
    client_name: str | None = None
    leave_type: str | None = None
    start_date: date
    end_date: date
    amount: float
    units: str
    created_at: datetime
    # pending_approval | approved | rejected | cancelled | request_changed
    status: str
    state: Literal["awaiting", "resolved"]
    resolution: str = ""
    is_read: bool
    is_new: bool
    link: str


class LeaveNotificationListOut(BaseModel):
    enabled: bool
    # True during View-As: the TARGET's notifications, labelled preview, and
    # every mutation is refused (403).
    read_only: bool = False
    preview: bool = False
    unread: int = 0
    items: list[LeaveNotificationOut] = Field(default_factory=list)


class LeaveNotificationReadIn(BaseModel):
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    request_id: uuid.UUID | None = None
    all: bool = False


class LeaveNotificationReadOut(BaseModel):
    changed: int
    unread: int
