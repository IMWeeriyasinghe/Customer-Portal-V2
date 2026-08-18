import uuid

from pydantic import BaseModel


class ClientRelationshipOut(BaseModel):
    client_id: uuid.UUID
    assignment_type: str
    manager_scope: str | None


class MeOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    is_portal_admin: bool
    client_relationships: list[ClientRelationshipOut]
    visible_client_count: int
    visible_employee_count: int
