"""
Materialized, provenance-bearing derived access (approved hybrid model).

A `DerivedAccessGrant` row is produced only by reconciliation
(app/services/derived_access.py) from an authoritative BambooHR
relationship - Reports-To for Business Partner, Client Details / the
client_managers relationship for Client Manager. It is never written by
an admin action directly (admins suppress or trigger reconciliation);
it is read additively by app/services/scope.py::compute_scope.

Every grant records where it came from (`source`, `source_key`), when
(`first_derived_at`), when it was last confirmed still valid
(`last_verified_at`), and the Entra identity it is bound to
(`entra_object_id`, denormalized so a stale user email can never silently
re-target a grant). Removal is a soft revoke (`status=REVOKED`,
`revoked_at`) - history is retained.

`client_id` / `employee_id` are deliberately plain Uuid columns, not
foreign keys: a derived grant must outlive a purged employee row or a
churned client and be closed by the next reconciliation, never
cascade-deleted (same rationale as `PortalPreassignment.client_id_hint`).
"""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin

# kind
KIND_BUSINESS_PARTNER = "BUSINESS_PARTNER"
KIND_CLIENT_MANAGER = "CLIENT_MANAGER"
DERIVED_KINDS = (KIND_BUSINESS_PARTNER, KIND_CLIENT_MANAGER)

# status
GRANT_ACTIVE = "ACTIVE"
GRANT_REVOKED = "REVOKED"

# source
SOURCE_REPORTS_TO = "BAMBOOHR_REPORTS_TO"
SOURCE_CLIENT_DETAILS = "BAMBOOHR_CLIENT_DETAILS"

# manager_scope value carried by a derived Client Manager grant - always
# TEAM_SCOPED. A derived grant is NEVER CLIENT_WIDE (approved decision):
# being the only known manager for a client is not evidence of client-wide
# authority. CLIENT_WIDE requires an explicit admin/pre-assignment grant.
DERIVED_MANAGER_SCOPE = "TEAM_SCOPED"


def bp_source_key(user_id: uuid.UUID, employee_id: uuid.UUID) -> str:
    return f"derived:bp:{user_id}:{employee_id}"


def cm_source_key(user_id: uuid.UUID, client_id: uuid.UUID) -> str:
    return f"derived:cm:{user_id}:{client_id}"


class DerivedAccessGrant(UUIDPKMixin, TimestampMixin, Base):
    __tablename__ = "derived_access_grants"

    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    # Binding evidence - the Entra object id this grant belongs to, copied
    # from users.entra_object_id at derive time. Reconciliation re-asserts
    # it still matches the live user row; a mismatch fails closed.
    entra_object_id: Mapped[str] = mapped_column(String(64), index=True)
    kind: Mapped[str] = mapped_column(String(32))
    client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # CM only
    employee_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)  # BP only
    manager_scope: Mapped[str | None] = mapped_column(String(16), nullable=True)  # TEAM_SCOPED for CM
    status: Mapped[str] = mapped_column(String(16), default=GRANT_ACTIVE, nullable=False)
    source: Mapped[str] = mapped_column(String(32))
    source_key: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    first_derived_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_verified_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DerivedAccessSuppression(UUIDPKMixin, TimestampMixin, Base):
    """
    A durable admin exception. While active, reconciliation must not
    (re)create the grant whose `source_key` equals this `suppression_key`,
    and must revoke it if it is currently ACTIVE. Never expressed by
    editing BambooHR-synced source data.
    """

    __tablename__ = "derived_access_suppressions"

    suppression_key: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True, index=True)
    client_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    employee_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    reason: Mapped[str] = mapped_column(String(512))
    suppressed_by_user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    suppressed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lifted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    lifted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
