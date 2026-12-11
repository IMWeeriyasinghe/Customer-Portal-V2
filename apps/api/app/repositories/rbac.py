"""
Read access to the RBAC catalogue + a user's active role grants, plus
``seed_rbac_catalogue`` which mirrors the Alembic migration's seed into any
``Base.metadata.create_all``-built schema (tests, dev seed), and the role
grant/revoke mutations (with the last-full-admin safeguard) used by the
role-management endpoints in app/api/v1/admin.py.
"""
import uuid
from datetime import UTC, datetime

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.core.request_cache import invalidate as _invalidate_request_cache
from app.models.rbac import (
    PERMISSION_CATALOGUE,
    ROLE_CATALOGUE,
    ROLE_PERMISSIONS,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    Permission,
    Role,
    RolePermission,
    UserPermissionGrant,
    UserRole,
)
from app.models.user import User


def seed_rbac_catalogue(db: Session) -> None:
    """
    Idempotently ensure the fixed permission catalogue, the four grantable
    roles, and their role_permissions edges exist - upserting descriptions so
    a catalogue text change is picked up without a new row. Never touches
    ``user_roles``. Safe to call repeatedly (dev seed, every test fixture that
    exercises RBAC).
    """
    perm_by_key: dict[str, Permission] = {p.key: p for p in db.query(Permission).all()}
    for key, description in PERMISSION_CATALOGUE.items():
        existing = perm_by_key.get(key)
        if existing is None:
            existing = Permission(key=key, description=description)
            db.add(existing)
            db.flush()
            perm_by_key[key] = existing
        elif existing.description != description:
            existing.description = description

    role_by_key: dict[str, Role] = {r.key: r for r in db.query(Role).all()}
    for key, meta in ROLE_CATALOGUE.items():
        existing_role = role_by_key.get(key)
        if existing_role is None:
            existing_role = Role(
                key=key,
                display_name=meta["display_name"],
                description=meta["description"],
                is_system=True,
            )
            db.add(existing_role)
            db.flush()
            role_by_key[key] = existing_role
        else:
            existing_role.display_name = meta["display_name"]
            existing_role.description = meta["description"]

    existing_edges = {(rp.role_id, rp.permission_id) for rp in db.query(RolePermission).all()}
    for role_key, permission_keys in ROLE_PERMISSIONS.items():
        role = role_by_key[role_key]
        for permission_key in permission_keys:
            permission = perm_by_key[permission_key]
            edge = (role.id, permission.id)
            if edge not in existing_edges:
                db.add(RolePermission(role_id=role.id, permission_id=permission.id))
                existing_edges.add(edge)

    db.commit()


def get_role_by_key(db: Session, key: str) -> Role | None:
    return db.query(Role).filter(Role.key == key).first()


def active_role_keys_for_user(db: Session, user_id: uuid.UUID) -> set[str]:
    """Keys of every role the user currently, actively holds (revoked_at IS NULL)."""
    rows = (
        db.query(Role.key)
        .join(UserRole, UserRole.role_id == Role.id)
        .filter(UserRole.user_id == user_id, UserRole.revoked_at.is_(None))
        .all()
    )
    return {row[0] for row in rows}


def active_role_keys_for_users(
    db: Session, user_ids: list[uuid.UUID] | set[uuid.UUID]
) -> dict[uuid.UUID, set[str]]:
    """
    Batch form of active_role_keys_for_user - one query for many users, so the
    admin user list can show every user's roles without an N+1. Every id in
    ``user_ids`` is present in the result (empty set if the user holds none).
    """
    ids = list(user_ids)
    if not ids:
        return {}
    rows = (
        db.query(UserRole.user_id, Role.key)
        .join(Role, Role.id == UserRole.role_id)
        .filter(UserRole.user_id.in_(ids), UserRole.revoked_at.is_(None))
        .all()
    )
    out: dict[uuid.UUID, set[str]] = {uid: set() for uid in ids}
    for user_id, key in rows:
        out.setdefault(user_id, set()).add(key)
    return out


def permission_keys_for_role_keys(db: Session, role_keys: set[str]) -> set[str]:
    """Union of permission keys granted by the given role keys (baseline excluded)."""
    if not role_keys:
        return set()
    rows = (
        db.query(Permission.key)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .filter(Role.key.in_(role_keys))
        .all()
    )
    return {row[0] for row in rows}


def grant_role(
    db: Session, *, user_id: uuid.UUID, role_key: str, granted_by_user_id: uuid.UUID
) -> tuple[UserRole, bool]:
    """
    Grants a role, idempotently. user_roles' UNIQUE(user_id, role_id)
    constraint (migration a0b1c2d3e4f5) means a second grant for the same
    pair is never a fresh INSERT: an existing revoked row is reactivated in
    place, an existing active row is left untouched. Returns (row, changed) -
    the caller uses `changed` to decide whether to audit + commit.

    Raises ValueError for an unknown role_key - callers are expected to
    validate against FIXED_GRANTABLE_ROLES first for a clean 400, this is a
    defensive backstop.
    """
    _invalidate_request_cache(db, "perms")
    role = get_role_by_key(db, role_key)
    if role is None:
        raise ValueError(f"Unknown role key: {role_key}")

    now = datetime.now(UTC)
    existing = db.query(UserRole).filter(UserRole.user_id == user_id, UserRole.role_id == role.id).first()
    if existing is None:
        row = UserRole(user_id=user_id, role_id=role.id, granted_by_user_id=granted_by_user_id, granted_at=now)
        db.add(row)
        db.flush()
        return row, True
    if existing.revoked_at is not None:
        existing.revoked_at = None
        existing.revoked_by_user_id = None
        existing.granted_by_user_id = granted_by_user_id
        existing.granted_at = now
        return existing, True
    return existing, False


def revoke_role(
    db: Session, *, user_id: uuid.UUID, role_key: str, revoked_by_user_id: uuid.UUID
) -> UserRole | None:
    """
    Revokes a role, idempotently (UPDATE, never a second row - see
    grant_role). Returns None if the role key is unknown or the user never
    held it; returns the (already-revoked, unchanged) row if it was already
    revoked. The caller checks `row.revoked_at` against the pre-call state
    to decide whether anything actually changed.
    """
    _invalidate_request_cache(db, "perms")
    role = get_role_by_key(db, role_key)
    if role is None:
        return None
    existing = db.query(UserRole).filter(UserRole.user_id == user_id, UserRole.role_id == role.id).first()
    if existing is None or existing.revoked_at is not None:
        return existing
    existing.revoked_at = datetime.now(UTC)
    existing.revoked_by_user_id = revoked_by_user_id
    return existing


def active_permission_keys_for_user(db: Session, user_id: uuid.UUID) -> set[str]:
    """
    Keys of every permission the user currently, actively holds through a
    *direct* per-user grant (revoked_at IS NULL). Additive to role-derived
    capability - see app/services/permissions.py::compute_permissions.
    """
    rows = (
        db.query(UserPermissionGrant.permission_key)
        .filter(UserPermissionGrant.user_id == user_id, UserPermissionGrant.revoked_at.is_(None))
        .all()
    )
    return {row[0] for row in rows}


def active_permission_keys_for_users(
    db: Session, user_ids: list[uuid.UUID] | set[uuid.UUID]
) -> dict[uuid.UUID, set[str]]:
    """
    Batch form of active_permission_keys_for_user - one query for many users so
    the admin user list can flag "has a direct grant" without an N+1. Every id
    in ``user_ids`` is present in the result (empty set if the user holds none).
    """
    ids = list(user_ids)
    if not ids:
        return {}
    rows = (
        db.query(UserPermissionGrant.user_id, UserPermissionGrant.permission_key)
        .filter(UserPermissionGrant.user_id.in_(ids), UserPermissionGrant.revoked_at.is_(None))
        .all()
    )
    out: dict[uuid.UUID, set[str]] = {uid: set() for uid in ids}
    for user_id, key in rows:
        out.setdefault(user_id, set()).add(key)
    return out


def direct_permission_grants_for_user(db: Session, user_id: uuid.UUID) -> list[UserPermissionGrant]:
    """Every direct-grant row for a user (active AND revoked) - for the admin effective-access panel."""
    return (
        db.query(UserPermissionGrant)
        .filter(UserPermissionGrant.user_id == user_id)
        .order_by(UserPermissionGrant.permission_key)
        .all()
    )


def grant_permission(
    db: Session,
    *,
    user_id: uuid.UUID,
    permission_key: str,
    granted_by_user_id: uuid.UUID,
    reason: str,
) -> tuple[UserPermissionGrant, bool]:
    """
    Grants a direct permission, idempotently. UNIQUE(user_id, permission_key)
    (migration b2c3d4e5f6a7) means a second grant for the same pair is never a
    fresh INSERT: an existing revoked row is reactivated in place, an existing
    active row has its reason refreshed but is otherwise left untouched.
    Returns (row, changed) - the caller uses ``changed`` to decide whether to
    audit + commit. Key validation (against GRANTABLE_DIRECT_PERMISSIONS) is the
    caller's responsibility for a clean 400.
    """
    _invalidate_request_cache(db, "perms")
    now = datetime.now(UTC)
    existing = (
        db.query(UserPermissionGrant)
        .filter(
            UserPermissionGrant.user_id == user_id,
            UserPermissionGrant.permission_key == permission_key,
        )
        .first()
    )
    if existing is None:
        row = UserPermissionGrant(
            user_id=user_id,
            permission_key=permission_key,
            granted_by_user_id=granted_by_user_id,
            granted_at=now,
            reason=reason,
        )
        db.add(row)
        db.flush()
        return row, True
    if existing.revoked_at is not None:
        existing.revoked_at = None
        existing.revoked_by_user_id = None
        existing.granted_by_user_id = granted_by_user_id
        existing.granted_at = now
        existing.reason = reason
        return existing, True
    return existing, False


def revoke_permission(
    db: Session, *, user_id: uuid.UUID, permission_key: str, revoked_by_user_id: uuid.UUID
) -> UserPermissionGrant | None:
    """
    Revokes a direct permission, idempotently (UPDATE, never a second row).
    Returns None if the user never held a direct grant for this key; returns
    the (already-revoked, unchanged) row if it was already revoked. The caller
    checks ``row.revoked_at`` against the pre-call state to decide whether
    anything actually changed.
    """
    _invalidate_request_cache(db, "perms")
    existing = (
        db.query(UserPermissionGrant)
        .filter(
            UserPermissionGrant.user_id == user_id,
            UserPermissionGrant.permission_key == permission_key,
        )
        .first()
    )
    if existing is None or existing.revoked_at is not None:
        return existing
    existing.revoked_at = datetime.now(UTC)
    existing.revoked_by_user_id = revoked_by_user_id
    return existing


def count_other_active_full_admins(db: Session, *, exclude_user_id: uuid.UUID) -> int:
    """
    Counts ACTIVE users, excluding exclude_user_id, who are a "full admin"
    by EITHER signal: users.is_portal_admin OR an active portal_administrator
    user_roles grant - the union the architecture plan calls for during the
    is_portal_admin dual-read window (§10), so the last-admin safeguard
    can't be bypassed by revoking one signal while the other still stands.
    """
    boolean_ids = {
        row[0]
        for row in db.query(User.id).filter(User.is_portal_admin == true(), User.id != exclude_user_id).all()
    }
    # v2.28.0: a Portal Super Administrator holds full administrator
    # authority through its own role, so it counts too.
    role_db_ids = [
        r.id
        for r in (get_role_by_key(db, k) for k in (ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR))
        if r is not None
    ]
    role_ids: set[uuid.UUID] = set()
    if role_db_ids:
        role_ids = {
            row[0]
            for row in db.query(UserRole.user_id)
            .filter(
                UserRole.role_id.in_(role_db_ids),
                UserRole.revoked_at.is_(None),
                UserRole.user_id != exclude_user_id,
            )
            .all()
        }
    all_ids = boolean_ids | role_ids
    if not all_ids:
        return 0
    return db.query(User.id).filter(User.id.in_(all_ids), User.is_active == true()).count()
