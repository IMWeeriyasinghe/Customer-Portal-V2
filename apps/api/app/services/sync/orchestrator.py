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

from app.models.sync import SyncRun
from app.services.sync.stages import (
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


def run_full_sync(db: Session, sync_input: SyncInput, *, mode: str = MODE_DRY_RUN) -> SyncRun:
    if mode not in (MODE_DRY_RUN, MODE_LIVE):
        raise ValueError(f"Unknown sync mode: {mode!r}")

    correlation_id = str(uuid.uuid4())
    started_at = datetime.now(UTC)
    sync_run = SyncRun(correlation_id=correlation_id, status="RUNNING", mode=mode, started_at=started_at)
    db.add(sync_run)
    db.flush()

    step_results: dict[str, Any] = {}

    try:
        step_results["leave_types"] = sync_leave_types_stage(db, sync_input.leave_type_rows)
        step_results["clients"] = sync_clients_stage(db, sync_input.client_rows)
        step_results["employees"] = sync_employees_stage(db, sync_input.employee_rows)
        step_results["employee_client_assignments"] = sync_employee_client_assignments_stage(
            db,
            sync_input.assignment_rows,
            fetch_failed_employee_bamboo_ids=sync_input.fetch_failed_employee_bamboo_ids,
            active_employee_bamboo_ids={row["bamboo_employee_id"] for row in sync_input.employee_rows},
            as_of=sync_input.as_of,
        )
        step_results["leave_balances"] = sync_leave_balances_stage(db, sync_input.leave_balance_rows)
        step_results["leave_requests"] = sync_leave_requests_stage(db, sync_input.leave_request_rows)

        sync_run.status = "SUCCESS"
        sync_run.step_results = step_results
        sync_run.completed_at = datetime.now(UTC)

        if mode == MODE_LIVE:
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
        started_at=snapshot["started_at"],
        completed_at=snapshot["completed_at"],
        step_results=snapshot["step_results"],
    )
