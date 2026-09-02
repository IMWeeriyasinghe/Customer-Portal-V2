from datetime import datetime

from sqlalchemy import Boolean, DateTime, String
from sqlalchemy import false as sa_false
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin, UUIDPKMixin


class User(UUIDPKMixin, TimestampMixin, Base):
    """
    Canonical portal identity. entra_object_id is the trusted identity after
    first login (FLOW.md §5); email may help pre-match a user but is never
    trusted alone. is_portal_admin is the single global (non-client-scoped)
    role at launch (see FLOW.md §6 revision note) — global admin actions
    must still be independently authorized, not inferred from hidden UI.
    """

    __tablename__ = "users"

    entra_object_id: Mapped[str | None] = mapped_column(String(64), unique=True, index=True, nullable=True)
    email: Mapped[str] = mapped_column(String(320), index=True)
    email_normalized: Mapped[str] = mapped_column(String(320), index=True)
    display_name: Mapped[str] = mapped_column(String(256), default="")
    is_portal_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Permanently protected system owner (app/core/protected_admin.py). When
    # set, this user cannot be demoted, deactivated or deleted through the
    # API or UI, and cannot have this flag cleared by another admin. Kept
    # set at provisioning time for the known owner identity even if the row
    # predates this column.
    is_protected: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=sa_false(), nullable=False
    )
    # Throttle state for the per-request narrow derived-access
    # reconciliation in app/api/deps.py. NULL => never reconciled (a
    # freshly provisioned user), so the next authenticated request runs it
    # once. needs_derived_reconcile is a one-shot flag set by the full
    # sync (or an admin) when this identity must be re-evaluated sooner
    # than the staleness threshold - cleared on the next reconcile.
    derived_access_reconciled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    needs_derived_reconcile: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # Identity fail-closed quarantine. Set when an identity-sensitive event
    # is detected (email changed / duplicate / ambiguous / binding
    # mismatch); while set, compute_scope() ignores every derived grant for
    # this user (direct grants unaffected). Cleared only by a
    # reconciliation that confirms a clean, unambiguous, correctly-bound
    # identity.
    derived_access_quarantined_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
