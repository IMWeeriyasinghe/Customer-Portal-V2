"""
Low-level persistence helpers for derived access grants and suppressions.

None of these commit - the caller owns the transaction boundary
(app/api/deps.py commits the per-login narrow reconcile;
app/services/sync/orchestrator.py owns the full-sync transaction; the
admin endpoints commit their own single action). This is deliberate: the
reconciler must compose inside the sync's one big transaction (and its
dry-run rollback) without a mid-run commit.
"""
import uuid
from datetime import datetime

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.models.derived_access import (
    GRANT_ACTIVE,
    GRANT_REVOKED,
    DerivedAccessGrant,
    DerivedAccessSuppression,
)


def grants_for_user(db: Session, user_id: uuid.UUID) -> list[DerivedAccessGrant]:
    return (
        db.query(DerivedAccessGrant)
        .filter(DerivedAccessGrant.user_id == user_id)
        .order_by(DerivedAccessGrant.kind, DerivedAccessGrant.source_key)
        .all()
    )


def active_grants_for_user(db: Session, user_id: uuid.UUID) -> list[DerivedAccessGrant]:
    return (
        db.query(DerivedAccessGrant)
        .filter(
            DerivedAccessGrant.user_id == user_id,
            DerivedAccessGrant.status == GRANT_ACTIVE,
        )
        .all()
    )


def user_ids_with_any_grant(db: Session) -> set[uuid.UUID]:
    return {row[0] for row in db.query(DerivedAccessGrant.user_id).distinct().all()}


def create_grant(
    db: Session,
    *,
    user_id: uuid.UUID,
    entra_object_id: str,
    kind: str,
    source: str,
    source_key: str,
    now: datetime,
    client_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
    manager_scope: str | None = None,
) -> DerivedAccessGrant:
    grant = DerivedAccessGrant(
        user_id=user_id,
        entra_object_id=entra_object_id or "",
        kind=kind,
        client_id=client_id,
        employee_id=employee_id,
        manager_scope=manager_scope,
        status=GRANT_ACTIVE,
        source=source,
        source_key=source_key,
        first_derived_at=now,
        last_verified_at=now,
    )
    db.add(grant)
    db.flush()
    return grant


def reactivate_grant(db: Session, grant: DerivedAccessGrant, *, entra_object_id: str, now: datetime) -> None:
    grant.status = GRANT_ACTIVE
    grant.revoked_at = None
    grant.last_verified_at = now
    grant.entra_object_id = entra_object_id or grant.entra_object_id
    db.flush()


def verify_grant(db: Session, grant: DerivedAccessGrant, *, entra_object_id: str, now: datetime) -> None:
    grant.last_verified_at = now
    if entra_object_id and grant.entra_object_id != entra_object_id:
        grant.entra_object_id = entra_object_id
    db.flush()


def revoke_grant(db: Session, grant: DerivedAccessGrant, *, now: datetime) -> None:
    if grant.status == GRANT_ACTIVE:
        grant.status = GRANT_REVOKED
        grant.revoked_at = now
        db.flush()


def active_suppressions(db: Session, *, now: datetime) -> list[DerivedAccessSuppression]:
    rows = (
        db.query(DerivedAccessSuppression)
        .filter(DerivedAccessSuppression.is_active == true())
        .all()
    )
    out = []
    for row in rows:
        expires_at = row.expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=now.tzinfo)
        if expires_at is None or expires_at > now:
            out.append(row)
    return out


def active_suppression_keys(db: Session, *, now: datetime) -> set[str]:
    return {s.suppression_key for s in active_suppressions(db, now=now)}
