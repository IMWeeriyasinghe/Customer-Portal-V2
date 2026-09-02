"""
Application-level operational config for derived Business Partner /
Client Manager access — the database-backed replacement for controlling
this feature only through hidden App Service settings (see
app/services/derived_access_config.py, docs/DERIVED_ACCESS_ROLLOUT.md).

Single row per database (`id` is always "singleton" — mirrors
`SyncLock`'s single-row-by-fixed-id pattern in app/models/sync.py).
Deliberately its own tiny table, not folded into an existing settings
table, so a state-machine change here is trivially auditable and never
entangled with an unrelated write.

Precedence (enforced in app/services/derived_access_config.py, never
here): DERIVED_ACCESS_EMERGENCY_DISABLE (env var) overrides everything;
otherwise this row (if present) is authoritative; otherwise the legacy
DERIVED_ACCESS_* env-var / Bicep defaults apply (pre-this-feature
compatibility, and the shape a fresh/un-migrated database is in).
"""
import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.base import TimestampMixin

SINGLETON_ID = "singleton"

# Guided workflow: Preview (not persisted - a read-only diagnostic, see
# derived_access.reconcile_all(dry_run=True)) -> Reconcile ("Reconcile all
# users" moves NEW -> RECONCILED) -> Review (a human step, no state of its
# own) -> Activate (RECONCILED/PAUSED -> ACTIVE) -> Automatic maintenance
# (only settable while ACTIVE).
PHASE_NEW = "NEW"
PHASE_RECONCILED = "RECONCILED"
PHASE_ACTIVE = "ACTIVE"
PHASE_PAUSED = "PAUSED"
DERIVED_ACCESS_PHASES = (PHASE_NEW, PHASE_RECONCILED, PHASE_ACTIVE, PHASE_PAUSED)


class DerivedAccessConfig(TimestampMixin, Base):
    __tablename__ = "derived_access_config"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    phase: Mapped[str] = mapped_column(String(16), default=PHASE_NEW, nullable=False)
    # Only takes effect while phase == ACTIVE (see resolve_effective_config)
    # - "Automatic login reconciliation must not be enabled while
    # derived-access reading is paused" is enforced structurally this way,
    # not by a separate rule that could drift.
    auto_maintenance_enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_reconcile_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # derived_access.FullReconcileResult.as_step_result(dry_run=False) -
    # aggregate counts only, never employee/user identifiers.
    last_reconcile_result: Mapped[dict] = mapped_column(JSON, default=dict)
    last_reconcile_actor_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
