"""
Permission resolution - the RBAC counterpart to app/services/scope.py's
compute_scope(). "What can this user DO" (capabilities), as opposed to scope's
"what rows can this user SEE" (breadth).

Deny by default: an unrecognized/unheld permission key is simply absent from
PermissionSet.permissions. There is no wildcard/prefix matching.
"""
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.models.rbac import ALL_PERMISSIONS, BASELINE_PERMISSIONS, ROLE_PORTAL_ADMINISTRATOR
from app.models.user import User
from app.repositories.rbac import active_role_keys_for_user, permission_keys_for_role_keys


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

    def has(self, key: str) -> bool:
        return key in self.permissions

    def has_any(self, keys: "list[str] | tuple[str, ...] | set[str]") -> bool:
        return bool(self.permissions & set(keys))

    def has_all(self, keys: "list[str] | tuple[str, ...] | set[str]") -> bool:
        return set(keys) <= self.permissions


EMPTY_PERMISSION_SET = PermissionSet()


def compute_permissions(db: Session, user: User) -> PermissionSet:
    """
    Baseline (dashboard/staff/leave/calendar .view) is granted to every
    *active* user implicitly - never a stored user_roles row (see
    app/models/rbac.py's BASELINE_PERSONA_KEY docstring). Explicit role
    grants add to that. The users.is_portal_admin compatibility shim, kept
    per the architecture plan's staged retirement, grants every permission
    regardless of stored role rows - it remains authoritative until every
    route is converted and the boolean is retired in a later PR.
    """
    if not user.is_active:
        # get_current_user already 401s an inactive user before this can be
        # reached on a real request; this guard just keeps the function
        # correct in isolation (e.g. a direct unit-test call).
        return EMPTY_PERMISSION_SET

    active_roles = active_role_keys_for_user(db, user.id)
    permissions = set(BASELINE_PERMISSIONS) | permission_keys_for_role_keys(db, active_roles)
    roles = set(active_roles)

    if user.is_portal_admin:
        permissions = set(ALL_PERMISSIONS)
        roles.add(ROLE_PORTAL_ADMINISTRATOR)

    return PermissionSet(permissions=frozenset(permissions), roles=frozenset(roles))
