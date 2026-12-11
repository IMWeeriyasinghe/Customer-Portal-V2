"""
Full-sync orchestrator (FLOW.md §10, §12 Gate 3). Enforces the required
processing order: leave types/clients -> employees -> employee-client
assignments -> leave data. Records one SyncRun with structured
step_results (FLOW.md §6 revision note — sync_steps folded into this
JSON column for the initial release).

DRY_RUN mode flushes every stage (so counts/would-be-ids are real) and
then rolls back the whole transaction at the end — nothing persists.
LIVE mode commits at the end. Either way, a mid-run exception rolls back
and the SyncRun is marked FAILED with a sanitized error, never a partial
silent commit.
"""
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.sync import SOURCE_MANUAL, SyncRun
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.employment_lifecycle import FUTURE_STARTER
from app.services.sync.lock import LOCK_ID, fence_sync_lock, heartbeat_sync_lock
from app.services.sync.stages import (
    leave_approval_stage,
    purge_confirmed_inactive_employees_stage,
    reconcile_derived_access_stage,
    reconcile_missing_employees_stage,
    sync_client_active_status_stage,
    sync_clients_stage,
    sync_employee_client_assignments_stage,
    sync_employees_stage,
    sync_leave_balances_stage,
    sync_leave_requests_stage,
    sync_leave_types_stage,
)

MODE_DRY_RUN = "DRY_RUN"
MODE_LIVE = "LIVE"


@dataclass
class SyncInput:
    leave_type_rows: list[dict[str, Any]] = field(default_factory=list)
    client_rows: list[dict[str, Any]] = field(default_factory=list)
    employee_rows: list[dict[str, Any]] = field(default_factory=list)
    assignment_rows: list[dict[str, Any]] = field(default_factory=list)
    fetch_failed_employee_bamboo_ids: set[str] = field(default_factory=set)
    leave_balance_rows: list[dict[str, Any]] = field(default_factory=list)
    leave_request_rows: list[dict[str, Any]] = field(default_factory=list)
    as_of: date | None = None
    # True only when the caller can positively confirm every expected
    # BambooHR /employees page was fetched this run (build_sync_input
    # always either completes every page or raises before producing a
    # SyncInput at all - see app/integrations/bamboo/client.py's
    # list_employees, which propagates any page failure as an exception
    # rather than returning a partial list). Tests that want to exercise
    # "partial sync must not prune" pass False directly. Never inferred
    # from "the HTTP request succeeded" alone.
    pagination_confirmed: bool = True
    # The admin who triggered this sync (live-sync HTTP path) or a
    # resolved system/operator user (CLI script) - required to attribute
    # the physical-purge audit trail (AuditEvent.actor_user_id is a
    # mandatory FK). None means "no real actor available" - purge is
    # skipped rather than guessing, never a hard failure of the sync.
    actor_user_id: uuid.UUID | None = None
    # Settings.sync_physical_purge_enabled, threaded through explicitly
    # rather than importing Settings here (orchestrator/stages stay
    # settings-free, like every other stage).
    physical_purge_enabled: bool = True
    # Settings.derived_access_sync_reconcile_enabled. Default False: the
    # materialised derived-access reconciliation stage is SKIPPED entirely
    # (step_results["derived_access"] == {"status": "disabled"}) for both
    # a LIVE and a DRY_RUN sync until an environment explicitly opts in. An
    # explicit admin dry-run diagnostic runs reconcile_all() directly and
    # never goes through this flag.
    derived_access_reconcile_enabled: bool = False


LOCK_LOST_ERROR_PREFIX = "lock_lost"


class SyntheticDataPresent(RuntimeError):
    """v2.30.0: a LIVE sync refused because synthetic leave approval test
    data exists. Raised before anything is written (no SyncRun row)."""


class SyncLockLost(RuntimeError):
    """Raised when the run's lock ownership token no longer holds the lock."""


def run_full_sync(
    db: Session,
    sync_input: SyncInput,
    *,
    mode: str = MODE_DRY_RUN,
    source: str = SOURCE_MANUAL,
    lock_token: str | None = None,
    lock_id: str = LOCK_ID,
) -> SyncRun:
    """
    ``lock_token`` (v2.28.0, CP-01): the caller's SyncLock ownership token.
    When given, ownership is fenced on THIS session between stages and,
    crucially, immediately before the final commit - inside the same
    transaction as the sync's writes (see app/services/sync/lock.py
    fence_sync_lock). Lost ownership rolls back every write and records a
    FAILED run whose sanitized_error starts with ``lock_lost``.
    """
    if mode not in (MODE_DRY_RUN, MODE_LIVE):
        raise ValueError(f"Unknown sync mode: {mode!r}")
    if mode == MODE_LIVE:
        # Server-enforced for EVERY live caller (scheduler, manual trigger,
        # CLI): never mix real BambooHR data with synthetic test rows.
        from app.services.leave_approval_synthetic import SYNC_BLOCKED_MESSAGE, synthetic_data_present

        if synthetic_data_present(db):
            raise SyntheticDataPresent(SYNC_BLOCKED_MESSAGE)

    correlation_id = str(uuid.uuid4())
    started_at = datetime.now(UTC)
    sync_run = SyncRun(
        correlation_id=correlation_id, status="RUNNING", mode=mode, source=source, started_at=started_at
    )
    db.add(sync_run)
    db.flush()

    step_results: dict[str, Any] = {}

    # Active-employees-only platform database
    # (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md): the intended contract is
    # that sync_input.employee_rows only ever carries confirmed-Active
    # rows (enforced at the source in app/integrations/bamboo/source.py),
    # but "who counts as seen/active this run" for reconciliation and
    # assignment-closure is derived here defensively by status too - the
    # same defense-in-depth sync_employees_stage itself applies - so a
    # caller that (mistakenly, or in a hand-built test SyncInput) leaves
    # a non-Active row in employee_rows can never be misread as "this
    # employee is still active" by either downstream stage.
    active_employee_bamboo_ids = {
        row["bamboo_employee_id"]
        for row in sync_input.employee_rows
        if row.get("status") == ACTIVE_STATUS_CANONICAL
    }
    # Task 4 - confirmed future starters are ALSO persistence-eligible
    # (Employee.employment_lifecycle_state == FUTURE_STARTER) but must
    # stay out of active_employee_bamboo_ids above: that set still feeds
    # leave/assignment eligibility (a future starter has not started and
    # must never pick up leave data or a Client Details assignment). This
    # wider set exists ONLY for reconciliation "seen this run" purposes,
    # so a future starter whose hire is cancelled/lapses is soft-
    # deactivated (and later purged) exactly like any other employee no
    # longer eligible, rather than lingering in the database forever.
    persistable_employee_bamboo_ids = active_employee_bamboo_ids | {
        row["bamboo_employee_id"]
        for row in sync_input.employee_rows
        if row.get("employment_lifecycle_state") == FUTURE_STARTER
    }

    def fence(stage: str) -> None:
        """Ownership check before a stage.

        The FINAL check ("commit") always runs inside the sync's own
        transaction (fence_sync_lock), so the ownership proof and the data
        commit atomically. Intermediate checks on Azure SQL use a separate,
        immediately-committed heartbeat session instead: taking the lock
        row's X-lock inside the long sync transaction would make every
        concurrent acquire attempt (manual "Run sync now", the other
        worker's scheduled tick) BLOCK for the whole run instead of being
        refused at once. SQLite is single-writer, so a second session would
        just wait on this transaction's write lock - there the in-transaction
        fence is used throughout (no behavioural difference)."""
        if lock_token is None:
            return
        bind = db.get_bind()
        if stage != "commit" and bind.dialect.name != "sqlite":
            with Session(bind=bind) as side:
                owned = heartbeat_sync_lock(side, token=lock_token, lock_id=lock_id)
        else:
            owned = fence_sync_lock(db, token=lock_token, lock_id=lock_id)
        if not owned:
            raise SyncLockLost(f"{LOCK_LOST_ERROR_PREFIX}: sync lock ownership lost before {stage}")

    try:
        fence("leave_types")
        step_results["leave_types"] = sync_leave_types_stage(db, sync_input.leave_type_rows)
        step_results["clients"] = sync_clients_stage(db, sync_input.client_rows)
        step_results["employees"] = sync_employees_stage(db, sync_input.employee_rows)

        if mode == MODE_DRY_RUN:
            # Everything else this stage would do gets rolled back anyway
            # (like every other stage), but reconciliation is reported as
            # explicitly skipped rather than "applied" so a dry-run report
            # never implies a deactivation happened.
            step_results["reconciliation"] = {
                "status": "skipped_dry_run",
                "active_before": None,
                "active_after": None,
                "inactive_marked": 0,
            }
            step_results["purge"] = {
                "status": "skipped_dry_run",
                "purged": 0,
                "unknown_status_count": None,
            }
        else:
            step_results["reconciliation"] = reconcile_missing_employees_stage(
                db,
                seen_bamboo_ids=persistable_employee_bamboo_ids,
                pagination_confirmed=sync_input.pagination_confirmed,
                as_of=sync_input.as_of,
            )
            step_results["purge"] = purge_confirmed_inactive_employees_stage(
                db,
                reconciliation_status=step_results["reconciliation"]["status"],
                physical_purge_enabled=sync_input.physical_purge_enabled,
                actor_user_id=sync_input.actor_user_id,
            )

        fence("employee_client_assignments")
        step_results["employee_client_assignments"] = sync_employee_client_assignments_stage(
            db,
            sync_input.assignment_rows,
            fetch_failed_employee_bamboo_ids=sync_input.fetch_failed_employee_bamboo_ids,
            active_employee_bamboo_ids=active_employee_bamboo_ids,
            as_of=sync_input.as_of,
        )
        step_results["client_active_status"] = sync_client_active_status_stage(
            db,
            newly_created_client_source_keys=set(step_results["clients"].get("created_source_keys", [])),
            fetch_failed_employee_bamboo_ids=sync_input.fetch_failed_employee_bamboo_ids,
        )
        fence("leave_balances")
        step_results["leave_balances"] = sync_leave_balances_stage(db, sync_input.leave_balance_rows)
        step_results["leave_requests"] = sync_leave_requests_stage(db, sync_input.leave_request_rows)
        # v2.28.0: Team Member Leave Approval reconciliation/notification
        # queueing - LIVE only (a DRY_RUN must never queue anything).
        if mode == MODE_LIVE:
            step_results["leave_approval"] = leave_approval_stage(db, actor_user_id=sync_input.actor_user_id)

        # Runs last: derived Business Partner / Client Manager access is
        # reconciled only after every employee, client, assignment and
        # client-manager-junction row for this run is in place. Skipped
        # entirely unless the environment has explicitly opted in
        # (DERIVED_ACCESS_SYNC_RECONCILE_ENABLED).
        if sync_input.derived_access_reconcile_enabled:
            step_results["derived_access"] = reconcile_derived_access_stage(
                db,
                actor_user_id=sync_input.actor_user_id,
                dry_run=(mode == MODE_DRY_RUN),
                correlation_id=correlation_id,
            )
        else:
            step_results["derived_access"] = {"status": "disabled"}

        sync_run.status = "SUCCESS"
        sync_run.step_results = step_results
        sync_run.completed_at = datetime.now(UTC)

        if mode == MODE_LIVE:
            # Final fence: the owner-checked UPDATE and every sync write
            # commit atomically, or not at all.
            fence("commit")
            db.commit()
        else:
            # Flush already happened inside each stage (repository upserts
            # call db.flush()); rollback discards all of it without ever
            # having committed.
            db.flush()
            snapshot = _snapshot(sync_run)
            db.rollback()
            return _rehydrate(snapshot)

        db.refresh(sync_run)
        return sync_run

    except Exception as exc:  # noqa: BLE001 — must always record a sanitized failure, never crash silently
        db.rollback()
        failed_run = SyncRun(
            correlation_id=correlation_id,
            status="FAILED",
            mode=mode,
            source=source,
            started_at=started_at,
            completed_at=datetime.now(UTC),
            step_results=step_results,
            sanitized_error=str(exc)[:2000],
        )
        db.add(failed_run)
        db.commit()
        db.refresh(failed_run)
        return failed_run


def _snapshot(sync_run: SyncRun) -> dict[str, Any]:
    return {
        "correlation_id": sync_run.correlation_id,
        "status": sync_run.status,
        "mode": sync_run.mode,
        "source": sync_run.source,
        "started_at": sync_run.started_at,
        "completed_at": sync_run.completed_at,
        "step_results": sync_run.step_results,
    }


def _rehydrate(snapshot: dict[str, Any]) -> SyncRun:
    """
    After a DRY_RUN rollback, the in-memory SyncRun row is gone too (it was
    part of the same rolled-back transaction) — return a transient,
    unpersisted SyncRun carrying the computed dry-run results so callers
    still get a real, populated result object without a persisted row.
    """
    return SyncRun(
        correlation_id=snapshot["correlation_id"],
        status=snapshot["status"],
        mode=snapshot["mode"],
        source=snapshot["source"],
        started_at=snapshot["started_at"],
        completed_at=snapshot["completed_at"],
        step_results=snapshot["step_results"],
    )
