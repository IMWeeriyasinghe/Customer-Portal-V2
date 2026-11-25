"""
Portal runtime configuration service (v2.25.0).

DB-backed settings that may change without an app restart.
Pydantic BaseSettings + @lru_cache cannot support this — changes to
HUBSPOT_TICKET_OWNER_ID or notification recipients require the app to restart
to take effect. This module provides get/set that bypass the cached Settings.

Well-known key constants (always access via these, never raw strings):
  CONFIG_HUBSPOT_OWNER                  → {"owner_id": str, "owner_name": str} | null
  CONFIG_NOTIFICATION_RECIPIENTS        → {"to": [...], "cc": [...], "initialized": bool}
"""
from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.runtime_config import PortalRuntimeConfig

logger = logging.getLogger(__name__)

CONFIG_HUBSPOT_OWNER = "hubspot_default_owner"
CONFIG_NOTIFICATION_RECIPIENTS = "merchandise_notification_recipients"

DEFAULT_NOTIFICATION_TO: list[str] = []
DEFAULT_NOTIFICATION_CC: list[str] = []


def get_runtime_config(db: Session, key: str, env: str) -> dict | None:
    """Return parsed JSON value for (key, env) or None if not set."""
    row = db.get(PortalRuntimeConfig, (key, env))
    if row is None:
        return None
    try:
        return json.loads(row.value)
    except (json.JSONDecodeError, TypeError):
        logger.warning("runtime_config: corrupt value for key=%s env=%s", key, env)
        return None


def set_runtime_config(
    db: Session,
    key: str,
    env: str,
    value: dict | list | str | int | bool | None,
    *,
    updated_by: uuid.UUID | None = None,
) -> None:
    """Upsert a runtime config row. value=None stores JSON null."""
    serialized = json.dumps(value)
    now = datetime.now(UTC)
    existing = db.get(PortalRuntimeConfig, (key, env))
    if existing is not None:
        existing.value = serialized
        existing.updated_at = now
        existing.updated_by_user_id = updated_by
    else:
        db.add(PortalRuntimeConfig(
            config_key=key,
            environment=env,
            value=serialized,
            updated_at=now,
            updated_by_user_id=updated_by,
        ))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        # Race - another process inserted first; update instead.
        existing = db.get(PortalRuntimeConfig, (key, env))
        if existing:
            existing.value = serialized
            existing.updated_at = now
            existing.updated_by_user_id = updated_by
            db.flush()


def get_hubspot_owner_id(db: Session, settings: Settings) -> str | None:
    """
    Priority:
    1. DB row exists AND value is not null: use DB owner_id.
    2. DB row exists AND value IS null (explicitly cleared): return None.
       The env-var fallback is NOT restored - null means "no owner".
    3. DB row does not exist (never configured): fall back to
       settings.hubspot_ticket_owner_id (empty string -> None).
    """
    cfg = get_runtime_config(db, CONFIG_HUBSPOT_OWNER, settings.environment)
    if cfg is None:
        # Never configured: fall back to env var.
        v = settings.hubspot_ticket_owner_id
        return v if v else None
    # Explicitly stored (possibly null to clear).
    return cfg.get("owner_id") if cfg else None


def get_notification_recipients(db: Session, settings: Settings) -> dict[str, list[str]]:
    """
    Returns {"to": [...], "cc": [...]} for internal notifications.

    Supports CC recipients (e.g. a Business Partner added to CC) in addition
    to the primary TO list. Configure via the Management Settings tab.

    If config row is missing: return defaults (empty lists).
    If initialized=True: use configured lists (may be empty by design).
    If initialized=False or missing: return defaults.
    """
    cfg = get_runtime_config(db, CONFIG_NOTIFICATION_RECIPIENTS, settings.environment)
    if cfg is None or not cfg.get("initialized"):
        return {"to": list(DEFAULT_NOTIFICATION_TO), "cc": list(DEFAULT_NOTIFICATION_CC)}
    return {
        "to": list(cfg.get("to") or []),
        "cc": list(cfg.get("cc") or []),
    }
