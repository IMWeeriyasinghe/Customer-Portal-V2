import uuid
from datetime import date

from pydantic import BaseModel


class StaffListItem(BaseModel):
    # The platform-generated UUID primary key - used for routing
    # (GET /staff/{employee_id}, etc.) and every internal relationship.
    # NEVER the business-facing "Employee ID" shown to users - that is
    # employee_number below (docs/integrations/bamboohr/BAMBOO_MAPPING.md's final identifier
    # decision). Kept as "employee_id" for route-parameter/API-path
    # backward compatibility only.
    employee_id: uuid.UUID
    # The company-wide business Employee Number (BambooHR
    # "employeeNumber") - THIS is what a user-facing "Employee ID" label
    # must display. Blank when BambooHR has none configured.
    employee_number: str = ""
    # `display_name` is the resolved, preferred-aware presentation name
    # (app/services/display_name.py). first_name / last_name / preferred_name
    # are the raw underlying values, returned so the frontend's on-page
    # filters can match a person by their legal first name, legal last name,
    # or full legal name even when they are shown by their Preferred Name
    # (and vice versa). "" when BambooHR has none.
    display_name: str
    first_name: str = ""
    last_name: str = ""
    preferred_name: str = ""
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
    # A genuinely separate concept from `classification` above (which is
    # about WHICH CLIENT, never about whether someone has started work
    # yet) - see app/services/employment_lifecycle.py. Only "ACTIVE" and
    # "FUTURE_STARTER" are ever returned (the active-employees-only
    # architecture means nothing else is ever visible here at all). The
    # frontend must render a "Future Starter" indicator from THIS field,
    # never infer it from missing job_title/mobile_phone/work_email.
    employment_lifecycle_state: str = "ACTIVE"
    hire_date: date | None = None
    # The specific CURRENT employee-client assignment this row represents
    # (Task 5 - one visible table row per employee-client assignment, not
    # one row per employee). None only for an employee with no visible
    # CURRENT assignment at all (a future starter, or a caller whose
    # scope hides every one of the employee's real relationships). Used
    # by the frontend as (part of) each row's stable key, and passed back
    # on the detail request (Task 6) to scope the response to exactly
    # this one relationship - never employee_id alone, which is
    # ambiguous for a multi-client employee.
    assignment_id: uuid.UUID | None = None


class ClientRelationshipOut(BaseModel):
    client_id: uuid.UUID
    client_name: str
    is_internal_bench: bool = False
    classification: str = "external"
    assignment_id: uuid.UUID | None = None


class ClientManagerOut(BaseModel):
    """
    An ACTIVE BambooHR-sourced Client Manager contact LINKED TO THIS
    EMPLOYEE's CURRENT assignment(s) at the selected client, via the
    employee_client_assignment_managers junction - NOT every manager
    registered for the client. app/models/client_manager.py's ClientManager
    table, populated from the authoritative Client Details
    "Manager name/email/phone" fields during sync (including multi-value
    fields - see app/integrations/bamboo/client_manager_parsing.py).
    Never inferred from the employee's Reports-To (manager_name/
    manager_email) fields, and never read from employee_client_assignments
    scalar columns (those were removed). See
    app/repositories/employees.py's client_managers_for_employee_client.
    """

    id: uuid.UUID
    name: str
    email: str
    phone: str


class StaffDetail(StaffListItem):
    # first_name / last_name / preferred_name are inherited from
    # StaffListItem (raw values alongside the resolved `display_name`).
    work_email: str
    work_pattern: str
    public_holiday_calendar: str
    # BambooHR Reports To (employee.supervisorEId) - NOT the Client
    # Details "Manager" fields (see the Employee model's own docstring on
    # these columns). For THIS portal, these same two fields are what the
    # UI presents under the "Business Partner" heading (a presentation/
    # semantic decision, not a data-source change - there is no separate
    # BP-assignment relationship anymore). Never used to grant access on
    # its own.
    manager_name: str = ""
    manager_email: str = ""
    # The reporting manager's OWN ordinary Company Employee Number - kept
    # on the schema for backend/diagnostic completeness, but the
    # "Business Partner" UI section never displays it (nor
    # manager_bamboo_id, nor a phone number - none exists for this field).
    manager_employee_number: str = ""
    # Technical/diagnostic only - BambooHR's own internal record ids.
    # Never labelled "Employee ID"/"Manager ID" anywhere they're shown;
    # Admin/diagnostic surfaces may show them explicitly labelled
    # "BambooHR ID".
    bamboo_employee_id: str = ""
    manager_bamboo_id: str = ""
    # Every CURRENT client relationship for this employee that the caller
    # is authorized to see (never includes a client outside the caller's
    # own scope, even for an employee who also has other, invisible-to-
    # this-caller relationships). client_id/client_name above are the
    # deterministic "primary" pick from this same list, for callers that
    # only render a single client column.
    client_relationships: list[ClientRelationshipOut] = []
    # The ACTIVE BambooHR-sourced Client Manager contact(s) LINKED TO THIS
    # employee's CURRENT assignment(s) at the selected client, via the
    # employee_client_assignment_managers junction (may be zero, one, or
    # several - an employee can have multiple concurrent managers). NOT the
    # client-wide list of every manager registered for the client. Never
    # fabricated/inferred from manager_name/manager_email above, and never
    # includes another client's managers even for a multi-client employee.
    client_managers: list[ClientManagerOut] = []
