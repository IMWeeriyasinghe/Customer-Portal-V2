import uuid
from datetime import date, datetime

from pydantic import BaseModel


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


class AdminUserBPAssignmentOut(BaseModel):
    id: uuid.UUID
    employee_id: uuid.UUID
    employee_display_name: str
    status: str


class AdminUserDetailOut(AdminUserOut):
    entra_object_id: str
    relationships: list[AdminUserRelationshipOut]
    bp_assignments: list[AdminUserBPAssignmentOut]


class PatchUserActiveRequest(BaseModel):
    is_active: bool


class AdminClientOut(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool
    is_internal_bench: bool = False


class AdminEmployeeOut(BaseModel):
    id: uuid.UUID
    display_name: str
    bamboo_employee_id: str
    job_title: str
    status: str
    client_id: uuid.UUID | None
    client_name: str | None
    is_internal_bench: bool = False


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


class GrantBPAssignmentRequest(BaseModel):
    user_id: uuid.UUID
    employee_id: uuid.UUID


class EmployeeBPAssignmentOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    employee_id: uuid.UUID
    status: str


class AuditEventOut(BaseModel):
    id: uuid.UUID
    actor_user_id: uuid.UUID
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
    started_at: datetime
    completed_at: datetime | None
    step_results: dict
    sanitized_error: str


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
    display_area: str  # Hero | News
    sort_order: int = 0
    is_active: bool = True
    start_date: date | None = None
    end_date: date | None = None


class UpdateAnnouncementRequest(BaseModel):
    title: str | None = None
    subtitle: str | None = None
    cta_label: str | None = None
    cta_url: str | None = None
    image_url: str | None = None
    display_area: str | None = None
    sort_order: int | None = None
    is_active: bool | None = None
    start_date: date | None = None
    end_date: date | None = None


class AnnouncementAdminOut(BaseModel):
    id: uuid.UUID
    title: str
    subtitle: str
    cta_label: str
    cta_url: str
    image_url: str
    display_area: str
    sort_order: int
    is_active: bool
    start_date: date | None
    end_date: date | None
