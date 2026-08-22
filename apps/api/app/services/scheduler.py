"""
In-process 6-hourly BambooHR sync (app/core/config.py's
bamboo_sync_scheduler_enabled/bamboo_sync_interval_hours). Runs inside the
same gunicorn worker process as the API itself - no separate deployment
artifact, no Azure resource of its own (see the WebJob investigation this
replaced: this app's Python/Oryx build extracts code+venv to an ephemeral
/tmp path fresh on every container start, which a traditional WebJob has
no way to find or share).

Started once per worker process (main.py's lifespan), so with gunicorn's
--workers 2 there are two independent APScheduler instances, both waking
up on the same interval. app/services/sync/lock.py's SyncLock is what
makes that safe: only whichever worker's tick wins the atomic
compare-and-set actually runs the sync; the other's tick is a no-op. The
same lock is what keeps a scheduled run and a manual "Run sync now" from
ever overlapping.
"""
import logging
import uuid
from datetime import UTC, datetime

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.integrations.bamboo.client import BambooHRClient, BambooHRError, sanitize_bamboo_error
from app.integrations.bamboo.source import build_sync_input
from app.models.sync import SOURCE_SCHEDULED
from app.models.user import User
from app.services.sync.lock import release_sync_lock, try_acquire_sync_lock
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, run_full_sync

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _resolve_scheduled_actor(db) -> uuid.UUID | None:
    """
    Same rule as scripts/live_bamboo_sync.py's --live (there's no human to
    ask which admin to attribute an unattended run's purge to): resolvable
    only when exactly one Portal Admin exists. Anything else means the
    physical-purge stage is skipped for this run rather than guessing -
    never a hard failure of the whole sync.
    """
    admins = db.query(User).filter(User.is_portal_admin == True).all()  # noqa: E712
    return admins[0].id if len(admins) == 1 else None


def run_scheduled_sync() -> None:
    """The APScheduler job function - every call is a complete, self-contained sync attempt."""
    settings = get_settings()

    if not settings.bamboo_company_domain or not settings.bamboo_api_key:
        logger.warning("Scheduled BambooHR sync skipped: BAMBOO_COMPANY_DOMAIN/BAMBOO_API_KEY not configured.")
        return

    db = SessionLocal()
    try:
        if not try_acquire_sync_lock(db, holder="scheduled"):
            logger.info("Scheduled BambooHR sync skipped: a sync is already running (manual or another worker).")
            return

        client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
        try:
            try:
                sync_input, _report = build_sync_input(client, db)
            except BambooHRError as exc:
                logger.error(
                    "Scheduled BambooHR sync: connectivity/fetch failed: %s",
                    sanitize_bamboo_error(str(exc), api_key=settings.bamboo_api_key),
                )
                return

            mode = MODE_LIVE if settings.enable_bamboo_sync_writes else MODE_DRY_RUN
            if mode == MODE_LIVE:
                sync_input.actor_user_id = _resolve_scheduled_actor(db)
            sync_input.physical_purge_enabled = settings.sync_physical_purge_enabled

            result = run_full_sync(db, sync_input, mode=mode, source=SOURCE_SCHEDULED)
            logger.info(
                "Scheduled BambooHR sync finished: status=%s mode=%s correlation_id=%s",
                result.status, result.mode, result.correlation_id,
            )
        finally:
            client.close()
            release_sync_lock(db)
    finally:
        db.close()


def start_scheduler(settings: Settings) -> None:
    global _scheduler
    if not settings.bamboo_sync_scheduler_enabled:
        return
    if _scheduler is not None:
        return

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(
        run_scheduled_sync,
        trigger=IntervalTrigger(hours=settings.bamboo_sync_interval_hours),
        id="bamboo_sync",
        # A tick that fires while the previous one is still the running
        # instance (a sync running long past the interval) is coalesced
        # into a no-op rather than piling up queued runs - the SyncLock
        # already prevents overlap at the data level, this just keeps
        # APScheduler's own job queue from growing unbounded on top of
        # that.
        max_instances=1,
        coalesce=True,
        # Fires once immediately on startup, then every interval after -
        # "turn it on and it starts working" rather than a silent 6-hour
        # wait for the first run. Both gunicorn workers hit this at
        # startup; the SyncLock ensures only one actually runs.
        next_run_time=datetime.now(UTC),
    )
    _scheduler.start()
    logger.info(
        "BambooHR sync scheduler started: every %s hour(s).", settings.bamboo_sync_interval_hours
    )


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
