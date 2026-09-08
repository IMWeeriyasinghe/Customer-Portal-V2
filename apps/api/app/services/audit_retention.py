"""
Audit retention - Phase 7 scope: the written policy's machine-readable half.

Delivered now:
  * the singleton config row (hot windows per class + archive toggle),
  * a read-only ``plan_retention_sweep`` that reports how many rows are past
    their hot window per class - so the growth model in
    docs/AUDIT_RETENTION.md can be verified against real data WITHOUT
    deleting or moving anything.

NOT delivered now (design only - docs/AUDIT_RETENTION.md):
  * the archive-to-Blob job, the verified-purge job, the audit_hold table.
A physical audit-row delete is never performed by this system in this phase.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.audit import AuditEvent
from app.models.audit_retention_config import SINGLETON_ID, AuditRetentionConfig
from app.services.audit_classification import audit_action_class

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
                "(docs/AUDIT_RETENTION.md)."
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
