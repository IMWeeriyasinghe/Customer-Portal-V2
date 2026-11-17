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

Deliberately NOT eligible through breadth alone: Portal Administrator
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

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, DIJI_CS
from app.models.client import Client
from app.models.rbac import PERM_CLIENT_DOCUMENTS_VIEW
from app.services.permissions import PermissionSet
from app.services.scope import Scope

DOCUMENT_RELATIONSHIP_TYPES: frozenset[str] = frozenset({CLIENT_USER, CLIENT_MANAGER, DIJI_CS})

SERVICE_BROCHURES = "brochures"


def _eligible_external_client_ids(db: Session, candidate_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
    ids = set(candidate_ids)
    if not ids:
        return set()
    rows = (
        db.query(Client.id)
        .filter(
            Client.id.in_(ids),
            Client.is_active.is_(True),
            Client.is_internal_bench.is_(False),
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
    related = {
        r.client_id for r in scope.client_relationships if r.assignment_type in DOCUMENT_RELATIONSHIP_TYPES
    }
    return _eligible_external_client_ids(db, related)


def client_services_for_me(
    db: Session, scope: Scope, permissions: PermissionSet, settings: Settings
) -> dict[str, list[uuid.UUID]]:
    """{service_key: sorted eligible client ids}; a service with no eligible client is omitted."""
    out: dict[str, list[uuid.UUID]] = {}
    brochures = document_eligible_client_ids(db, scope, permissions, settings)
    if brochures:
        out[SERVICE_BROCHURES] = sorted(brochures, key=str)
    return out
