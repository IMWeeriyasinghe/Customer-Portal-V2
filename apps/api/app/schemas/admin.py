import uuid
from datetime import datetime

from pydantic import BaseModel


class AdminUserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str
    is_portal_admin: bool
    is_active: bool


class AdminClientOut(BaseModel):
    id: uuid.UUID
    name: str
    is_active: bool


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
