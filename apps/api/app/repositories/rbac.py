"""
Read access to the RBAC catalogue + a user's active role grants, plus
``seed_rbac_catalogue`` which mirrors the Alembic migration's seed into any
``Base.metadata.create_all``-built schema (tests, dev seed).

Mutation (granting/revoking a role) is deliberately not here yet - it lands with
the "User access & Team assignments" cutover, alongside the actor-scope and
last-administrator safeguards it depends on (see the architecture plan §5/§10).
"""
import uuid

from sqlalchemy.orm import Session

from app.models.rbac import (
    PERMISSION_CATALOGUE,
    ROLE_CATALOGUE,
    ROLE_PERMISSIONS,
    Permission,
    Role,
    RolePermission,
    UserRole,
)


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
