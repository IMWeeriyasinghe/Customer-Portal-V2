"""
Permission resolution - the RBAC counterpart to app/services/scope.py's
compute_scope(). "What can this user DO" (capabilities), as opposed to scope's
"what rows can this user SEE" (breadth).

Deny by default: an unrecognized/unheld permission key is simply absent from
PermissionSet.permissions. There is no wildcard/prefix matching.

Effective permissions = the union of BASELINE, role-derived permissions,
direct per-user grants, and (ALL_PERMISSIONS if the is_portal_admin shim
applies). The direct-grant term is the per-user additive entitlement layer
(user_permission_grants) - it only ever ADDS a capability to one user, never
removes one, and is gated by Settings.entitlements_enabled (default True; a
one-setting kill switch).
"""
from dataclasses import dataclass, field

from sqlalchemy import event as _sa_event
from sqlalchemy.orm import Session
from sqlalchemy.orm import object_session as _object_session

from app.core.config import Settings, get_settings
from app.core.request_cache import cached
from app.core.request_cache import invalidate as _invalidate_request_cache
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, STATUS_ACTIVE, UserClientAssignment
from app.models.client import Client
from app.models.derived_access import GRANT_ACTIVE, KIND_CLIENT_MANAGER, DerivedAccessGrant
from app.models.rbac import (
    ADMINISTRATOR_PERMISSIONS,
    BASELINE_PERMISSIONS,
    PERM_LEAVE_APPROVE,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    SUPER_ADMIN_ONLY_PERMISSIONS,
    UserPermissionGrant,
    UserRole,
)
from app.models.user import User
from app.repositories.rbac import (
    active_permission_keys_for_user,
    active_role_keys_for_user,
    permission_keys_for_role_keys,
)


@dataclass(frozen=True)
class PermissionSet:
    # Every permission key the caller currently holds, baseline included.
    permissions: frozenset[str] = field(default_factory=frozenset)
    # Active *assignable* role keys the caller holds. Never includes the
    # implicit "portal_user" baseline persona (it is not a stored role).
    # Includes "portal_administrator" whenever the is_portal_admin
    # compatibility shim applies, even before/without an actual user_roles
    # row for it, so /me.roles stays accurate during the dual-read window.
    roles: frozenset[str] = field(default_factory=frozenset)
    # Breakdown for the admin effective-access panel ONLY (never consulted on
    # the require_permission hot path - `permissions` above is the union used
    # for every authorization decision). role_permissions = what the caller's
    # roles grant (baseline excluded); direct_permissions = active
    # user_permission_grants keys. For an is_portal_admin-shim caller both are
    # left as computed from real rows (the shim inflates `permissions`, not the
    # breakdown) so the panel still shows what was actually granted.
    role_permissions: frozenset[str] = field(default_factory=frozenset)
    direct_permissions: frozenset[str] = field(default_factory=frozenset)

    def has(self, key: str) -> bool:
        return key in self.permissions

    def has_any(self, keys: "list[str] | tuple[str, ...] | set[str]") -> bool:
        return bool(self.permissions & set(keys))

    def has_all(self, keys: "list[str] | tuple[str, ...] | set[str]") -> bool:
        return set(keys) <= self.permissions


EMPTY_PERMISSION_SET = PermissionSet()


def compute_permissions(db: Session, user: User, *, settings: Settings | None = None) -> PermissionSet:
    """
    Baseline (dashboard/staff/leave/calendar .view) is granted to every
    *active* user implicitly - never a stored user_roles row (see
    app/models/rbac.py's BASELINE_PERSONA_KEY docstring). Explicit role
    grants add to that. A direct per-user grant (user_permission_grants,
    gated by Settings.entitlements_enabled) adds further - additively, never
    a removal. The users.is_portal_admin compatibility shim, kept per the
    architecture plan's staged retirement, grants every permission regardless
    of stored role/grant rows - it remains authoritative until every route is
    converted and the boolean is retired in a later PR.

    Memoised per request (keyed on this Session): a single admin request
    resolves permissions for the actor 2-3 times (route dependency +
    actor-admin guard + View-As-aware resolver). The role/permission mutation
    repo helpers call ``request_cache.invalidate(db, "perms")`` so a read
    after a change in the same request still recomputes.
    """
    settings = settings or get_settings()
    return cached(
        db,
        ("perms", user.id, bool(settings.entitlements_enabled)),
        lambda: _compute_permissions_uncached(db, user, settings),
    )


def _compute_permissions_uncached(db: Session, user: User, settings: Settings) -> PermissionSet:
    if not user.is_active:
        # get_current_user already 401s an inactive user before this can be
        # reached on a real request; this guard just keeps the function
        # correct in isolation (e.g. a direct unit-test call).
        return EMPTY_PERMISSION_SET

    active_roles = active_role_keys_for_user(db, user.id)
    role_permissions = permission_keys_for_role_keys(db, active_roles)
    permissions = set(BASELINE_PERMISSIONS) | role_permissions
    roles = set(active_roles)

    direct_permissions: set[str] = set()
    if settings.entitlements_enabled:
        direct_permissions = active_permission_keys_for_user(db, user.id)
        permissions |= direct_permissions

    if user.is_portal_admin:
        # v2.28.0: the legacy shim grants every ORDINARY administrator
        # permission - never the Portal Super Administrator-only keys
        # (Back of House visibility, global leave approval). A super
        # administrator still holds those through their stored role.
        permissions = set(ADMINISTRATOR_PERMISSIONS) | (permissions & set(SUPER_ADMIN_ONLY_PERMISSIONS))
        roles.add(ROLE_PORTAL_ADMINISTRATOR)

    # v2.31.0 defence in depth: the Super-Administrator-only keys (Back of
    # House visibility, leave.approve_all, leave.approve) are honoured ONLY
    # alongside an active Portal Super Administrator role - never from a
    # stray direct grant row, a role_permissions edge on another role, or
    # any future delegation path. leave.approve is re-derived below from an
    # approving relationship.
    if ROLE_PORTAL_SUPER_ADMINISTRATOR not in active_roles:
        permissions -= set(SUPER_ADMIN_ONLY_PERMISSIONS)

    # v2.28.0 Team Member Leave Approval: leave.approve is a functional
    # capability DERIVED from an approving relationship (never the
    # baseline, never an ordinary administrator). Per-request scope is
    # enforced separately by app/services/leave_approval.py.
    if PERM_LEAVE_APPROVE not in permissions and _holds_approving_relationship(db, user, settings):
        permissions.add(PERM_LEAVE_APPROVE)

    return PermissionSet(
        permissions=frozenset(permissions),
        roles=frozenset(roles),
        role_permissions=frozenset(role_permissions),
        direct_permissions=frozenset(direct_permissions),
    )


_NON_EXTERNAL_CLASSIFICATIONS = ("internal_bench", "needs_review")


def _holds_approving_relationship(db: Session, user: User, settings: Settings) -> bool:
    """
    True when the user holds an ACTIVE Client User / Client Manager
    relationship to a genuine external client (never Internal Bench /
    needs-review), or - when derived-access reads are enabled and the
    identity is not quarantined - an ACTIVE derived Client Manager grant.
    Diji CS, Business Partner and Organisation-wide Viewer never qualify.
    """
    portal = (
        db.query(UserClientAssignment.id)
        .join(Client, Client.id == UserClientAssignment.client_id)
        .filter(
            UserClientAssignment.user_id == user.id,
            UserClientAssignment.status == STATUS_ACTIVE,
            UserClientAssignment.assignment_type.in_((CLIENT_USER, CLIENT_MANAGER)),
            Client.classification.notin_(_NON_EXTERNAL_CLASSIFICATIONS),
        )
        .first()
    )
    if portal is not None:
        return True
    from app.services.derived_access_config import resolve_effective_config

    if user.derived_access_quarantined_at is not None or not resolve_effective_config(db, settings).read_enabled:
        return False
    derived = (
        db.query(DerivedAccessGrant.id)
        .join(Client, Client.id == DerivedAccessGrant.client_id)
        .filter(
            DerivedAccessGrant.user_id == user.id,
            DerivedAccessGrant.status == GRANT_ACTIVE,
            DerivedAccessGrant.kind == KIND_CLIENT_MANAGER,
            Client.classification.notin_(_NON_EXTERNAL_CLASSIFICATIONS),
        )
        .first()
    )
    return derived is not None


def _bust_perms_request_cache(_mapper, _connection, target) -> None:
    """
    Any insert/update/delete of a row ``compute_permissions`` reads
    (``user_roles``, ``user_permission_grants``, or ``users.is_portal_admin``)
    drops this request's memoised permission sets, so a later read in the same
    request/session recomputes - including a direct ORM mutation
    (``grant.revoked_at = ...``) that bypasses the repo helpers. Fires on
    flush; ``invalidate`` never itself flushes, so there is no recursion.
    """
    session = _object_session(target)
    if session is not None:
        _invalidate_request_cache(session, "perms")


for _perm_source_model in (UserRole, UserPermissionGrant, User, UserClientAssignment, DerivedAccessGrant):
    for _perm_source_event in ("after_insert", "after_update", "after_delete"):
        _sa_event.listen(_perm_source_model, _perm_source_event, _bust_perms_request_cache)
