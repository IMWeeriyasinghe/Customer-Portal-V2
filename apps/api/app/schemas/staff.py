import uuid

from pydantic import BaseModel


class StaffListItem(BaseModel):
    employee_id: uuid.UUID
    display_name: str
    job_title: str
    status: str
    client_id: uuid.UUID | None = None
    client_name: str | None = None
    # Explicit flag (Client.is_internal_bench), never inferred from the
    # client name client-side - the frontend must label Internal Bench
    # from this field, not by string-matching "Dijital Team".
    is_internal_bench: bool = False


class ClientRelationshipOut(BaseModel):
    client_id: uuid.UUID
    client_name: str
    is_internal_bench: bool = False


class StaffDetail(StaffListItem):
    first_name: str
    last_name: str
    work_email: str
    photo_url: str
    work_pattern: str
    public_holiday_calendar: str
    # Every CURRENT client relationship for this employee that the caller
    # is authorized to see (never includes a client outside the caller's
    # own scope, even for an employee who also has other, invisible-to-
    # this-caller relationships). client_id/client_name above are the
    # deterministic "primary" pick from this same list, for callers that
    # only render a single client column.
    client_relationships: list[ClientRelationshipOut] = []
