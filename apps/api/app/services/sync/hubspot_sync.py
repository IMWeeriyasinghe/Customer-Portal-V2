"""
HubSpot fulfilment sync service (v2.25.0).

Read-only poll: reads ticket stages from HubSpot and records fulfilment
stage transitions in the database. Never creates, modifies, or deletes
HubSpot tickets. Controlled by HUBSPOT_SYNC_ENABLED (default False).

Multi-instance concurrency: uses try_acquire_sync_lock with a 15-minute
stale threshold. Additional row-level locking in _process_ticket() ensures
concurrent sync workers cannot create duplicate stage transitions for the
same request.

Polling fairness: primary batch orders by COALESCE(fulfilment_last_sync_at,
'1900-01-01') ASC so the least-recently-synced tickets are always processed
first (prevents starvation of old tickets when the batch limit is hit).

fulfilment_last_sync_at is ONLY updated on a successful read; 404 / errors
/ pipeline mismatch do NOT update it, so such requests will be re-tried on
the next sync run.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import func, or_, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.db import SessionLocal
from app.models.merchandise_request import (
    STATUS_SUBMITTED,
    STATUS_UNCERTAIN,
    MerchandiseRequest,
)
from app.models.notification_event import MerchandiseNotificationEvent
from app.models.stage_transition import MerchandiseStageTransition
from app.services.sync.lock import LOCK_ID_MERCH_HUBSPOT, release_sync_lock, try_acquire_sync_lock

logger = logging.getLogger(__name__)

KNOWN_STAGES: dict[str, str] = {
    "1496796294": "New",
    "1499071515": "In Progress",
    "1496796295": "Waiting on Client",
    "1496796296": "Ordered",
    "1496796297": "Completed",
}
CLOSED_STAGES: frozenset[str] = frozenset({"1496796297"})

PRIMARY_BATCH_LIMIT = 500
MAINTENANCE_BATCH_LIMIT = 100
MAINTENANCE_INTERVAL_HOURS = 24
HUBSPOT_BATCH_SIZE = 100  # HubSpot batch read limit


@dataclass
class SyncResult:
    skipped: bool = False
    lock_failed: bool = False
    synced: int = 0
    transitions: int = 0
    notifications_queued: int = 0
    errors: int = 0
    errors_detail: list[str] = field(default_factory=list)


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _batch_read_tickets(
    ticket_ids: list[str],
    settings: Settings,
    http_client: httpx.Client,
) -> dict[str, dict]:
    """
    POST /crm/v3/objects/tickets/batch/read.
    Returns {ticket_id: properties_dict} for found tickets.
    Missing tickets are absent from the result.
    Returns empty dict on auth failure (caller should abort run).
    """
    if not ticket_ids:
        return {}

    token = settings.hubspot_access_token.get_secret_value() if settings.hubspot_access_token else ""
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    properties = [
        "hs_pipeline",
        "hs_pipeline_stage",
        "hs_ticket_name",
        "hs_lastmodifieddate",
    ]
    if settings.hubspot_request_reference_property:
        properties.append(settings.hubspot_request_reference_property)

    body = {
        "inputs": [{"id": tid} for tid in ticket_ids],
        "properties": properties,
    }

    url = f"{settings.hubspot_api_base_url}/crm/v3/objects/tickets/batch/read"
    for attempt in range(2):
        try:
            resp = http_client.post(url, headers=headers, json=body, timeout=20.0)
        except httpx.TimeoutException:
            logger.warning("hubspot_sync: batch read timed out (attempt %d)", attempt + 1)
            if attempt == 0:
                time.sleep(2)
                continue
            return {}
        except httpx.RequestError as exc:
            logger.warning("hubspot_sync: batch read request error: %s", exc)
            return {}

        if resp.status_code == 401 or resp.status_code == 403:
            logger.error("hubspot_sync: auth failure (%d) - aborting sync run", resp.status_code)
            raise _SyncAuthFailure()

        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "10"))
            if attempt == 0:
                logger.warning("hubspot_sync: rate limited, waiting %ds", retry_after)
                time.sleep(min(retry_after, 60))
                continue
            logger.error("hubspot_sync: rate limited on retry, skipping batch")
            return {}

        if resp.status_code >= 500:
            if attempt == 0:
                time.sleep(2)
                continue
            logger.warning("hubspot_sync: server error %d", resp.status_code)
            return {}

        if resp.status_code not in (200, 207):
            logger.warning("hubspot_sync: unexpected status %d", resp.status_code)
            return {}

        try:
            data = resp.json()
        except Exception:  # noqa: BLE001
            logger.warning("hubspot_sync: could not parse batch response")
            return {}

        result: dict[str, dict] = {}
        for item in data.get("results", []):
            tid = str(item.get("id", ""))
            if tid:
                result[tid] = item.get("properties", {})
        return result

    return {}


class _SyncAuthFailure(Exception):
    pass


def _acquire_row_lock(db: Session, request_id: uuid.UUID) -> None:
    """
    Row-level lock on the merchandise_requests row before reading+inserting
    stage transitions. Serializes concurrent sync workers on the same request.

    SQLite (dev/CI): plain SELECT (SQLite WAL journal provides implicit
    row-level concurrency; FOR UPDATE is not supported).
    Azure SQL: SELECT ... WITH (UPDLOCK, ROWLOCK) for advisory row lock.
    """
    dialect = db.bind.dialect.name  # type: ignore[union-attr]
    if dialect == "sqlite":
        db.execute(
            text("SELECT id FROM merchandise_requests WHERE id = :id"),
            {"id": str(request_id)},
        )
    else:
        db.execute(
            text("SELECT id FROM merchandise_requests WITH (UPDLOCK, ROWLOCK) WHERE id = :id"),
            {"id": str(request_id)},
        )


def _process_ticket(
    db: Session,
    req: MerchandiseRequest,
    props: dict[str, Any],
    settings: Settings,
    result: SyncResult,
) -> None:
    """Process one verified HubSpot ticket response for a request."""
    stage_id = props.get("hs_pipeline_stage") or ""
    if not stage_id:
        logger.warning("hubspot_sync: no stage on ticket %s", req.hubspot_ticket_id)
        return

    stage_name = KNOWN_STAGES.get(stage_id) or f"Stage {stage_id}"
    if stage_id not in KNOWN_STAGES:
        logger.warning("hubspot_sync: unknown stage %s for request %s", stage_id, req.reference)

    hub_modified_raw = props.get("hs_lastmodifieddate")
    hub_modified: datetime | None = None
    if hub_modified_raw:
        try:
            hub_modified = datetime.fromisoformat(hub_modified_raw.replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            pass

    _acquire_row_lock(db, req.id)
    # Reload after locking to get the latest stage.
    db.refresh(req)

    now = _now()
    stage_changed = stage_id != req.fulfilment_stage
    is_first_observation = req.fulfilment_stage is None

    if stage_changed or is_first_observation:
        # Insert stage transition row.
        transition = MerchandiseStageTransition(
            id=uuid.uuid4(),
            request_id=req.id,
            from_stage=req.fulfilment_stage,
            to_stage=stage_id,
            to_stage_name=stage_name,
            observed_at=now,
            hubspot_updated_at=_aware(hub_modified),
        )
        db.add(transition)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            logger.debug("hubspot_sync: duplicate transition skipped for %s", req.reference)
            # Update sync timestamp even on duplicate
            db.execute(
                update(MerchandiseRequest)
                .where(MerchandiseRequest.id == req.id)
                .values(fulfilment_last_sync_at=now)
                .execution_options(synchronize_session=False),
            )
            db.commit()
            return

        # Update request stage fields.
        req.fulfilment_stage = stage_id
        req.fulfilment_stage_name = stage_name
        req.fulfilment_last_stage_changed_at = now
        req.fulfilment_last_sync_at = now
        db.flush()
        result.transitions += 1

        # Queue customer notification for genuine transitions (not baseline).
        if not is_first_observation:
            # Capture recipient (requester email) at event creation time.
            recipient_snapshot = json.dumps({"emails": [req.requester_email]}) if req.requester_email else json.dumps({"emails": []})
            idempotency_key = f"customer_stage_transition:{transition.id}"
            existing_notif = (
                db.query(MerchandiseNotificationEvent)
                .filter(MerchandiseNotificationEvent.idempotency_key == idempotency_key)
                .first()
            )
            if existing_notif is None:
                db.add(MerchandiseNotificationEvent(
                    id=uuid.uuid4(),
                    event_type="customer_stage_transition",
                    source_id=req.id,
                    transition_id=transition.id,
                    idempotency_key=idempotency_key,
                    status="pending",
                    recipient_snapshot=recipient_snapshot,
                    created_at=now,
                    updated_at=now,
                ))
                result.notifications_queued += 1
    else:
        # Stage unchanged: only update sync timestamp.
        req.fulfilment_last_sync_at = now
        db.flush()

    # Reconcile UNCERTAIN requests: if ticket is confirmed in known pipeline.
    if req.status == STATUS_UNCERTAIN and stage_id in KNOWN_STAGES:
        req.status = STATUS_SUBMITTED
        req.submitted_at = req.submitted_at or now
        req.last_error_code = None
        req.last_error = None
        # Queue internal notification only if notification_eligible_since is set
        # (prevents retrospective notifications for historical requests).
        if req.notification_eligible_since is not None:
            internal_key = f"internal_new_request:{req.id}"
            existing_internal = (
                db.query(MerchandiseNotificationEvent)
                .filter(MerchandiseNotificationEvent.idempotency_key == internal_key)
                .first()
            )
            if existing_internal is None:
                # Resolve recipients at event creation time.
                from app.services.runtime_config import get_notification_recipients
                emails = get_notification_recipients(db, settings)
                db.add(MerchandiseNotificationEvent(
                    id=uuid.uuid4(),
                    event_type="internal_new_request",
                    source_id=req.id,
                    idempotency_key=internal_key,
                    status="pending",
                    recipient_snapshot=json.dumps({"emails": emails}),
                    created_at=now,
                    updated_at=now,
                ))
                result.notifications_queued += 1
        db.flush()

    db.commit()
    result.synced += 1


def _search_ticket_by_reference(
    reference: str, settings: Settings, http_client: httpx.Client
) -> str | None:
    """Search for a ticket by portal_request_reference property (UNCERTAIN reconciliation)."""
    prop = settings.hubspot_request_reference_property
    if not prop:
        return None
    token = settings.hubspot_access_token.get_secret_value() if settings.hubspot_access_token else ""
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    body = {
        "filterGroups": [{"filters": [{"propertyName": prop, "operator": "EQ", "value": reference}]}],
        "properties": ["subject", "hs_pipeline"],
        "limit": 1,
    }
    url = f"{settings.hubspot_api_base_url}/crm/v3/objects/tickets/search"
    try:
        resp = http_client.post(url, headers=headers, json=body, timeout=10.0)
        if resp.status_code != 200:
            return None
        data = resp.json()
        results = data.get("results", [])
        if not results:
            return None
        ticket = results[0]
        pipeline = ticket.get("properties", {}).get("hs_pipeline", "")
        if pipeline != settings.hubspot_ticket_pipeline_id:
            return None
        return str(ticket["id"])
    except Exception:  # noqa: BLE001
        return None


def run_merchandise_hubspot_sync(settings: Settings) -> SyncResult:
    """
    Entry point for the scheduler. Opens its own DB session.
    Returns immediately if HUBSPOT_SYNC_ENABLED=False.
    """
    result = SyncResult()
    if not settings.hubspot_sync_enabled:
        result.skipped = True
        return result

    lock_db = SessionLocal()
    try:
        hubspot_token = try_acquire_sync_lock(
            lock_db, holder="merchandise_hubspot_sync", lock_id=LOCK_ID_MERCH_HUBSPOT
        )
        if not hubspot_token:
            logger.info("hubspot_sync: lock held by another instance, skipping tick")
            result.lock_failed = True
            return result
        try:
            with httpx.Client() as http_client:
                _run_sync_body(settings, http_client, result)
        finally:
            release_sync_lock(lock_db, lock_id=LOCK_ID_MERCH_HUBSPOT, token=hubspot_token)
    except _SyncAuthFailure:
        logger.error("hubspot_sync: auth failure — aborting sync run")
        result.errors += 1
    except Exception:
        logger.exception("hubspot_sync: unexpected error in sync run")
        result.errors += 1
    finally:
        lock_db.close()

    logger.info(
        "hubspot_sync: synced=%d transitions=%d notifications=%d errors=%d",
        result.synced, result.transitions, result.notifications_queued, result.errors,
    )
    return result


def _run_sync_body(settings: Settings, http_client: httpx.Client, result: SyncResult) -> None:
    db = SessionLocal()
    try:
        now = _now()
        pipeline_id = settings.hubspot_ticket_pipeline_id

        # --- Primary batch: active/uncertain tickets, least-recently-synced first ---
        stale_1900 = "1900-01-01 00:00:00"
        primary_q = (
            db.query(MerchandiseRequest)
            .filter(
                MerchandiseRequest.hubspot_ticket_id.isnot(None),
                MerchandiseRequest.status.in_([STATUS_SUBMITTED, STATUS_UNCERTAIN]),
                or_(
                    MerchandiseRequest.fulfilment_stage.is_(None),
                    ~MerchandiseRequest.fulfilment_stage.in_(list(CLOSED_STAGES)),
                ),
            )
            .order_by(func.coalesce(MerchandiseRequest.fulfilment_last_sync_at, stale_1900))
            .limit(PRIMARY_BATCH_LIMIT)
            .all()
        )

        # --- Maintenance batch: completed tickets (lower frequency) ---
        cutoff = now - timedelta(hours=MAINTENANCE_INTERVAL_HOURS)
        maintenance_q = (
            db.query(MerchandiseRequest)
            .filter(
                MerchandiseRequest.hubspot_ticket_id.isnot(None),
                MerchandiseRequest.fulfilment_stage.in_(list(CLOSED_STAGES)),
                or_(
                    MerchandiseRequest.fulfilment_last_sync_at.is_(None),
                    MerchandiseRequest.fulfilment_last_sync_at < cutoff,
                ),
            )
            .order_by(func.coalesce(MerchandiseRequest.fulfilment_last_sync_at, stale_1900))
            .limit(MAINTENANCE_BATCH_LIMIT)
            .all()
        )

        all_requests = {r.hubspot_ticket_id: r for r in primary_q + maintenance_q if r.hubspot_ticket_id}

        # --- UNCERTAIN reconciliation (no hubspot_ticket_id yet) ---
        uncertain_no_ticket = (
            db.query(MerchandiseRequest)
            .filter(
                MerchandiseRequest.hubspot_ticket_id.is_(None),
                MerchandiseRequest.status == STATUS_UNCERTAIN,
                MerchandiseRequest.idempotency_key.isnot(None),
            )
            .limit(50)
            .all()
        )

        # Fetch known tickets in batches of 100
        ticket_ids = list(all_requests.keys())
        all_props: dict[str, dict] = {}
        for i in range(0, len(ticket_ids), HUBSPOT_BATCH_SIZE):
            batch = ticket_ids[i:i + HUBSPOT_BATCH_SIZE]
            props = _batch_read_tickets(batch, settings, http_client)
            all_props.update(props)

        # Process each ticket
        for ticket_id, req in all_requests.items():
            if ticket_id not in all_props:
                # 404 / not returned - do NOT update fulfilment_last_sync_at
                logger.warning("hubspot_sync: ticket %s not found for request %s", ticket_id, req.reference)
                result.errors += 1
                continue
            props = all_props[ticket_id]

            # Validate pipeline
            ticket_pipeline = props.get("hs_pipeline", "")
            if pipeline_id and ticket_pipeline != pipeline_id:
                logger.warning(
                    "hubspot_sync: pipeline mismatch for ticket %s (expected=%s actual=%s), skipping",
                    ticket_id, pipeline_id, ticket_pipeline,
                )
                result.errors += 1
                continue

            # Validate reference property if configured
            ref_prop = settings.hubspot_request_reference_property
            if ref_prop and props.get(ref_prop) and props[ref_prop] != req.reference:
                logger.warning(
                    "hubspot_sync: reference mismatch for ticket %s (expected=%s actual=%s), skipping",
                    ticket_id, req.reference, props[ref_prop],
                )
                result.errors += 1
                continue

            try:
                _process_ticket(db, req, props, settings, result)
            except Exception:
                db.rollback()
                logger.exception("hubspot_sync: error processing request %s", req.reference)
                result.errors += 1

        # --- Reconcile UNCERTAIN requests without a ticket_id ---
        for req in uncertain_no_ticket:
            try:
                ticket_id = _search_ticket_by_reference(req.reference, settings, http_client)
                if ticket_id:
                    req.hubspot_ticket_id = ticket_id
                    db.flush()
                    # Fetch stage via batch read of one
                    single_props = _batch_read_tickets([ticket_id], settings, http_client)
                    if single_props.get(ticket_id):
                        _process_ticket(db, req, single_props[ticket_id], settings, result)
            except Exception:
                db.rollback()
                logger.exception("hubspot_sync: error reconciling uncertain request %s", req.reference)
                result.errors += 1

    finally:
        db.close()
