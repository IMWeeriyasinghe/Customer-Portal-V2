"""
Shared audience rules for server-filtered content (What's New, Help Centre,
guided tours and the Portal Assistant).

This is a PRESENTATION filter over the existing View-As-aware objects (Scope,
PermissionSet and the client_services eligibility map). It never grants
anything: every feature endpoint still enforces its own authorization.
"""
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from app.core.config import Settings
from app.models.rbac import ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR
from app.services.permissions import PermissionSet
from app.services.scope import Scope

EnvKey = Literal["dev", "uat", "prod"]


@dataclass(frozen=True)
class Applicability:
    """Every present condition must hold (AND). An empty rule means any signed-in user."""

    any_permissions: tuple[str, ...] = ()
    all_permissions: tuple[str, ...] = ()
    # CLIENT_USER / CLIENT_MANAGER / DIJI_CS - matched against the viewer's
    # ACTIVE client relationships, any-of.
    assignment_types: tuple[str, ...] = ()
    # Effective function roles, any-of. Use this, not is_portal_admin, to match
    # endpoints that require the portal_administrator ROLE: it also covers an
    # administrator who holds the role without the legacy flag.
    roles: tuple[str, ...] = ()
    is_portal_admin: bool | None = None
    is_business_partner: bool | None = None
    # Service keys from app.services.client_services ("brochures",
    # "merchandise"): the viewer must be eligible for at least one client
    # for at least one of them. Already honours each service's Settings
    # flag and the View-As read rules.
    client_services: tuple[str, ...] = ()
    # Names of boolean Settings attributes that must all be true in the
    # running environment (feature enablement / rollout flags).
    requires_settings: tuple[str, ...] = ()
    # Server-only: the viewer must be able to see at least one of these
    # clients. Never serialized.
    client_ids: frozenset[str] = field(default_factory=frozenset)
    # Environments where the content may appear. Empty means all of them.
    environments: tuple[EnvKey, ...] = ()
    # Alternative audiences: when present, at least one nested rule must
    # hold, in addition to every condition above.
    any_of: tuple["Applicability", ...] = ()


def env_key(settings: Settings) -> EnvKey:
    if settings.environment == "uat":
        return "uat"
    if settings.environment == "prod":
        return "prod"
    return "dev"  # dev, azure-dev, test


def _held_roles(permissions: PermissionSet) -> frozenset[str]:
    """(v2.29.0) Portal Super Administrator is a superset of Portal
    Administrator, so administrator-applicable content applies to it too."""
    if ROLE_PORTAL_SUPER_ADMINISTRATOR in permissions.roles:
        return permissions.roles | {ROLE_PORTAL_ADMINISTRATOR}
    return permissions.roles


def applies(
    rule: Applicability,
    *,
    scope: Scope,
    permissions: PermissionSet,
    client_services: Mapping[str, list[uuid.UUID]],
    settings: Settings,
) -> bool:
    if rule.environments and env_key(settings) not in rule.environments:
        return False
    if rule.is_portal_admin is not None and scope.full_admin != rule.is_portal_admin:
        return False
    if rule.is_business_partner is not None and scope.derived_business_partner != rule.is_business_partner:
        return False
    if rule.assignment_types:
        held = {r.assignment_type for r in scope.client_relationships}
        if not held.intersection(rule.assignment_types):
            return False
    if rule.all_permissions and not all(permissions.has(k) for k in rule.all_permissions):
        return False
    if rule.any_permissions and not any(permissions.has(k) for k in rule.any_permissions):
        return False
    if rule.roles and not _held_roles(permissions).intersection(rule.roles):
        return False
    if rule.client_services and not any(client_services.get(k) for k in rule.client_services):
        return False
    if rule.requires_settings and not all(bool(getattr(settings, name, False)) for name in rule.requires_settings):
        return False
    if rule.client_ids and not scope.full_admin:
        visible = {str(c) for c in scope.visible_client_ids}
        if not visible.intersection(rule.client_ids):
            return False
    if rule.any_of:
        return any(
            applies(
                alternative,
                scope=scope,
                permissions=permissions,
                client_services=client_services,
                settings=settings,
            )
            for alternative in rule.any_of
        )
    return True
