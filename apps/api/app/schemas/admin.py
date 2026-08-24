import uuid
from datetime import date, datetime

from pydantic import BaseModel, field_validator

# Only these URL schemes are ever accepted for an announcement's cta_url/
# image_url - rejects javascript:, data:, vbscript: and any other scheme
# that could turn a link/image field into script execution.
_ALLOWED_URL_SCHEMES = ("https://", "http://")


def _validate_optional_url(value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    if not v.startswith(_ALLOWED_URL_SCHEMES) and not v.startswith("/"):
        raise ValueError("must be an http(s) URL or a site-relative path")
    return v


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    is_portal_admin: bool
    is_active: bool


class AdminUserRelationshipOut(BaseModel):
    id: uuid.UUID
    client_id: uuid.UUID
    client_name: str
    assignment_type: str
    manager_scope: str | None
    status: str
    revoked_at: datetime | None
    # Role/relationship/source separation (docs/ROLE_RELATIONSHIP_ARCHITECTURE.md).
    # "PORTAL" for every row today (BambooHR sync never writes this table).
    source: str = "PORTAL"


class AdminUserDetailOut(AdminUserOut):
    entra_object_id: str
    relationships: list[AdminUserRelationshipOut]


class PatchUserActiveRequest(BaseModel):
    is_active: bool


class AdminClientOut(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool
    is_internal_bench: bool = False
    classification: str = "external"


class AdminEmployeeOut(BaseModel):
    id: uuid.UUID
    display_name: str
    # Business identifier (BambooHR "employeeNumber") - display this as
    # "Employee ID" in Admin UI. bamboo_employee_id below is a separate,
    # technical BambooHR record id and must be labelled "BambooHR ID"
    # wherever it's shown, never "Employee ID".
    employee_number: str = ""
    bamboo_employee_id: str
    job_title: str
    status: str
    client_id: uuid.UUID | None
    client_name: str | None
    is_internal_bench: bool = False
    classification: str = "external"
    # See app/services/employment_lifecycle.py - "ACTIVE" or
    # "FUTURE_STARTER" only.
    employment_lifecycle_state: str = "ACTIVE"
    hire_date: date | None = None


class RelationshipOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    user_email: str
    client_id: uuid.UUID
    client_name: str
    assignment_type: str
    manager_scope: str | None
    status: str
    revoked_at: datetime | None
    source: str = "PORTAL"


class GrantUserClientAssignmentRequest(BaseModel):
    user_id: uuid.UUID
    client_id: uuid.UUID
    assignment_type: str
    manager_scope: str | None = None


class UserClientAssignmentOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    client_id: uuid.UUID
    assignment_type: str
    manager_scope: str | None
    status: str
    source: str = "PORTAL"


class PatchUserClientAssignmentRequest(BaseModel):
    status: str  # only "REVOKED" is accepted today


class AddTeamMemberRequest(BaseModel):
    user_client_assignment_id: uuid.UUID
    employee_id: uuid.UUID


class ManagerEmployeeAssignmentOut(BaseModel):
    id: uuid.UUID
    user_client_assignment_id: uuid.UUID
    employee_id: uuid.UUID
    status: str
    source: str = "PORTAL"


class AuditEventOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
    actor_label: str
    action: str
    correlation_id: str
    target_type: str
    target_id: str
    details: dict
    created_at: datetime


class SyncRunOut(BaseModel):
    id: uuid.UUID
    correlation_id: str
    status: str
    mode: str
    source: str
    started_at: datetime
    completed_at: datetime | None
    step_results: dict
    sanitized_error: str


class AuditTimelineEntryOut(BaseModel):
    """
    Read-only, derived merge of real AuditEvent rows (manual admin
    actions, including manual sync triggers) and synthesized entries for
    scheduled SyncRun rows (which can never get a real AuditEvent row -
    actor_user_id is a NOT-NULL FK to users.id and a scheduled run has no
    human actor to attribute one to, fake/synthetic users are forbidden).
    Nothing here is persisted - see GET /admin/audit-timeline.
    """

    id: str  # e.g. f"audit:{audit_event.id}" or f"sync:{sync_run.id}"
    timestamp: datetime
    actor_type: str  # "user" | "system"
    actor_label: str
    action_label: str
    source: str | None  # "scheduled" | "manual" | None (None for non-sync audit events)
    mode: str | None
    status: str | None
    run_id: uuid.UUID | None
    correlation_id: str | None
    target_type: str
    target_id: str
    duration_seconds: float | None
    details: dict


class CreatePreassignmentRequest(BaseModel):
    email: str
    intended_role: str  # CLIENT_USER | CLIENT_MANAGER | DIJI_CS | DIJI_BP
    client_id_hint: uuid.UUID | None = None


class PreassignmentOut(BaseModel):
    id: uuid.UUID
    email: str
    intended_role: str
    client_id_hint: str | None
    status: str


class PatchPreassignmentRequest(BaseModel):
    status: str  # APPROVED | REJECTED


class CreateAnnouncementRequest(BaseModel):
    title: str
    subtitle: str = ""
    cta_label: str = ""
    cta_url: str = ""
    image_url: str = ""
    alt_text: str = ""
    attachment_url: str = ""
    attachment_name: str = ""
    attachment_mime: str = ""
    display_area: str  # Hero | News
    sort_order: int = 0
    is_active: bool = True
    start_date: date | None = None
    end_date: date | None = None

    _validate_cta_url = field_validator("cta_url")(_validate_optional_url)
    _validate_image_url = field_validator("image_url")(_validate_optional_url)
    _validate_attachment_url = field_validator("attachment_url")(_validate_optional_url)


class UpdateAnnouncementRequest(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    cta_label: str | None = None
    cta_url: str | None = None
    image_url: str | None = None
    alt_text: str | None = None
    attachment_url: str | None = None
    attachment_name: str | None = None
    attachment_mime: str | None = None
    display_area: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    start_date: date | None = None
    end_date: date | None = None

    @field_validator("cta_url", "image_url", "attachment_url")
    @classmethod
    def _validate_url_when_present(cls, value: str | None) -> str | None:
        return None if value is None else _validate_optional_url(value)


class AnnouncementAdminOut(BaseModel):
    id: uuid.UUID
    title: str
    subtitle: str
    cta_label: str
    cta_url: str
    image_url: str
    alt_text: str
    attachment_url: str
    attachment_name: str
    attachment_mime: str
    display_area: str
    sort_order: int
    is_active: bool
    start_date: date | None
    end_date: date | None
