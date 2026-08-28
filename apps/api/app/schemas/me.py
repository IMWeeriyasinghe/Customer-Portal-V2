import uuid

from pydantic import BaseModel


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


class MeOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    is_portal_admin: bool
    client_relationships: list[ClientRelationshipOut]
    visible_client_count: int
    visible_employee_count: int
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
