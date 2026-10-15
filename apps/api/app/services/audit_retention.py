"""
Audit retention (Phase 7 completion - application side, no cloud resource).

  * the singleton config row (hot + cold windows per class, job state),
  * ``plan_retention_sweep`` - read-only projection of rows past their hot
    window per class,
  * ``audit_holds`` matching - a legal/investigation hold exempts a row from
    archive+purge forever,
  * ``run_retention_job`` - the archive-then-verify-then-purge orchestrator:
    disabled by default (Settings.audit_retention_job_enabled), supports a
    dry run, computes purge-eligibility (past hot+cold, not held), archives a
    bounded batch through app/services/audit_archive.py, VERIFIES the archive
    (row count + checksum), and only then physically deletes exactly those
    verified rows. Refuses to purge anything the archive step could not
    verify. Idempotent. Every run is audited.

The Azure Blob (cool + WORM) cold store is the only piece needing a cloud
resource - blocked pending approval (docs/operations/AUDIT_RETENTION.md).
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.audit_hold import (
    HOLD_SCOPE_ACTION,
    HOLD_SCOPE_ACTOR,
    HOLD_SCOPE_ALL,
    HOLD_SCOPE_TARGET,
    AuditHold,
)
from app.models.audit_retention_config import SINGLETON_ID, AuditRetentionConfig
from app.services.audit import record_audit_event
from app.services.audit_archive import NullArchiveAdapter, get_archive_adapter
from app.services.audit_classification import audit_action_class

logger = logging.getLogger("app.audit_retention")

RETENTION_CLASS_AUTH = "auth"
RETENTION_CLASS_ADMIN = "admin"
RETENTION_CLASS_OPERATIONAL = "operational"
RETENTION_CLASSES = (RETENTION_CLASS_AUTH, RETENTION_CLASS_ADMIN, RETENTION_CLASS_OPERATIONAL)

_AUTH_ACTION_PREFIXES = ("auth.", "view_as.")


def retention_class(action: str) -> str:
    """
    Which retention window governs an audit action:
      * authentication / session events (auth.*, view_as.*)  -> "auth"
      * automated execution results (audit_action_class == operational) -> "operational"
      * everything else (roles, permissions, relationships, config, purge) -> "admin"
    """
    if any(action.startswith(p) for p in _AUTH_ACTION_PREFIXES):
        return RETENTION_CLASS_AUTH
    if audit_action_class(action) == "operational":
        return RETENTION_CLASS_OPERATIONAL
    return RETENTION_CLASS_ADMIN


def get_or_create_retention_config(db: Session) -> AuditRetentionConfig:
    row = db.get(AuditRetentionConfig, SINGLETON_ID)
    if row is None:
        row = AuditRetentionConfig(id=SINGLETON_ID)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@dataclass(frozen=True)
class RetentionSweepPlan:
    now: datetime
    total_rows: int
    # class -> {"hot_days": int, "cutoff": iso, "rows_past_hot_window": int}
    by_class: dict[str, dict]

    def as_dict(self) -> dict:
        return {
            "now": self.now.isoformat(),
            "total_rows": self.total_rows,
            "by_class": self.by_class,
            "note": (
                "Read-only projection. No rows are archived or deleted in this phase "
                "(docs/operations/AUDIT_RETENTION.md)."
            ),
        }


def plan_retention_sweep(db: Session, *, config: AuditRetentionConfig | None = None) -> RetentionSweepPlan:
    """
    Reports, per retention class, how many audit_events rows are older than the
    class's hot window. Pure projection - never mutates a row. Iterates the
    distinct action strings (a small set) and buckets their counts, so it is
    one GROUP BY plus arithmetic, not a full-table scan in Python.
    """
    config = config or get_or_create_retention_config(db)
    now = datetime.now(UTC)
    hot_days = {
        RETENTION_CLASS_AUTH: config.auth_hot_days,
        RETENTION_CLASS_ADMIN: config.admin_hot_days,
        RETENTION_CLASS_OPERATIONAL: config.operational_hot_days,
    }
    cutoffs = {cls: now - timedelta(days=days) for cls, days in hot_days.items()}

    total_rows = db.query(func.count(AuditEvent.id)).scalar() or 0
    rows_past = {cls: 0 for cls in RETENTION_CLASSES}
    distinct_actions = [row[0] for row in db.query(AuditEvent.action).distinct()]
    for action in distinct_actions:
        cls = retention_class(action)
        past = (
            db.query(func.count(AuditEvent.id))
            .filter(AuditEvent.action == action, AuditEvent.created_at < cutoffs[cls])
            .scalar()
            or 0
        )
        rows_past[cls] += past

    by_class = {
        cls: {
            "hot_days": hot_days[cls],
            "cutoff": cutoffs[cls].isoformat(),
            "rows_past_hot_window": rows_past[cls],
        }
        for cls in RETENTION_CLASSES
    }
    return RetentionSweepPlan(now=now, total_rows=total_rows, by_class=by_class)


# --------------------------------------------------------------------------- #
# Legal / investigation holds                                                 #
# --------------------------------------------------------------------------- #


def active_holds(db: Session) -> list[AuditHold]:
    return db.query(AuditHold).filter(AuditHold.released_at.is_(None)).all()


def _row_matches_any_hold(row: AuditEvent, holds: list[AuditHold]) -> bool:
    for h in holds:
        if h.scope_kind == HOLD_SCOPE_ALL:
            return True
        if h.scope_kind == HOLD_SCOPE_ACTION and row.action == h.scope_value:
            return True
        if h.scope_kind == HOLD_SCOPE_ACTOR and str(row.actor_user_id) == h.scope_value:
            return True
        if h.scope_kind == HOLD_SCOPE_TARGET and row.target_id == h.scope_value:
            return True
    return False


# --------------------------------------------------------------------------- #
# Archive + verified purge job                                                #
# --------------------------------------------------------------------------- #


@dataclass
class RetentionJobResult:
    dry_run: bool
    enabled: bool
    now: datetime
    adapter: str
    candidates_considered: int
    held_excluded: int
    archived_count: int
    archive_location: str
    archive_verified: bool
    purged_count: int
    refused_reason: str | None = None
    class_cutoffs: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "dry_run": self.dry_run,
            "enabled": self.enabled,
            "now": self.now.isoformat(),
            "adapter": self.adapter,
            "candidates_considered": self.candidates_considered,
            "held_excluded": self.held_excluded,
            "archived_count": self.archived_count,
            "archive_location": self.archive_location,
            "archive_verified": self.archive_verified,
            "purged_count": self.purged_count,
            "refused_reason": self.refused_reason,
            "class_cutoffs": self.class_cutoffs,
        }


def _purge_cutoffs(config: AuditRetentionConfig, now: datetime) -> dict[str, datetime]:
    """A row is purge-eligible once older than hot + cold days for its class."""
    total = {
        RETENTION_CLASS_AUTH: config.auth_hot_days + config.auth_cold_days,
        RETENTION_CLASS_ADMIN: config.admin_hot_days + config.admin_cold_days,
        RETENTION_CLASS_OPERATIONAL: config.operational_hot_days + config.operational_cold_days,
    }
    return {cls: now - timedelta(days=days) for cls, days in total.items()}


def _eligible_rows(
    db: Session, config: AuditRetentionConfig, now: datetime, *, limit: int
) -> tuple[list[AuditEvent], int, dict[str, datetime]]:
    """
    Oldest-first audit rows past hot+cold for their class. Returns
    (kept_rows, held_excluded_count, cutoffs). The class window is expressed
    as a single OR of (action-in-class AND created_at < class-cutoff), so the
    filter runs in SQL, not Python.
    """
    cutoffs = _purge_cutoffs(config, now)
    # Bucket the (small) distinct action set by class.
    actions_by_class: dict[str, list[str]] = {c: [] for c in RETENTION_CLASSES}
    for (action,) in db.query(AuditEvent.action).distinct():
        actions_by_class[retention_class(action)].append(action)
    clauses = [
        (AuditEvent.action.in_(actions) & (AuditEvent.created_at < cutoffs[cls]))
        for cls, actions in actions_by_class.items()
        if actions
    ]
    if not clauses:
        return [], 0, cutoffs
    # Over-fetch so hold exclusion still yields up to `limit` real candidates.
    raw = (
        db.query(AuditEvent)
        .filter(or_(*clauses))
        .order_by(AuditEvent.created_at.asc(), AuditEvent.id.asc())
        .limit(limit * 4)
        .all()
    )
    holds = active_holds(db)
    kept, held = [], 0
    for row in raw:
        if _row_matches_any_hold(row, holds):
            held += 1
            continue
        kept.append(row)
        if len(kept) >= limit:
            break
    return kept, held, cutoffs


def _row_to_record(row: AuditEvent) -> dict:
    return {
        "id": str(row.id),
        "actor_user_id": str(row.actor_user_id),
        "action": row.action,
        "correlation_id": row.correlation_id,
        "target_type": row.target_type,
        "target_id": row.target_id,
        "details": row.details,
        "app_session_id": getattr(row, "app_session_id", "") or "",
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def resolve_job_actor_id(db: Session) -> uuid.UUID | None:
    """A user id to attribute a scheduled (no-operator) run to: the protected owner, else any active admin."""
    from sqlalchemy import true

    from app.core.protected_admin import PROTECTED_OWNER_EMAIL_NORMALIZED
    from app.models.user import User

    owner = (
        db.query(User.id)
        .filter(func.lower(User.email_normalized) == PROTECTED_OWNER_EMAIL_NORMALIZED)
        .scalar()
    )
    if owner is not None:
        return owner
    return (
        db.query(User.id)
        .filter(User.is_portal_admin == true(), User.is_active == true())
        .order_by(User.email)
        .limit(1)
        .scalar()
    )


def run_retention_job(
    db: Session,
    *,
    settings,
    actor_user_id: uuid.UUID,
    dry_run: bool,
    batch_limit: int = 500,
) -> RetentionJobResult:
    """
    Archive-then-verify-then-purge one bounded batch. NEVER deletes a row that
    is not (a) past hot+cold for its class, (b) present + checksum-verified in
    this run's archive, and (c) free of any active hold.
    """
    config = get_or_create_retention_config(db)
    now = datetime.now(UTC)
    enabled = bool(getattr(settings, "audit_retention_job_enabled", False))
    batch_limit = max(1, min(int(batch_limit), 5000))

    rows, held_excluded, cutoffs = _eligible_rows(db, config, now, limit=batch_limit)
    result = RetentionJobResult(
        dry_run=dry_run,
        enabled=enabled,
        now=now,
        adapter="null" if dry_run else "",
        candidates_considered=len(rows),
        held_excluded=held_excluded,
        archived_count=0,
        archive_location="",
        archive_verified=False,
        purged_count=0,
        class_cutoffs={c: cutoffs[c].isoformat() for c in RETENTION_CLASSES},
    )

    if dry_run:
        adapter = NullArchiveAdapter()
        records = [_row_to_record(r) for r in rows]
        ar = adapter.write_batch(records)
        result.adapter = adapter.name
        result.archived_count = ar.count
        result.archive_verified = adapter.verify(ar, records)
        _audit_job(db, actor_user_id, "audit_retention.dry_run", result)
        return result

    if not enabled:
        result.refused_reason = "AUDIT_RETENTION_JOB_ENABLED is false"
        _audit_job(db, actor_user_id, "audit_retention.refused", result)
        return result
    if not config.cold_enabled:
        result.refused_reason = "cold_enabled is false on the retention config"
        _audit_job(db, actor_user_id, "audit_retention.refused", result)
        return result

    try:
        adapter = get_archive_adapter(getattr(settings, "audit_archive_local_dir", "") or "")
    except RuntimeError as exc:
        result.refused_reason = str(exc)
        _audit_job(db, actor_user_id, "audit_retention.refused", result)
        return result
    result.adapter = adapter.name

    if not rows:
        # Idempotent no-op.
        config.last_archived_at = now
        _audit_job(db, actor_user_id, "audit_retention.archived", result, commit=False)
        db.commit()
        return result

    records = [_row_to_record(r) for r in rows]
    ar = adapter.write_batch(records)
    result.archived_count = ar.count
    result.archive_location = ar.location
    result.archive_verified = adapter.verify(ar, records)

    if not result.archive_verified:
        result.refused_reason = "archive verification failed - nothing purged"
        _audit_job(db, actor_user_id, "audit_retention.archive_verify_failed", result)
        return result

    ids = [r.id for r in rows]
    deleted = (
        db.query(AuditEvent)
        .filter(AuditEvent.id.in_(ids))
        .delete(synchronize_session=False)
    )
    result.purged_count = deleted
    config.last_archived_at = now
    config.last_purged_at = now
    _audit_job(db, actor_user_id, "audit_retention.archived", result, commit=False)
    _audit_job(db, actor_user_id, "audit_retention.purged", result, commit=False)
    db.commit()
    logger.info(
        "retention job: archived %d + purged %d rows to %s (verified)",
        result.archived_count, result.purged_count, result.archive_location,
    )
    return result


def _audit_job(
    db: Session, actor_user_id: uuid.UUID, action: str, result: RetentionJobResult, *, commit: bool = True
) -> None:
    record_audit_event(
        db,
        actor_user_id=actor_user_id,
        action=action,
        correlation_id="audit_retention_job",
        target_type="audit_retention_config",
        target_id="singleton",
        details={
            k: v
            for k, v in result.as_dict().items()
            if k in ("dry_run", "adapter", "candidates_considered", "held_excluded",
                     "archived_count", "archive_location", "archive_verified",
                     "purged_count", "refused_reason")
        },
        commit=commit,
    )
