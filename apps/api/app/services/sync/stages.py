"""
Sync stage functions. Each takes already-fetched, normalized rows and
returns a counts dict suitable for SyncRun.step_results. The BambooHR
fetch-and-normalize glue that calls BambooHRClient and shapes its raw
responses into these row dicts is not yet wired end-to-end — see
docs/DELIVERY_STATUS.md. The client (app/integrations/bamboo/client.py),
normalizers (app/integrations/bamboo/normalize.py), safe-resolution rules
(app/integrations/bamboo/upsert_rules.py), and everything below this
docstring are real and independently tested against fixtures.

None of these functions commit — the orchestrator (app/services/sync/
orchestrator.py) owns the transaction so a DRY_RUN can flush (to compute
real counts/ids) and then roll back everything at the end.
"""
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.models.client import Client
from app.models.employee import Employee
from app.models.leave import LeaveType
from app.repositories.clients import load_known_client_names_normalized, upsert_client
from app.repositories.employee_client_assignments import (
    close_stale_assignments_for_employee,
    upsert_employee_client_assignment,
)
from app.repositories.employees import upsert_employee
from app.repositories.leave import upsert_leave_balance_snapshot, upsert_leave_request, upsert_leave_type


def sync_clients_stage(db: Session, client_rows: list[dict[str, Any]]) -> dict[str, int]:
    created = updated = 0
    for row in client_rows:
        _, was_created = upsert_client(db, name=row["name"], source_key=row["source_key"])
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated, "total": len(client_rows)}


def sync_employees_stage(db: Session, employee_rows: list[dict[str, Any]]) -> dict[str, int]:
    created = updated = 0
    for row in employee_rows:
        fields = {k: v for k, v in row.items() if k != "bamboo_employee_id"}
        _, was_created = upsert_employee(db, bamboo_employee_id=row["bamboo_employee_id"], **fields)
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated, "total": len(employee_rows)}


def sync_employee_client_assignments_stage(
    db: Session,
    assignment_rows: list[dict[str, Any]],
    *,
    fetch_failed_employee_bamboo_ids: set[str] | None = None,
    active_employee_bamboo_ids: set[str] | None = None,
    as_of: date | None = None,
) -> dict[str, int]:
    """
    assignment_rows: [{employee_bamboo_id, client_source_key, source_key, start_date}, ...]
    fetch_failed_employee_bamboo_ids: employees whose Client Details fetch
    failed this run — their existing assignments are never closed, even if
    they have zero rows in assignment_rows this run (FLOW.md §10).
    active_employee_bamboo_ids: every employee considered "active" this
    run (typically all of sync_input.employee_rows). An active employee
    with zero assignment rows AND not in fetch_failed_employee_bamboo_ids
    is a genuine "removed from every client" signal and their existing
    assignments are closed; falls back to assignment_rows' own employee
    ids (plus the failed set) if not supplied, for simpler callers/tests.
    """
    fetch_failed = fetch_failed_employee_bamboo_ids or set()
    as_of = as_of or datetime.now(UTC).date()

    created = updated = closed = 0
    rows_by_employee: dict[str, list[dict[str, Any]]] = {}
    for row in assignment_rows:
        rows_by_employee.setdefault(row["employee_bamboo_id"], []).append(row)

    employee_ids_seen: set[str] = active_employee_bamboo_ids or (set(rows_by_employee) | fetch_failed)

    for employee_bamboo_id in employee_ids_seen:
        employee = db.query(Employee).filter(Employee.bamboo_employee_id == employee_bamboo_id).first()
        if not employee:
            continue

        rows = rows_by_employee.get(employee_bamboo_id, [])
        keep_source_keys: set[str] = set()

        for row in rows:
            client = db.query(Client).filter(Client.source_key == row["client_source_key"]).first()
            if not client:
                continue
            keep_source_keys.add(row["source_key"])
            _, was_created = upsert_employee_client_assignment(
                db,
                employee_id=employee.id,
                client_id=client.id,
                source_key=row["source_key"],
                start_date=row.get("start_date"),
            )
            created += int(was_created)
            updated += int(not was_created)

        if employee_bamboo_id not in fetch_failed:
            closed += close_stale_assignments_for_employee(
                db, employee_id=employee.id, keep_source_keys=keep_source_keys, as_of=as_of
            )

    return {"created": created, "updated": updated, "closed": closed}


def sync_leave_types_stage(db: Session, leave_type_rows: list[dict[str, Any]]) -> dict[str, int]:
    created = updated = 0
    for row in leave_type_rows:
        _, was_created = upsert_leave_type(
            db, bamboo_type_id=row["bamboo_type_id"], name=row["name"], units=row.get("units", "hours")
        )
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated, "total": len(leave_type_rows)}


def sync_leave_balances_stage(db: Session, balance_rows: list[dict[str, Any]]) -> dict[str, int]:
    created = updated = skipped = 0
    for row in balance_rows:
        employee = db.query(Employee).filter(Employee.bamboo_employee_id == row["employee_bamboo_id"]).first()
        leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == row["bamboo_type_id"]).first()
        if not employee or not leave_type:
            skipped += 1
            continue

        client = None
        if row.get("client_source_key"):
            client = db.query(Client).filter(Client.source_key == row["client_source_key"]).first()

        _, was_created = upsert_leave_balance_snapshot(
            db,
            employee_id=employee.id,
            client_id=client.id if client else None,
            leave_type_id=leave_type.id,
            as_of_date=row["as_of_date"],
            balance=row["balance"],
            used_year_to_date=row.get("used_year_to_date", 0),
            units=row.get("units", "hours"),
            retrieved_at=row.get("retrieved_at", datetime.now(UTC)),
        )
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated, "skipped": skipped}


def sync_leave_requests_stage(db: Session, request_rows: list[dict[str, Any]]) -> dict[str, int]:
    created = updated = skipped = 0
    for row in request_rows:
        employee = db.query(Employee).filter(Employee.bamboo_employee_id == row["employee_bamboo_id"]).first()
        leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == row["bamboo_type_id"]).first()
        if not employee or not leave_type:
            skipped += 1
            continue

        client = None
        if row.get("client_source_key"):
            client = db.query(Client).filter(Client.source_key == row["client_source_key"]).first()

        _, was_created = upsert_leave_request(
            db,
            bamboo_request_id=row["bamboo_request_id"],
            employee_id=employee.id,
            client_id=client.id if client else None,
            leave_type_id=leave_type.id,
            status=row["status"],
            start_date=row["start_date"],
            end_date=row["end_date"],
            amount=row["amount"],
            units=row.get("units", "hours"),
        )
        created += int(was_created)
        updated += int(not was_created)
    return {"created": created, "updated": updated, "skipped": skipped}


__all__ = [
    "load_known_client_names_normalized",
    "sync_clients_stage",
    "sync_employee_client_assignments_stage",
    "sync_employees_stage",
    "sync_leave_balances_stage",
    "sync_leave_requests_stage",
    "sync_leave_types_stage",
]
