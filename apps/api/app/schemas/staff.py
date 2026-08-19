import uuid
from datetime import date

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
    # The single source of truth for Dijital Team / Internal Bench /
    # external / needs_review (app/services/client_classification.py) -
    # the frontend must render its label/badge from this field, never
    # from client_name or is_internal_bench alone (a needs_review client
    # is never presented as Internal Bench nor as Dijital Team).
    classification: str = "external"
    mobile_phone: str = ""
    date_of_birth: date | None = None
    # Never the raw BambooHR photo URL - the frontend fetches
    # GET /staff/{id}/photo (authenticated, scope-checked) only when this
    # is true, and falls back to initials otherwise.
    has_photo: bool = False


class ClientRelationshipOut(BaseModel):
    client_id: uuid.UUID
    client_name: str
    is_internal_bench: bool = False
    classification: str = "external"


class StaffDetail(StaffListItem):
    first_name: str
    last_name: str
    work_email: str
    hire_date: date | None = None
    work_pattern: str
    public_holiday_calendar: str
    # Legacy "Client Manager" drawer field - informational, sourced from
    # Bamboo's Client Details table, never used to grant access on its
    # own (see the Employee model's own docstring on these two columns).
    manager_name: str = ""
    manager_email: str = ""
    # The portal-native equivalent of legacy's BambooHR-synced "Business
    # Partner" field (docs/CORE_UI_PARITY.md) - the Diji BP user
    # explicitly assigned to this employee in Admin, if any.
    business_partner_name: str | None = None
    # Every CURRENT client relationship for this employee that the caller
    # is authorized to see (never includes a client outside the caller's
    # own scope, even for an employee who also has other, invisible-to-
    # this-caller relationships). client_id/client_name above are the
    # deterministic "primary" pick from this same list, for callers that
    # only render a single client column.
    client_relationships: list[ClientRelationshipOut] = []
