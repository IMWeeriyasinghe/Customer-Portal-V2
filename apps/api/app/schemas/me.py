import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ClientRelationshipOut(BaseModel):
    client_id: uuid.UUID
    assignment_type: str
    manager_scope: str | None
    # "PORTAL" for an admin/pre-assignment grant, "DERIVED_BAMBOOHR" for an
    # automatically derived Client Manager relationship.
    source: str = "PORTAL"


class ViewingAsOut(BaseModel):
    """
    Present only when the current request carries a valid, active
    X-View-As-Session header (UAT Round 3 §6) - reflects exactly what
    that header resolves to for THIS request, so a browser tab that
    never received the session key correctly gets viewing_as=null even
    though the admin has an active session elsewhere.
    """

    session_id: uuid.UUID
    actor_email: str
    actor_display_name: str
    target_email: str
    target_display_name: str
    expires_at: str
    # True for a Task 5 PROSPECTIVE preview session (an Admin previewing a
    # legitimate BP/CM/pre-assigned identity's eventual access before they
    # have ever signed in) - False for an ordinary, already-provisioned
    # PROVISIONED View-As target. The frontend banner must render a
    # visually distinct "Preview - not yet signed in" state for this,
    # never identical to a real View-As session.
    is_prospective: bool = False


class MeOut(BaseModel):
    # Null only for a PROSPECTIVE preview session (Task 5) - the previewed
    # identity has never signed in, so no `users` row/id exists for it yet.
    # Always non-null for a real authenticated caller or a PROVISIONED
    # View-As target.
    user_id: uuid.UUID | None
    email: str
    display_name: str
    is_portal_admin: bool
    client_relationships: list[ClientRelationshipOut]
    visible_client_count: int
    visible_employee_count: int
    # Distinct CURRENT clients represented by the caller's visible
    # employees (app/repositories/employees.py's
    # distinct_current_client_ids_for_employees) - contextual visibility
    # only, NEVER a client-level authorization grant. For a Client
    # User/Manager/Diji CS, this is normally the same number as
    # visible_client_count (their visible employees are drawn FROM their
    # visible clients); it exists as its own field so a Business Partner -
    # who has visible_client_count=0 by design, since BP scope is purely
    # employee-level - can still show a meaningful "how many clients do my
    # people work at" dashboard metric without conflating it with
    # visible_client_count's authorization meaning. Deliberately a
    # separate field rather than overloading visible_client_count, to
    # avoid confusing contextual visibility with client-level
    # authorization - a frontend must never treat this as scope it can
    # act on (e.g. never use it to enable a client_id filter the caller
    # isn't actually authorized for).
    represented_client_count: int = 0
    # Semantic role/assignment-type bucket for dashboard labeling (UAT
    # Round 3 §4) - "all" (Portal Admin), "assigned" (Diji CS, regardless
    # of how many clients that grants), "client" (Client User/Client
    # Manager, regardless of relationship count), "employee" (Diji BP,
    # who has zero client relationships by definition). Derived strictly
    # from assignment_type/role, never from visible_client_count - a
    # Client Manager with two client relationships is still "client", not
    # "assigned". Keep this separate from visible_client_count, which
    # remains the real, independent number.
    client_scope_kind: str
    # True when the caller holds at least one ACTIVE derived Business
    # Partner grant (employee-level visibility from BambooHR Reports-To).
    # A pure BP has no client_relationships, so this is the only signal
    # that distinguishes them from "authenticated, no relationship".
    is_business_partner: bool = False
    # Non-null only when THIS request's X-View-As-Session header resolved
    # to an active session - drives the persistent "Viewing as" banner.
    viewing_as: ViewingAsOut | None = None
    # Additive RBAC fields (architecture plan - "Granular Roles, Data Scope
    # & Delegated Administration"). Sorted for stable, diffable responses.
    # roles: active assignable function-role keys the caller holds (e.g.
    # "org_wide_viewer", "portal_content_editor") - never includes the
    # implicit "portal_user" baseline persona, which every active user
    # holds without a stored role. Includes "portal_administrator" whenever
    # the legacy is_portal_admin flag applies, even before/without an
    # actual role grant, so this stays accurate during the dual-read
    # window.
    roles: list[str] = []
    # permissions: every permission key the caller currently holds,
    # baseline included. Not yet enforced on any route in this release -
    # informational only until the corresponding permission-family cutover
    # lands.
    permissions: list[str] = []
    # The caller's current application-session id (user_sessions.id), when
    # session auditing established/resolved one for this request. The SPA
    # stores it and sends it back as X-App-Session so an explicit sign-out
    # closes exactly this session. Never a secret.
    app_session_id: str | None = None
    # Client Services the effective identity may use, keyed by service
    # ("brochures"; "merchandise" from v2.17.0) -> eligible client ids.
    # Computed by app/services/client_services.py - the same rule every
    # Client Services endpoint enforces. A service absent here is not
    # available; the frontend hides it but the backend still enforces.
    client_services: dict[str, list[uuid.UUID]] = {}
    # True during View-As: services are shown for inspection, but submitting
    # or modifying anything is refused server-side (v2.17.2).
    client_services_read_only: bool = False
    # Team Member Leave Approval (CP-03) - Leave Approvals tab gate.
    can_approve_leave: bool = False


class TourStateOut(BaseModel):
    tour_id: str
    status: str
    last_step_index: int
    completed_at: datetime | None = None
    updated_at: datetime


class TourStateUpdateIn(BaseModel):
    # user_id is deliberately absent - the write always targets the
    # caller's own row (app/api/v1/me.py's get_current_user), never a
    # client-supplied identity.
    status: str = Field(pattern="^(offered|started|completed|skipped|maybe_later)$")
    last_step_index: int = 0
