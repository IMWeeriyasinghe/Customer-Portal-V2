"""
In-process BambooHR sync on a fixed UTC wall-clock schedule (v2.28.0:
configured per environment by BAMBOO_SYNC_CRON_HOUR / BAMBOO_SYNC_CRON_MINUTE,
default 00:00/06:00/12:00/18:00, Production "*"/"0,30" = every 30 min; see
start_scheduler's CronTrigger below; enabled via app/core/config.py's
bamboo_sync_scheduler_enabled). Runs inside the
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

app/services/sync/db_retry.py wraps the very first DB touch each tick
(opening a session and attempting to acquire the lock) with bounded
retry+backoff against a confirmed-transient Azure SQL serverless
auto-pause/resume error (40613) - live evidence showed exactly this error,
uncaught, at this point in the code, which is the leading suspect for why
scheduled ticks were producing far fewer sync_runs rows than the 6-hourly
schedule implies (an uncaught DBAPIError here previously meant the tick
died silently, with nothing recorded anywhere and no SyncRun row, since
the very connection needed to write one had failed).
"""
import logging
import os
import uuid
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.db import SessionLocal
from app.integrations.bamboo.client import BambooHRClient, BambooHRError, sanitize_bamboo_error
from app.integrations.bamboo.source import build_sync_input
from app.models.sync import SOURCE_SCHEDULED
from app.models.user import User
from app.services.derived_access_config import resolve_effective_config
from app.services.sync.db_retry import call_with_db_resume_retry, is_transient_azure_sql_error
from app.services.sync.lock import (
    ENTRA_DIRECTORY_LOCK_ID,
    release_sync_lock,
    try_acquire_sync_lock,
)
from app.services.sync.orchestrator import MODE_DRY_RUN, MODE_LIVE, run_full_sync

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None

JOB_ID = "bamboo_sync"
RETENTION_JOB_ID = "audit_retention"
IDLE_SESSION_JOB_ID = "idle_session_sweep"
VIEW_AS_SWEEP_JOB_ID = "view_as_sweep"
ENTRA_DIRECTORY_JOB_ID = "entra_directory_sync"
MERCH_HUBSPOT_SYNC_JOB_ID = "merchandise_hubspot_sync"
MERCH_NOTIFICATION_JOB_ID = "merchandise_notification_processor"
LEAVE_APPROVAL_NOTIFICATION_JOB_ID = "leave_approval_notification_processor"


def run_view_as_sweep() -> None:
    """
    Close view_as_sessions rows whose expires_at has passed but were never
    explicitly exited, globally, every 30 minutes (2.3.2). Complements
    (does not replace) start_view_as's own inline close-before-block check
    - this proactively clears stale rows even for an admin who never
    attempts another "Start view-as". Idempotent (a row is only matched
    while ended_at IS NULL); best-effort - a failure is logged and
    swallowed, same convention as the idle session sweep.
    """
    from app.services.view_as_lifecycle import close_expired_view_as_sessions

    db = SessionLocal()
    try:
        closed = close_expired_view_as_sessions(db)
        if closed:
            logger.info("View-As sweep closed %d stale session(s).", len(closed))
    except Exception as exc:  # noqa: BLE001 - a bad tick must never kill the job
        db.rollback()
        logger.warning("View-As sweep tick failed: %s", exc)
    finally:
        db.close()


def run_idle_session_sweep() -> None:
    """
    Close application sessions idle past ``SESSION_MAX_IDLE``, globally, every
    30 minutes. Replaces the per-user lazy sweep ``get_current_user`` used to
    run on every authenticated request. Gated by SESSION_AUDIT_ENABLED;
    best-effort - a failure is logged and swallowed.
    """
    from app.services.user_sessions import close_all_idle_sessions

    if not getattr(get_settings(), "session_audit_enabled", True):
        return
    db = SessionLocal()
    try:
        closed = close_all_idle_sessions(db)
        if closed:
            logger.info("Idle session sweep closed %d stale application session(s).", closed)
    except Exception as exc:  # noqa: BLE001 - a bad tick must never kill the job
        db.rollback()
        logger.warning("Idle session sweep tick failed: %s", exc)
    finally:
        db.close()


def run_entra_directory_sync() -> None:
    """
    Daily safety-net Graph directory sync (2.13.0) - the manual "Refresh
    directory" admin action is the primary mechanism; this just means the
    cache (and therefore the "Entra match" column) doesn't go stale for
    weeks if nobody clicks it. Gated by ENTRA_DIRECTORY_SYNC_ENABLED.
    Shares the sync_locks table's second named row
    (ENTRA_DIRECTORY_LOCK_ID) with the manual refresh endpoint so the two
    can never run concurrently - same mechanism as the BambooHR sync's own
    scheduled-tick-vs-manual-trigger guard.
    """
    from app.services.entra_directory import sync_entra_directory

    settings = get_settings()
    if not getattr(settings, "entra_directory_sync_enabled", False):
        return
    db = SessionLocal()
    try:
        entra_token = try_acquire_sync_lock(db, holder="scheduled", lock_id=ENTRA_DIRECTORY_LOCK_ID)
        if not entra_token:
            logger.info("Entra directory sync skipped: lock unavailable (already running).")
            return
        try:
            result = sync_entra_directory(db)
            if result.synced:
                logger.info(
                    "Entra directory sync succeeded: retrieved=%d created=%d updated=%d removed=%d unchanged=%d",
                    result.users_retrieved, result.created, result.updated, result.removed, result.unchanged,
                )
            else:
                logger.error("Entra directory sync failed: %s", result.error)
        finally:
            release_sync_lock(db, lock_id=ENTRA_DIRECTORY_LOCK_ID, token=entra_token)
    except Exception as exc:  # noqa: BLE001 - a bad tick must never kill the job
        db.rollback()
        logger.warning("Entra directory sync tick failed: %s", exc)
    finally:
        db.close()


def run_scheduled_retention() -> None:
    """
    Unattended archive+verify+purge tick. Gated by AUDIT_RETENTION_JOB_ENABLED
    (checked again inside run_retention_job) AND the config's cold_enabled flag
    AND a configured archive adapter - inert otherwise. Best-effort: a failure
    is logged and swallowed so it never deregisters the job.
    """
    from app.services.audit_retention import resolve_job_actor_id, run_retention_job

    settings = get_settings()
    if not settings.audit_retention_job_enabled:
        return
    db = SessionLocal()
    try:
        actor = resolve_job_actor_id(db)
        if actor is None:
            logger.warning("Scheduled retention tick skipped: no resolvable actor (owner / active admin).")
            return
        result = run_retention_job(
            db, settings=settings, actor_user_id=actor, dry_run=False, batch_limit=1000
        )
        logger.info(
            "Scheduled retention tick: archived=%d purged=%d refused=%s",
            result.archived_count, result.purged_count, result.refused_reason,
        )
    except Exception as exc:  # noqa: BLE001 - a bad tick must never kill the job
        db.rollback()
        logger.warning("Scheduled retention tick failed: %s", exc)
    finally:
        db.close()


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


def _open_session_and_acquire_lock() -> tuple[Session, str | None]:
    """
    The single retried unit each tick: open a fresh session and attempt
    the lock compare-and-set. Deliberately nothing more than this - a
    retry here can never repeat a BambooHR fetch, an orchestrator run, or
    a lock release, only this one connection+lock-acquisition attempt.

    On a failed attempt (transient or not) the partially-opened session is
    always closed before the exception propagates, so a retry never
    leaks a connection.
    """

    def _attempt() -> tuple[Session, str | None]:
        db = SessionLocal()
        try:
            acquired = try_acquire_sync_lock(db, holder=f"scheduled:{os.getpid()}")
        except Exception:
            db.close()
            raise
        return db, acquired

    return call_with_db_resume_retry(_attempt)


def _next_run_time_str() -> str:
    if _scheduler is None:
        return "unknown (scheduler not running)"
    job = _scheduler.get_job(JOB_ID)
    return str(job.next_run_time) if job is not None else "unknown"


def run_scheduled_sync() -> None:
    """The APScheduler job function - every call is a complete, self-contained sync attempt."""
    settings = get_settings()
    pid = os.getpid()
    tick_started = datetime.now(UTC)

    if not settings.bamboo_company_domain or not settings.bamboo_api_key:
        logger.warning(
            "Scheduled BambooHR sync skipped (pid=%s): BAMBOO_COMPANY_DOMAIN/BAMBOO_API_KEY not configured.",
            pid,
        )
        return

    logger.info("Scheduled BambooHR sync tick started (pid=%s).", pid)

    try:
        db, acquired = _open_session_and_acquire_lock()
    except Exception as exc:
        if is_transient_azure_sql_error(exc):
            # Retries in call_with_db_resume_retry were already exhausted
            # by this point. No DB connection ever succeeded this tick, so
            # there is literally no way to persist a FAILED SyncRun row
            # for it - the platform log is the only record. The next
            # scheduled tick (coalesce=True keeps the job itself alive -
            # see start_scheduler) will retry from scratch.
            logger.error(
                "Scheduled BambooHR sync tick abandoned (pid=%s): DB connection retries exhausted "
                "(error category=transient_db_unavailable). No SyncRun row could be recorded for this "
                "tick since no DB connection ever succeeded. Next scheduled execution: %s.",
                pid, _next_run_time_str(),
            )
            return
        logger.exception("Scheduled BambooHR sync (pid=%s): unexpected error opening DB session/lock.", pid)
        return

    try:
        if not acquired:
            logger.info(
                "Scheduled BambooHR sync skipped (pid=%s): lock unavailable - a sync is already running "
                "(manual trigger or another worker's tick).",
                pid,
            )
            return

        logger.info("Scheduled BambooHR sync: lock acquired (pid=%s).", pid)

        client = BambooHRClient(company_domain=settings.bamboo_company_domain, api_key=settings.bamboo_api_key)
        try:
            if settings.enable_bamboo_sync_writes:
                from app.services.leave_approval_synthetic import synthetic_data_present

                if synthetic_data_present(db):
                    # v2.30.0: never a live sync alongside synthetic test data.
                    logger.warning(
                        "Scheduled BambooHR sync skipped (pid=%s): synthetic leave approval test data exists "
                        "- remove it before live synchronization can run.", pid,
                    )
                    return
            try:
                sync_input, _report = build_sync_input(client, db)
            except BambooHRError as exc:
                logger.error(
                    "Scheduled BambooHR sync (pid=%s): connectivity/fetch failed: %s",
                    pid, sanitize_bamboo_error(str(exc), api_key=settings.bamboo_api_key),
                )
                return

            mode = MODE_LIVE if settings.enable_bamboo_sync_writes else MODE_DRY_RUN
            if mode == MODE_LIVE:
                sync_input.actor_user_id = _resolve_scheduled_actor(db)
            sync_input.physical_purge_enabled = settings.sync_physical_purge_enabled
            sync_input.derived_access_reconcile_enabled = resolve_effective_config(
                db, settings
            ).sync_reconcile_enabled

            logger.info("Scheduled BambooHR sync started (pid=%s): mode=%s.", pid, mode)
            result = run_full_sync(db, sync_input, mode=mode, source=SOURCE_SCHEDULED, lock_token=acquired)
            if result.status == "SUCCESS":
                logger.info(
                    "Scheduled BambooHR sync succeeded (pid=%s): mode=%s correlation_id=%s",
                    pid, result.mode, result.correlation_id,
                )
            else:
                logger.error(
                    "Scheduled BambooHR sync failed (pid=%s): mode=%s correlation_id=%s status=%s",
                    pid, result.mode, result.correlation_id, result.status,
                )
        finally:
            client.close()
            if release_sync_lock(db, token=acquired):
                logger.info("Scheduled BambooHR sync: lock released (pid=%s).", pid)
            else:
                logger.warning(
                    "Scheduled BambooHR sync (pid=%s): lock was no longer held by this run at release "
                    "(reclaimed as stale) - nothing released.", pid,
                )
    finally:
        db.close()
        duration_seconds = (datetime.now(UTC) - tick_started).total_seconds()
        logger.info(
            "Scheduled BambooHR sync tick finished (pid=%s) in %.2fs. Next scheduled execution: %s.",
            pid, duration_seconds, _next_run_time_str(),
        )


def run_merchandise_hubspot_sync_job() -> None:
    """v2.25.0 HubSpot fulfilment sync. No-op when HUBSPOT_SYNC_ENABLED=False."""
    from app.services.sync.hubspot_sync import run_merchandise_hubspot_sync
    settings = get_settings()
    if not settings.hubspot_sync_enabled:
        return
    try:
        result = run_merchandise_hubspot_sync(settings)
        if not result.skipped and not result.lock_failed:
            logger.info(
                "app.services.scheduler merchandise_hubspot_sync: "
                "synced=%d transitions=%d notifications=%d errors=%d",
                result.synced, result.transitions, result.notifications_queued, result.errors,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("merchandise_hubspot_sync tick failed: %s", exc)


def run_merchandise_notification_processor_job() -> None:
    """v2.25.0 notification processor. Always active (no separate flag)."""
    from app.services.notifications.merchandise_notifications import process_pending_notifications
    settings = get_settings()
    db = SessionLocal()
    try:
        result = process_pending_notifications(db, settings)
        if result.processed > 0 or result.errors > 0:
            logger.info(
                "app.services.scheduler merchandise_notification_processor: "
                "processed=%d sent=%d simulated=%d skipped=%d errors=%d",
                result.processed, result.sent, result.simulated, result.skipped, result.errors,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("merchandise_notification_processor tick failed: %s", exc)
    finally:
        db.close()


def run_leave_approval_notification_job() -> None:
    """v2.28.0 Team Member Leave Approval email delivery. A no-op unless
    LEAVE_APPROVAL_NOTIFICATIONS_ENABLED (queued rows are never delivered while off)."""
    from app.services.notifications.leave_approval_notifications import process_leave_approval_notifications
    settings = get_settings()
    if not settings.leave_approval_notifications_enabled:
        return
    db = SessionLocal()
    try:
        result = process_leave_approval_notifications(db, settings)
        if result.processed:
            logger.info(
                "leave_approval_notifications: processed=%d sent=%d skipped=%d failed=%d",
                result.processed, result.sent, result.skipped, result.failed,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("leave_approval_notifications tick failed: %s", exc)
    finally:
        db.close()


def start_scheduler(settings: Settings) -> None:
    global _scheduler
    pid = os.getpid()
    want_sync = settings.bamboo_sync_scheduler_enabled
    want_retention = getattr(settings, "audit_retention_job_enabled", False)
    want_entra_directory_sync = getattr(settings, "entra_directory_sync_enabled", False)
    # v2.25.0: merchandise jobs (HubSpot sync + notification processor) always start.
    # Scheduler now always starts (merchandise jobs v2.25.0 run regardless).
    # Kept as a debug log for visibility.
    if _scheduler is not None:
        logger.info("Scheduler already started (pid=%s) - ignoring duplicate start.", pid)
        return

    # The idle application-session sweep only rides along when the scheduler is
    # already running for another reason (sync or retention) AND is explicitly
    # enabled (SESSION_IDLE_SWEEP_ENABLED). Environments that enable neither
    # keep exactly today's behaviour: no scheduler here, and the per-request
    # lazy sweep is simply gone (sessions still close on the next establishing
    # sign-in and on explicit logout; the deployed environments set the flag).
    want_idle_sweep = (
        getattr(settings, "session_idle_sweep_enabled", False)
        and getattr(settings, "session_audit_enabled", True)
    )
    want_view_as_sweep = getattr(settings, "view_as_sweep_enabled", False)

    _scheduler = BackgroundScheduler(daemon=True)
    if want_idle_sweep:
        _scheduler.add_job(
            run_idle_session_sweep,
            trigger=CronTrigger(minute="*/30", timezone=ZoneInfo("UTC")),
            id=IDLE_SESSION_JOB_ID,
            max_instances=1,
            coalesce=True,
        )
        logger.info("Idle session sweep registered (pid=%s): every 30 minutes.", pid)
    if want_view_as_sweep:
        _scheduler.add_job(
            run_view_as_sweep,
            trigger=CronTrigger(minute="*/30", timezone=ZoneInfo("UTC")),
            id=VIEW_AS_SWEEP_JOB_ID,
            max_instances=1,
            coalesce=True,
        )
        logger.info("View-As sweep registered (pid=%s): every 30 minutes.", pid)
    if want_retention:
        # Daily 02:30 UTC (well clear of the sync slots). run_retention_job
        # re-checks every gate; a tick with nothing eligible is a clean no-op.
        _scheduler.add_job(
            run_scheduled_retention,
            trigger=CronTrigger(hour=2, minute=30, timezone=ZoneInfo("UTC")),
            id=RETENTION_JOB_ID,
            max_instances=1,
            coalesce=True,
        )
        logger.info("Audit retention job registered (pid=%s): daily 02:30 UTC.", pid)
    if want_entra_directory_sync:
        # Daily 03:30 UTC - clear of the 0/6/12/18 Bamboo slots and the
        # 02:30 retention job. A safety net, not the primary mechanism;
        # see run_entra_directory_sync's docstring.
        _scheduler.add_job(
            run_entra_directory_sync,
            trigger=CronTrigger(hour=3, minute=30, timezone=ZoneInfo("UTC")),
            id=ENTRA_DIRECTORY_JOB_ID,
            max_instances=1,
            coalesce=True,
        )
        logger.info("Entra directory sync job registered (pid=%s): daily 03:30 UTC.", pid)
    # v2.25.0: HubSpot fulfilment sync (every 5 min; job is a no-op when
    # HUBSPOT_SYNC_ENABLED=False, so it is always registered).
    from apscheduler.triggers.interval import IntervalTrigger
    _scheduler.add_job(
        run_merchandise_hubspot_sync_job,
        trigger=IntervalTrigger(minutes=5, timezone=ZoneInfo("UTC")),
        id=MERCH_HUBSPOT_SYNC_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    logger.info("Merchandise HubSpot sync job registered (pid=%s): every 5 minutes.", pid)
    # v2.25.0: notification processor (every 2 min).
    _scheduler.add_job(
        run_merchandise_notification_processor_job,
        trigger=IntervalTrigger(minutes=2, timezone=ZoneInfo("UTC")),
        id=MERCH_NOTIFICATION_JOB_ID,
        max_instances=1,
        coalesce=True,
    )
    logger.info("Merchandise notification processor registered (pid=%s): every 2 minutes.", pid)
    # v2.28.0: Team Member Leave Approval email delivery (every 2 min). Always
    # registered; the job itself is a no-op unless the notifications flag is on.
    _scheduler.add_job(
        run_leave_approval_notification_job,
        trigger=IntervalTrigger(minutes=2, timezone=ZoneInfo("UTC")),
        id=LEAVE_APPROVAL_NOTIFICATION_JOB_ID,
        max_instances=1,
        coalesce=True,
    )

    if not want_sync:
        _scheduler.start()
        logger.info(
            "Scheduler started (pid=%s): retention/idle-sweep/merch jobs (no BambooHR sync).", pid
        )
        return
    sync_trigger, sync_hour, sync_minute = build_bamboo_sync_trigger(settings)
    _scheduler.add_job(
        run_scheduled_sync,
        # Fixed wall-clock schedule (BAMBOO_SYNC_CRON_HOUR/_MINUTE, UTC,
        # default 00:00/06:00/12:00/18:00), not an interval measured from
        # process start. A CronTrigger always
        # computes the next matching fixed time from "now" regardless of
        # when the job was added, so an ordinary deploy/restart at, say,
        # 03:20 UTC waits for 06:00 - it never fires immediately and never
        # shifts the cycle's phase to the restart moment the way
        # IntervalTrigger + next_run_time=now() previously did (confirmed
        # via live Azure evidence to cause every restart to trigger an
        # unreviewed live BambooHR write).
        trigger=sync_trigger,
        id=JOB_ID,
        # A tick that fires while the previous one is still the running
        # instance (a sync running long past the interval) is coalesced
        # into a no-op rather than piling up queued runs - the SyncLock
        # already prevents overlap at the data level, this just keeps
        # APScheduler's own job queue from growing unbounded on top of
        # that. Crucially, coalesce=True also means a tick that raised
        # (before this reliability pass: an uncaught DBAPIError) never
        # deregisters the job - APScheduler keeps scheduling the next
        # interval regardless of whether the previous run_scheduled_sync
        # call raised or returned normally.
        max_instances=1,
        coalesce=True,
        # Deliberately no next_run_time override here - CronTrigger's own
        # fixed schedule determines the first fire. Both gunicorn workers
        # hit the same fixed slots; the SyncLock ensures only one actually
        # runs.
    )
    _scheduler.start()
    job = _scheduler.get_job(JOB_ID)
    logger.info(
        "BambooHR sync scheduler started (pid=%s): fixed UTC schedule hour=%r minute=%r, "
        "next execution: %s.",
        pid, sync_hour, sync_minute, job.next_run_time if job else "unknown",
    )


DEFAULT_SYNC_CRON_HOUR = "0,6,12,18"
DEFAULT_SYNC_CRON_MINUTE = "0"


def resolve_bamboo_sync_schedule(settings: Settings) -> tuple[CronTrigger, str, str, bool]:
    """
    The single source of truth for the scheduled BambooHR sync's EFFECTIVE
    schedule, shared by start_scheduler (via build_bamboo_sync_trigger) and the
    read-only Data Synchronisation status endpoint (v2.29.0,
    app/services/sync/schedule_status.py). Silent - never logs, so a status
    poll can call it freely. Returns (trigger, effective_hour,
    effective_minute, fell_back) where fell_back is True when the configured
    BAMBOO_SYNC_CRON_HOUR / BAMBOO_SYNC_CRON_MINUTE were invalid and the safe
    default (00:00/06:00/12:00/18:00 UTC) is what actually runs.
    """
    hour = (getattr(settings, "bamboo_sync_cron_hour", "") or "").strip() or DEFAULT_SYNC_CRON_HOUR
    minute = (getattr(settings, "bamboo_sync_cron_minute", "") or "").strip() or DEFAULT_SYNC_CRON_MINUTE
    try:
        return CronTrigger(hour=hour, minute=minute, timezone=ZoneInfo("UTC")), hour, minute, False
    except (ValueError, TypeError):
        return (
            CronTrigger(hour=DEFAULT_SYNC_CRON_HOUR, minute=DEFAULT_SYNC_CRON_MINUTE, timezone=ZoneInfo("UTC")),
            DEFAULT_SYNC_CRON_HOUR,
            DEFAULT_SYNC_CRON_MINUTE,
            True,
        )


def build_bamboo_sync_trigger(settings: Settings) -> tuple[CronTrigger, str, str]:
    """
    The scheduled BambooHR sync's fixed wall-clock CronTrigger (UTC) from
    BAMBOO_SYNC_CRON_HOUR / BAMBOO_SYNC_CRON_MINUTE (v2.28.0, CP-01).
    An invalid configuration logs a clear warning and falls back to the
    safe default (00:00/06:00/12:00/18:00 UTC) - it never stops the app.
    Returns (trigger, effective_hour, effective_minute).
    """
    trigger, hour, minute, fell_back = resolve_bamboo_sync_schedule(settings)
    if fell_back:
        logger.warning(
            "Invalid BambooHR sync schedule BAMBOO_SYNC_CRON_HOUR=%r BAMBOO_SYNC_CRON_MINUTE=%r; "
            "falling back to the default fixed schedule hour=%r minute=%r UTC.",
            getattr(settings, "bamboo_sync_cron_hour", ""), getattr(settings, "bamboo_sync_cron_minute", ""),
            hour, minute,
        )
    return trigger, hour, minute


def shutdown_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        pid = os.getpid()
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("BambooHR sync scheduler shut down (pid=%s).", pid)
