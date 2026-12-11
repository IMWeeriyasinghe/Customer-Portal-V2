"""
Client Services eligibility (v2.16.0) - the ONE place that decides which
clients' services a user may use. GET /api/v1/me (to show/hide the nav entry
and hub cards) and every Client Services endpoint (to authorize) call the same
functions, so the UI rule and the enforcement rule cannot drift.

Rule: the capability key is necessary but never sufficient. A user must also
hold an ACTIVE relationship of an allowed type to the client:
- Brochures: Client User, Client Manager (client-wide or team-scoped, portal
  or BambooHR-derived) or Diji CS.
- (v2.17.0) Merchandise: Client User or Client Manager only.
- (v2.29.0) Merchandise, Portal Super Administrator: any active external
  client, chosen EXPLICITLY per request (the catalogue reports
  client_selection_required so the form never pre-selects one). Ordinary
  Portal Administrators are deliberately unchanged (no submission).
- (v2.30.0) Brochures, Portal Super Administrator: read access to every
  active external client's documents (the global view), narrowed with
  explicit client and audience filters - no client relationship is created
  or implied. The role is read from the EFFECTIVE (View-As-aware)
  permissions, so a View-As session always shows the target's own scope.

Deliberately NOT eligible through breadth alone (apart from the Super
Administrator rules above): Portal Administrator
(`unrestricted`), Organisation-wide Viewer (`all_clients_read`), Business
Partner employee-level grants, or any Management permission. Dijital staff
manage and inspect documents through Management instead. A client must also
be active and classified "external" (never internal bench, Dijital Team or
needs-review).

`scope.client_relationships` already contains only ACTIVE relationships
(revoked ones never enter it) and already drops bench clients for external
roles - see app/services/scope.py::compute_scope.
"""
import uuid
from collections.abc import Iterable

from sqlalchemy import false, true
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, DIJI_CS
from app.models.client import Client
from app.models.rbac import (
    PERM_CLIENT_DOCUMENTS_VIEW,
    PERM_MERCHANDISE_REQUESTS_SUBMIT,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
)
from app.services.permissions import PermissionSet
from app.services.scope import Scope

DOCUMENT_RELATIONSHIP_TYPES: frozenset[str] = frozenset({CLIENT_USER, CLIENT_MANAGER, DIJI_CS})
# Merchandise is a customer-side request: Diji CS (internal staff) is excluded.
MERCHANDISE_RELATIONSHIP_TYPES: frozenset[str] = frozenset({CLIENT_USER, CLIENT_MANAGER})

SERVICE_BROCHURES = "brochures"
SERVICE_MERCHANDISE = "merchandise"


def _eligible_external_client_ids(db: Session, candidate_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    ids = set(candidate_ids)
    if not ids:
        return set()
    rows = (
        db.query(Client.id)
        .filter(
            Client.id.in_(ids),
            Client.is_active == true(),
            Client.is_internal_bench == false(),
            Client.classification == "external",
        )
        .all()
    )
    return {r[0] for r in rows}


def document_eligible_client_ids(
    db: Session, scope: Scope, permissions: PermissionSet, settings: Settings
) -> set[uuid.UUID]:
    """Clients whose documents this (effective, View-As-aware) user may list and read."""
    if not settings.client_documents_enabled or not permissions.has(PERM_CLIENT_DOCUMENTS_VIEW):
        return set()
    if documents_global_view(permissions):
        return _all_eligible_external_client_ids(db)
    related = {
        r.client_id for r in scope.client_relationships if r.assignment_type in DOCUMENT_RELATIONSHIP_TYPES
    }
    return _eligible_external_client_ids(db, related)


def _all_eligible_external_client_ids(db: Session) -> set[uuid.UUID]:
    rows = (
        db.query(Client.id)
        .filter(
            Client.is_active == true(),
            Client.is_internal_bench == false(),
            Client.classification == "external",
        )
        .all()
    )
    return {r[0] for r in rows}


def documents_global_view(permissions: PermissionSet) -> bool:
    """(v2.30.0) True for a Portal Super Administrator (effective identity):
    Brochures & Documents shows every active external client's documents,
    with client and audience filters, without any client relationship.
    Ordinary Portal Administrators are deliberately unchanged."""
    return ROLE_PORTAL_SUPER_ADMINISTRATOR in permissions.roles


def merchandise_requires_client_selection(actor_permissions: PermissionSet) -> bool:
    """(v2.29.0) True for a Portal Super Administrator: they have no client
    relationship of their own, so every request names the client explicitly
    and the form must never pre-select one."""
    return ROLE_PORTAL_SUPER_ADMINISTRATOR in actor_permissions.roles


def merchandise_eligible_client_ids(
    db: Session, actor_scope: Scope, actor_permissions: PermissionSet, settings: Settings
) -> set[uuid.UUID]:
    """Clients the REAL signed-in user may submit merchandise requests for.
    Callers must pass the actor's own scope/permissions (never a View-As
    target's) and must refuse submission while View-As is active."""
    if not settings.merchandise_requests_enabled or not actor_permissions.has(PERM_MERCHANDISE_REQUESTS_SUBMIT):
        return set()
    if merchandise_requires_client_selection(actor_permissions):
        # The Super Administrator role itself is the authority; the chosen
        # client is still validated against this set server-side.
        return _all_eligible_external_client_ids(db)
    related = {
        r.client_id
        for r in actor_scope.client_relationships
        if r.assignment_type in MERCHANDISE_RELATIONSHIP_TYPES
    }
    return _eligible_external_client_ids(db, related)


def client_services_for_me(
    db: Session,
    scope: Scope,
    permissions: PermissionSet,
    settings: Settings,
    *,
    view_as_active: bool = False,
) -> dict[str, list[uuid.UUID]]:
    """{service_key: sorted eligible client ids}; a service with no eligible client is omitted.

    `scope`/`permissions` are the View-As-aware effective identity's, so an
    administrator previewing a customer sees exactly the customer's Client
    Services navigation - merchandise included (v2.17.2). Visibility is not
    permission to act: while View-As is active /me also reports
    client_services_read_only=True, and every submit/modify endpoint refuses
    the request (require_no_active_view_as) and authorizes submissions on the
    REAL actor's own relationships only (merchandise_eligible_client_ids)."""
    del view_as_active  # visibility no longer differs; kept for call-site clarity
    out: dict[str, list[uuid.UUID]] = {}
    brochures = document_eligible_client_ids(db, scope, permissions, settings)
    if brochures:
        out[SERVICE_BROCHURES] = sorted(brochures, key=str)
    merchandise = merchandise_eligible_client_ids(db, scope, permissions, settings)
    if merchandise:
        out[SERVICE_MERCHANDISE] = sorted(merchandise, key=str)
    return out
