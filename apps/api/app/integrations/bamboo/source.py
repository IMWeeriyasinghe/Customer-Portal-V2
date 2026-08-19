"""
BambooHR fetch-and-normalize glue (Gate 3 live sync). Turns raw BambooHR
API responses into the row-dict shapes app/services/sync/orchestrator.py's
SyncInput and app/services/sync/stages.py already expect. No SQL writes
happen here - this module only calls BambooHRClient (read-only) and pure
normalization/resolution helpers, then hands a fully-built SyncInput to
run_full_sync, which owns every write.

Field IDs below are this BambooHR tenant's own custom-report/table field
numbers - tenant configuration, not secrets, and safe to keep in source
control. See docs/BAMBOO_MAPPING.md for the sanitized field-by-field
mapping record. Only BAMBOO_COMPANY_DOMAIN and BAMBOO_API_KEY
(apps/api/.env, gitignored) are credentials.
"""
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.integrations.bamboo.client import BambooHRClient
from app.integrations.bamboo.normalize import bamboo_get_value, clean_text, to_number_or_zero
from app.integrations.bamboo.upsert_rules import BENCH_DEFAULT_CLIENT_NAME, normalize_key, resolve_client_name
from app.repositories.clients import load_known_client_names_normalized
from app.services.employee_status import is_active_status, normalize_employee_status
from app.services.sync.orchestrator import SyncInput

# --- Employee profile custom-report field IDs -------------------------------
EMPLOYEE_ID_FIELD = "id"
FIRST_NAME_FIELD = "1"
LAST_NAME_FIELD = "2"
HIRE_DATE_FIELD = "3"
DEPARTMENT_FIELD = "4"
DOB_FIELD = "6"
MOBILE_PHONE_FIELD = "13"
WORK_EMAIL_FIELD = "15"
JOB_TITLE_FIELD = "17"
LOCATION_FIELD = "18"
STATUS_FIELD = "387"
PREFERRED_NAME_FIELD = "1358"
CLIENT_NAME_FIELD = "4561"
PUBLIC_HOLIDAY_CALENDAR_FIELD = "4562"
MANAGER_NAME_FIELD = "4589"
MANAGER_EMAIL_FIELD = "4590"
WORK_PATTERN_FIELD = "4591"

EMPLOYEE_REPORT_FIELDS = [
    EMPLOYEE_ID_FIELD,
    FIRST_NAME_FIELD,
    LAST_NAME_FIELD,
    HIRE_DATE_FIELD,
    DEPARTMENT_FIELD,
    DOB_FIELD,
    MOBILE_PHONE_FIELD,
    WORK_EMAIL_FIELD,
    JOB_TITLE_FIELD,
    LOCATION_FIELD,
    STATUS_FIELD,
    PREFERRED_NAME_FIELD,
    CLIENT_NAME_FIELD,
    PUBLIC_HOLIDAY_CALENDAR_FIELD,
    MANAGER_NAME_FIELD,
    MANAGER_EMAIL_FIELD,
    WORK_PATTERN_FIELD,
]

# --- Client Details table (per-employee, alias "customWorkPattern") ---------
CLIENT_DETAILS_TABLE_ALIAS = "customWorkPattern"
# BENCH_DEFAULT_CLIENT_NAME is the shared constant from upsert_rules.py -
# app/repositories/clients.py uses the same constant to automatically flag
# this client row as Client.is_internal_bench on upsert.

# --- Leave balance field groups: parent field id -> ".suffix" per metric ----
LEAVE_TYPE_BAMBOO_ID = "88"
LEAVE_FIELD_GROUP = "4535"
TOIL_TYPE_BAMBOO_ID = "86"
TOIL_FIELD_GROUP = "4526"
_BALANCE_SUFFIXES = {
    "time_accrued": ".1",
    "policy": ".2",
    "available_balance": ".3",
    "time_taken": ".4",
    "time_scheduled": ".5",
    "adjustments": ".6",
    "current_balance": ".7",
    "effective_date": ".8",
}


def _balance_report_fields() -> list[str]:
    fields = [EMPLOYEE_ID_FIELD, STATUS_FIELD]
    for group in (LEAVE_FIELD_GROUP, TOIL_FIELD_GROUP):
        fields.extend(f"{group}{suffix}" for suffix in _BALANCE_SUFFIXES.values())
    return fields


@dataclass
class ReconciliationReport:
    """Safe aggregate-only counts - never employee names, emails, DOBs, or raw API payloads."""

    employees_found: int = 0
    active_employees: int = 0
    inactive_employees: int = 0
    clients_found: int = 0
    employee_client_assignments_found: int = 0
    internal_bench_count: int = 0
    unmatched_client_values: list[str] = field(default_factory=list)
    ambiguous_client_mappings: int = 0
    duplicate_source_keys: int = 0
    leave_types_found: int = 0
    leave_balances_found: int = 0
    leave_requests_found: int = 0
    failed_client_detail_fetches: int = 0
    skipped_leave_balance_rows: int = 0
    skipped_leave_request_rows: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "employees_found": self.employees_found,
            "active_employees": self.active_employees,
            "inactive_employees": self.inactive_employees,
            "clients_found": self.clients_found,
            "employee_client_assignments_found": self.employee_client_assignments_found,
            "internal_bench_count": self.internal_bench_count,
            "unmatched_client_values": self.unmatched_client_values,
            "ambiguous_client_mappings": self.ambiguous_client_mappings,
            "duplicate_source_keys": self.duplicate_source_keys,
            "leave_types_found": self.leave_types_found,
            "leave_balances_found": self.leave_balances_found,
            "leave_requests_found": self.leave_requests_found,
            "failed_client_detail_fetches": self.failed_client_detail_fetches,
            "skipped_leave_balance_rows": self.skipped_leave_balance_rows,
            "skipped_leave_request_rows": self.skipped_leave_request_rows,
        }


def _year_start_and_end(today: date) -> tuple[str, str]:
    return f"{today.year}-01-01", f"{today.year}-12-31"


def build_sync_input(
    client: BambooHRClient, db: Session, *, as_of: date | None = None
) -> tuple[SyncInput, ReconciliationReport]:
    """
    Fetches every BambooHR source this portal needs and normalizes it into
    a SyncInput, read-only against BambooHR throughout. Never writes to
    SQL - the caller passes the returned SyncInput to run_full_sync (DRY_RUN
    or LIVE) to actually persist anything.
    """
    as_of = as_of or datetime.now(UTC).date()
    report = ReconciliationReport()

    # --- Employees: List Employees (trusted status) + custom report (detail fields) + directory (photo) ---
    list_rows = client.list_employees()
    report_rows = client.get_custom_report(title="Portal Employee Sync", fields=EMPLOYEE_REPORT_FIELDS)
    # Directory is the confirmed source of a real employee photo URL (a
    # BambooHR-hosted image link, not a protected binary endpoint - see
    # docs/CORE_UI_PARITY.md "Assigned Team" photo investigation). Never
    # logged; stored as-is, served to the browser only through our own
    # authenticated photo proxy (GET /api/v1/staff/{id}/photo), never
    # exposed as a raw URL in any API response.
    directory_rows = client.get_directory()

    list_by_id: dict[str, dict] = {}
    for row in list_rows:
        emp_id = clean_text(row.get("id") or row.get("employeeId"))
        if emp_id:
            list_by_id[emp_id] = row

    directory_by_id: dict[str, dict] = {}
    for row in directory_rows:
        emp_id = clean_text(row.get("id") or row.get("employeeId"))
        if emp_id:
            directory_by_id[emp_id] = row

    report_by_id: dict[str, dict] = {}
    for row in report_rows:
        emp_id = clean_text(bamboo_get_value(row, EMPLOYEE_ID_FIELD, "id", "employeeId"))
        if emp_id:
            report_by_id[emp_id] = row

    all_employee_ids = set(list_by_id) | set(report_by_id)

    employee_rows: list[dict[str, Any]] = []
    active_employee_ids: set[str] = set()

    for emp_id in all_employee_ids:
        list_row = list_by_id.get(emp_id, {})
        rep_row = report_by_id.get(emp_id, {})

        status = clean_text(list_row.get("status")) or clean_text(
            bamboo_get_value(rep_row, STATUS_FIELD, "status")
        )
        is_active = is_active_status(status)
        if is_active:
            active_employee_ids.add(emp_id)
            report.active_employees += 1
        else:
            report.inactive_employees += 1

        manager_email = clean_text(bamboo_get_value(rep_row, MANAGER_EMAIL_FIELD, "managerEmail"))

        first_name = clean_text(bamboo_get_value(rep_row, FIRST_NAME_FIELD, "firstName")) or clean_text(
            list_row.get("firstName")
        )
        last_name = clean_text(bamboo_get_value(rep_row, LAST_NAME_FIELD, "lastName")) or clean_text(
            list_row.get("lastName")
        )
        work_email = clean_text(bamboo_get_value(rep_row, WORK_EMAIL_FIELD, "workEmail")) or clean_text(
            list_row.get("workEmail")
        )
        dir_row = directory_by_id.get(emp_id, {})
        # List-employees wins if it ever carries a photo, directory is the
        # fallback (matches the legacy sync's own merge order).
        photo_url = clean_text(list_row.get("photoUrl")) or clean_text(dir_row.get("photoUrl"))

        employee_rows.append(
            {
                "bamboo_employee_id": emp_id,
                "first_name": first_name,
                "last_name": last_name,
                "display_name": clean_text(list_row.get("displayName")),
                "work_email": work_email,
                "mobile_phone": clean_text(bamboo_get_value(rep_row, MOBILE_PHONE_FIELD, "mobilePhone")),
                "job_title": clean_text(bamboo_get_value(rep_row, JOB_TITLE_FIELD, "jobTitle")),
                # Canonicalized once here so the DB only ever holds a
                # normalized status value; every read-side active/inactive
                # check goes through the same predicate (app/services/
                # employee_status.py), never a raw-string comparison.
                "status": "Active" if is_active else (normalize_employee_status(status) if status else "Inactive"),
                "photo_url": photo_url,
                "date_of_birth": _parse_date(bamboo_get_value(rep_row, DOB_FIELD, "dateOfBirth")),
                "hire_date": _parse_date(bamboo_get_value(rep_row, HIRE_DATE_FIELD, "hireDate")),
                "work_pattern": clean_text(bamboo_get_value(rep_row, WORK_PATTERN_FIELD, "workPattern")),
                "public_holiday_calendar": clean_text(bamboo_get_value(rep_row, PUBLIC_HOLIDAY_CALENDAR_FIELD)),
                "manager_name": clean_text(bamboo_get_value(rep_row, MANAGER_NAME_FIELD, "managerName")),
                "manager_email": manager_email,
            }
        )

    report.employees_found = len(employee_rows)

    # --- Clients + employee-client assignments: Client Details table (authoritative, multi-client) ---
    known_client_names_normalized = load_known_client_names_normalized(db)
    client_rows_by_key: dict[str, dict[str, Any]] = {}
    assignment_rows: list[dict[str, Any]] = []
    fetch_failed_ids: set[str] = set()
    department_by_employee_id = {
        emp_id: clean_text(bamboo_get_value(report_by_id.get(emp_id, {}), DEPARTMENT_FIELD, "department"))
        for emp_id in active_employee_ids
    }

    def _register_client(name: str) -> str:
        source_key = normalize_key(name)
        client_rows_by_key.setdefault(source_key, {"name": name, "source_key": source_key})
        return source_key

    # Pass 1: fetch every active employee's Client Details rows and resolve
    # the explicit (row-present) case immediately - this also discovers
    # every real client name this run will need, which pass 2's
    # department-fallback matching must see (a client that only exists
    # because THIS run discovered it via someone else's Client Details row
    # must still be matchable by department fallback for a blank-client
    # employee - matching against only the pre-existing DB client set would
    # incorrectly under-resolve on a first/cold-start run).
    employees_with_no_rows: list[str] = []
    for emp_id in sorted(active_employee_ids):
        try:
            detail_rows = client.get_employee_table(employee_id=emp_id, table_alias=CLIENT_DETAILS_TABLE_ALIAS)
        except Exception:  # noqa: BLE001 - a transient fetch failure must never look like "no clients"
            fetch_failed_ids.add(emp_id)
            report.failed_client_detail_fetches += 1
            continue

        seen_client_keys_this_employee: dict[str, str] = {}
        rows_used = 0
        for raw in detail_rows:
            if not isinstance(raw, dict):
                continue
            client_name = clean_text(raw.get("customClientName") or raw.get(CLIENT_NAME_FIELD))
            if not client_name:
                continue
            row_id = clean_text(raw.get("id"))

            resolved_name, _method = resolve_client_name(
                explicit_client_field=client_name,
                department=department_by_employee_id.get(emp_id, ""),
                known_client_names_normalized=known_client_names_normalized,
                bench_default_client_name=BENCH_DEFAULT_CLIENT_NAME,
            )
            client_source_key = _register_client(resolved_name)

            if client_source_key in seen_client_keys_this_employee:
                report.ambiguous_client_mappings += 1
            seen_client_keys_this_employee[client_source_key] = row_id

            source_key = f"bamboohr:employee:{emp_id}:clientdetail:{row_id or client_source_key}"
            if any(r["source_key"] == source_key for r in assignment_rows):
                report.duplicate_source_keys += 1
                continue

            assignment_rows.append(
                {
                    "employee_bamboo_id": emp_id,
                    "client_source_key": client_source_key,
                    "source_key": source_key,
                    "start_date": None,
                }
            )
            rows_used += 1

        if rows_used == 0:
            employees_with_no_rows.append(emp_id)

    # Pass 2: department-fallback resolution for employees with zero Client
    # Details rows, now that every client discovered this run is known.
    known_client_names_normalized = known_client_names_normalized | set(client_rows_by_key)
    for emp_id in employees_with_no_rows:
        resolved_name, method = resolve_client_name(
            explicit_client_field="",
            department=department_by_employee_id.get(emp_id, ""),
            known_client_names_normalized=known_client_names_normalized,
            bench_default_client_name=BENCH_DEFAULT_CLIENT_NAME,
        )
        if resolved_name:
            client_source_key = _register_client(resolved_name)
            if method == "bench_department_default":
                report.internal_bench_count += 1
            assignment_rows.append(
                {
                    "employee_bamboo_id": emp_id,
                    "client_source_key": client_source_key,
                    "source_key": f"bamboohr:employee:{emp_id}:deptfallback:{client_source_key}",
                    "start_date": None,
                }
            )
        else:
            dept = department_by_employee_id.get(emp_id, "")
            if dept:
                report.unmatched_client_values.append(dept)

    report.clients_found = len(client_rows_by_key)
    report.employee_client_assignments_found = len(assignment_rows)
    report.unmatched_client_values = sorted(set(report.unmatched_client_values))

    # --- Leave types ---
    leave_type_rows: list[dict[str, Any]] = []
    for row in client.get_time_off_types():
        type_id = clean_text(bamboo_get_value(row, "id"))
        if not type_id:
            continue
        leave_type_rows.append(
            {
                "bamboo_type_id": type_id,
                "name": clean_text(bamboo_get_value(row, "name")),
                "units": clean_text(bamboo_get_value(row, "units")) or "hours",
            }
        )
    report.leave_types_found = len(leave_type_rows)
    leave_type_units_by_id = {r["bamboo_type_id"]: r["units"] for r in leave_type_rows}

    # --- Leave balances (Leave + TOIL field groups via custom report) ---
    balance_report_rows = client.get_custom_report(
        title="Portal Leave Balance Sync", fields=_balance_report_fields()
    )
    leave_balance_rows: list[dict[str, Any]] = []
    primary_client_key_by_employee = _primary_client_key_by_employee(assignment_rows)

    for row in balance_report_rows:
        emp_id = clean_text(bamboo_get_value(row, EMPLOYEE_ID_FIELD, "id"))
        if emp_id not in active_employee_ids:
            continue
        for type_id, group in ((LEAVE_TYPE_BAMBOO_ID, LEAVE_FIELD_GROUP), (TOIL_TYPE_BAMBOO_ID, TOIL_FIELD_GROUP)):
            current_balance = bamboo_get_value(row, f"{group}{_BALANCE_SUFFIXES['current_balance']}")
            time_taken = bamboo_get_value(row, f"{group}{_BALANCE_SUFFIXES['time_taken']}")
            if not clean_text(current_balance):
                report.skipped_leave_balance_rows += 1
                continue
            leave_balance_rows.append(
                {
                    "employee_bamboo_id": emp_id,
                    "client_source_key": primary_client_key_by_employee.get(emp_id),
                    "bamboo_type_id": type_id,
                    "as_of_date": as_of,
                    "balance": to_number_or_zero(current_balance),
                    "used_year_to_date": to_number_or_zero(time_taken),
                    "units": leave_type_units_by_id.get(type_id, "hours"),
                    "retrieved_at": datetime.now(UTC),
                }
            )
    report.leave_balances_found = len(leave_balance_rows)

    # --- Leave (time off) requests, current calendar year ---
    start, end = _year_start_and_end(as_of)
    leave_request_rows: list[dict[str, Any]] = []
    for row in client.get_time_off_requests(start=start, end=end):
        emp_id = clean_text(bamboo_get_value(row, "employeeId") or _nested(row, "employee", "id"))
        request_id = clean_text(bamboo_get_value(row, "id", "requestId", "bambooRequestId"))
        type_id = clean_text(_nested(row, "type", "id") or bamboo_get_value(row, "leaveTypeId", "timeOffTypeId"))
        start_date = _parse_date(bamboo_get_value(row, "start", "startDate"))
        end_date = _parse_date(bamboo_get_value(row, "end", "endDate"))
        amount = _nested(row, "amount", "amount") or bamboo_get_value(row, "amount")
        units = _nested(row, "amount", "unit") or bamboo_get_value(row, "amountUnit", "unit") or "hours"
        status = _nested(row, "status", "status") or bamboo_get_value(row, "status", "requestStatus")

        if not (emp_id and request_id and type_id and start_date and end_date):
            report.skipped_leave_request_rows += 1
            continue
        if emp_id not in active_employee_ids:
            report.skipped_leave_request_rows += 1
            continue

        leave_request_rows.append(
            {
                "bamboo_request_id": request_id,
                "employee_bamboo_id": emp_id,
                "client_source_key": primary_client_key_by_employee.get(emp_id),
                "bamboo_type_id": type_id,
                "status": clean_text(status).lower() or "unknown",
                "start_date": start_date,
                "end_date": end_date,
                "amount": to_number_or_zero(amount),
                "units": clean_text(units) or "hours",
            }
        )
    report.leave_requests_found = len(leave_request_rows)

    sync_input = SyncInput(
        leave_type_rows=leave_type_rows,
        client_rows=list(client_rows_by_key.values()),
        employee_rows=employee_rows,
        assignment_rows=assignment_rows,
        fetch_failed_employee_bamboo_ids=fetch_failed_ids,
        leave_balance_rows=leave_balance_rows,
        leave_request_rows=leave_request_rows,
        as_of=as_of,
    )
    return sync_input, report


def _primary_client_key_by_employee(assignment_rows: list[dict[str, Any]]) -> dict[str, str]:
    result: dict[str, str] = {}
    for row in assignment_rows:
        result.setdefault(row["employee_bamboo_id"], row["client_source_key"])
    return result


def _nested(row: dict, outer: str, inner: str) -> Any:
    value = row.get(outer)
    if isinstance(value, dict):
        return value.get(inner)
    return None


def _parse_date(value: Any) -> date | None:
    text = clean_text(value)
    if not text or text.startswith("0000-00-00"):
        return None
    try:
        return datetime.strptime(text[:10], "%Y-%m-%d").replace(tzinfo=UTC).date()
    except ValueError:
        return None


__all__ = ["ReconciliationReport", "build_sync_input"]
