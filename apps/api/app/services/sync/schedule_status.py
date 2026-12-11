"""
Read-only Data Synchronisation overview (v2.29.0, CP-01): the automatic
BambooHR sync's effective schedule, its next fixed run, and summaries of
the most recent runs - DB-only (a handful of indexed LIMIT 1 queries on
sync_runs plus one sync_locks primary-key read), never a BambooHR call.

Multi-worker note: the scheduler runs inside every gunicorn worker (see
app/services/scheduler.py), and a web worker answering this request may
not even hold an APScheduler instance. The next run is therefore derived
from the SAME cron configuration the scheduler uses
(resolve_bamboo_sync_schedule - including its invalid-value fallback),
never from in-process APScheduler state. A manual "Run sync now" never
shifts it: the schedule is fixed wall-clock UTC slots.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from itertools import pairwise
from zoneinfo import ZoneInfo

from apscheduler.triggers.cron import CronTrigger
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.sync import SOURCE_SCHEDULED, SyncLock, SyncRun
from app.services.scheduler import resolve_bamboo_sync_schedule
from app.services.sync.error_summary import summarize_sync_error
from app.services.sync.lock import LOCK_ID, stale_after_for

# A slot is "delayed" when this long has passed since it was due and no
# scheduled run has started for it (and nothing is running).
DELAYED_GRACE = timedelta(minutes=15)
# A scheduled tick records its SyncRun a moment after the slot; allow for
# clock skew between workers when matching a run to its slot.
_SLOT_MATCH_TOLERANCE = timedelta(minutes=1)
_MAX_LISTED_TIMES = 8
_ERROR_PREVIEW = 300

PAUSED_DESCRIPTION = "Automatic synchronisation paused"


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _iso(value: datetime | None) -> str | None:
    value = _aware(value)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z") if value else None


def daily_fire_minutes(trigger) -> tuple[int, ...]:
    """Minutes-past-midnight (UTC) the trigger fires at on a single day. The
    configured fields are only hour/minute, so every day repeats this.
    Cached per expression - "*"/"*" would otherwise walk 1,440 slots per poll."""
    return _daily_fire_minutes(tuple(str(f) for f in trigger.fields))


@lru_cache(maxsize=32)
def _daily_fire_minutes(fields: tuple[str, ...]) -> tuple[int, ...]:
    names = ("year", "month", "day", "week", "day_of_week", "hour", "minute", "second")
    trigger = CronTrigger(**dict(zip(names, fields, strict=True)), timezone=ZoneInfo("UTC"))
    start = datetime(2026, 1, 1, tzinfo=UTC)
    end = start + timedelta(days=1)
    out: list[int] = []
    probe = start - timedelta(microseconds=1)
    prev = None
    while len(out) <= 1440:
        nxt = trigger.get_next_fire_time(prev, probe)
        if nxt is None or nxt >= end:
            break
        out.append(int((nxt - start).total_seconds() // 60))
        prev = nxt
        probe = nxt + timedelta(seconds=1)
    return tuple(out)


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def describe_schedule(trigger) -> str:
    """Human-readable form of the effective UTC schedule, e.g.
    'Every 6 hours at 00:00, 06:00, 12:00 and 18:00 UTC' or 'Every 30 minutes'."""
    times = daily_fire_minutes(trigger)
    if not times:
        return "Custom schedule (UTC)"
    if len(times) == 1:
        return f"Daily at {_hhmm(times[0])} UTC"
    gaps = {b - a for a, b in pairwise(times)} | {times[0] + 1440 - times[-1]}
    listed = _join([_hhmm(t) for t in times]) if len(times) <= _MAX_LISTED_TIMES else None
    if len(gaps) == 1:
        gap = gaps.pop()
        if gap < 60 or gap % 60:
            unit = "minute" if gap == 1 else f"{gap} minutes"
            phase = times[0] % gap
            suffix = "" if phase == 0 else f" (from :{phase:02d} past the hour)"
            return f"Every {unit}{suffix}"
        hours = gap // 60
        every = "hour" if hours == 1 else f"{hours} hours"
        return f"Every {every} at {listed} UTC" if listed else f"Every {every} (UTC)"
    return f"{len(times)} times a day at {listed} UTC" if listed else f"{len(times)} times a day (UTC)"


def short_frequency(trigger) -> str:
    """The cadence alone, for the overview's hero metric: 'Every 30 minutes',
    'Every 6 hours', 'Daily at 03:15 UTC' - describe_schedule minus the slot list."""
    full = describe_schedule(trigger)
    if full.startswith("Every "):
        for sep in (" at ", " ("):
            full = full.split(sep, 1)[0]
    elif " times a day" in full:
        full = full.split(" at ", 1)[0].split(" (", 1)[0]
    return full


def previous_fire_time(trigger, now: datetime) -> datetime | None:
    """The most recent slot at or before ``now`` (within the last day)."""
    times = daily_fire_minutes(trigger)
    if not times:
        return None
    midnight = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    for day in (midnight, midnight - timedelta(days=1)):
        for m in reversed(times):
            candidate = day + timedelta(minutes=m)
            if candidate <= now:
                return candidate
    return None


def _summary(run: SyncRun | None, *, with_error: bool = False) -> dict | None:
    if run is None:
        return None
    started, completed = _aware(run.started_at), _aware(run.completed_at)
    duration = (completed - started).total_seconds() if started and completed else None
    out = {
        "id": str(run.id),
        "status": run.status,
        "mode": run.mode,
        "source": run.source,
        "started_at": _iso(started),
        "completed_at": _iso(completed),
        "duration_seconds": round(duration) if duration is not None and duration >= 0 else None,
    }
    if with_error:
        # v2.30.0: a fixed display-safe summary, never the raw stored text.
        out["error_preview"] = (summarize_sync_error(run.sanitized_error) or "")[:_ERROR_PREVIEW]
    return out


def _latest(db: Session, *criteria) -> SyncRun | None:
    return db.query(SyncRun).filter(*criteria).order_by(SyncRun.started_at.desc(), SyncRun.id.desc()).first()


@dataclass(frozen=True)
class _LockState:
    held: bool
    acquired_at: datetime | None
    holder: str | None


def _lock_state(db: Session, now: datetime) -> _LockState:
    row = db.get(SyncLock, LOCK_ID)
    locked_at = _aware(row.locked_at) if row is not None else None
    if locked_at is None or locked_at < now - stale_after_for(LOCK_ID):
        return _LockState(False, None, None)
    # Only the holder KIND is exposed ("scheduled"/"manual"), never the token.
    kind = (row.locked_by or "").split(":", 1)[0] or None
    return _LockState(True, locked_at, kind if kind in ("scheduled", "manual") else None)


def compute_sync_status(db: Session, settings: Settings, now: datetime | None = None) -> dict:
    now = (now or datetime.now(UTC)).astimezone(UTC)
    trigger, hour, minute, fell_back = resolve_bamboo_sync_schedule(settings)
    enabled = bool(settings.bamboo_sync_scheduler_enabled)
    configured = bool(settings.bamboo_company_domain and settings.bamboo_api_key)
    scheduled_mode = "LIVE" if settings.enable_bamboo_sync_writes else "DRY_RUN"

    if not enabled:
        scheduler_status = "paused"
    elif not configured:
        scheduler_status = "not_configured"
    else:
        scheduler_status = "active"
    active = scheduler_status == "active"

    last_attempt = _latest(db)
    last_completed = _latest(db, SyncRun.completed_at.is_not(None))
    last_success = _latest(db, SyncRun.status == "SUCCESS", SyncRun.mode == "LIVE")
    last_dry_run = _latest(db, SyncRun.mode == "DRY_RUN")
    last_failure = _latest(db, SyncRun.status == "FAILED")
    last_scheduled = _latest(db, SyncRun.source == SOURCE_SCHEDULED)

    lock = _lock_state(db, now)
    # A RUNNING row only counts while it is younger than the lock's own stale
    # threshold - a crashed process can leave a RUNNING row behind forever.
    running_row = _latest(db, SyncRun.status == "RUNNING", SyncRun.started_at >= now - stale_after_for(LOCK_ID))
    running = lock.held or running_row is not None

    next_run = trigger.get_next_fire_time(None, now) if active else None
    previous_slot = previous_fire_time(trigger, now) if active else None
    delayed = False
    if active and previous_slot is not None and not running and now - previous_slot > DELAYED_GRACE:
        last_sched_start = _aware(last_scheduled.started_at) if last_scheduled else None
        delayed = last_sched_start is None or last_sched_start < previous_slot - _SLOT_MATCH_TOLERANCE

    last_outcome = last_completed.status if last_completed is not None else None
    if running:
        state = "running"
    elif last_outcome == "FAILED":
        state = "failed"
    elif delayed:
        state = "delayed"
    elif scheduler_status != "active":
        state = scheduler_status
    else:
        state = "ok"

    completed_summary = _summary(last_completed)
    return {
        "now": _iso(now),
        "timezone": "UTC",
        "scheduler_enabled": enabled,
        "scheduler_status": scheduler_status,
        "bamboo_configured": configured,
        "scheduled_mode": scheduled_mode,
        "cron_hour": hour,
        "cron_minute": minute,
        "config_fallback": fell_back,
        "schedule_description": describe_schedule(trigger) if enabled else PAUSED_DESCRIPTION,
        "effective_schedule_description": describe_schedule(trigger),
        "refresh_frequency": short_frequency(trigger),
        "next_run_at": _iso(next_run),
        "previous_scheduled_at": _iso(previous_slot),
        "delayed": delayed,
        "delayed_grace_minutes": int(DELAYED_GRACE.total_seconds() // 60),
        "running": running,
        "lock_held": lock.held,
        "lock_acquired_at": _iso(lock.acquired_at),
        "lock_holder": lock.holder,
        "current_run": _summary(running_row),
        "last_successful_refresh": _summary(last_success),
        "last_attempt": _summary(last_attempt),
        "last_dry_run": _summary(last_dry_run),
        "last_failure": _summary(last_failure, with_error=True),
        "last_completed": completed_summary,
        "last_duration_seconds": completed_summary["duration_seconds"] if completed_summary else None,
        "last_outcome": last_outcome,
        "state": state,
    }
