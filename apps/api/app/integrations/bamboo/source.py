"""
BambooHR fetch-and-normalize glue (Gate 3 live sync). Turns raw BambooHR
API responses into the row-dict shapes app/services/sync/orchestrator.py's
SyncInput and app/services/sync/stages.py already expect. No SQL writes
happen here - this module only calls BambooHRClient (read-only) and pure
normalization/resolution helpers, then hands a fully-built SyncInput to
run_full_sync, which owns every write.

Field IDs below are this BambooHR tenant's own custom-report/table field
numbers - tenant configuration, not secrets, and safe to keep in source
control. See docs/integrations/bamboohr/BAMBOO_MAPPING.md for the sanitized field-by-field
mapping record. Only BAMBOO_COMPANY_DOMAIN and BAMBOO_API_KEY
(apps/api/.env, gitignored) are credentials.
"""
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.integrations.bamboo.client import BambooHRClient, BambooHRError
from app.integrations.bamboo.normalize import bamboo_get_value, clean_text, to_number_or_none, to_number_or_zero
from app.integrations.bamboo.time_off import parse_time_off_row
from app.integrations.bamboo.upsert_rules import BENCH_DEFAULT_CLIENT_NAME, normalize_key, resolve_client_name
from app.repositories.clients import load_known_client_names_normalized
from app.services.display_name import resolve_display_name
from app.services.employee_status import is_active_status, is_confirmed_inactive, normalize_employee_status
from app.services.employment_lifecycle import FUTURE_STARTER, resolve_employment_lifecycle_state
from app.services.sync.orchestrator import SyncInput

# Bounded concurrency for the Reports To two-step resolution - each call
# is a single-employee GET, not a bulk endpoint, so this is deliberately
# capped low (mirrors the legacy sync's own proven
# BAMBOO_SUPERVISOR_EID_MAX_WORKERS default).
REPORTS_TO_MAX_WORKERS = 5

# Bounded concurrency for the Client Details table fetch below - one GET
# per active employee (hundreds of them), same "single-employee GET, not
# a bulk endpoint" shape as Reports To above, so kept in the same
# conservative range rather than raised further just because it's a
# bigger loop.
CLIENT_DETAILS_MAX_WORKERS = 8


@dataclass(frozen=True)
class BambooEmployeeIdentity:
    """
    A resolved employee identity - used both for the bulk in-memory
    Reports To index and the live per-supervisor fallback fetch, so both
    paths produce the exact same shape and neither can drop a field the
    other preserves. employee_number here is the supervisor's own
    ordinary Company Employee Number (BambooHR "employeeNumber" on the
    SUPERVISOR's own record) - there is no separate "manager number"
    field in BambooHR; a manager is just another employee.
    """

    bamboo_employee_id: str
    employee_number: str
    display_name: str
    work_email: str


def _safe_fetch_client_details(client: BambooHRClient, employee_id: str) -> list[dict] | None:
    """None means the fetch itself failed (any exception, not just BambooHRError - a transient failure here
    must never be indistinguishable from "this employee genuinely has no Client Details rows")."""
    try:
        return client.get_employee_table(employee_id=employee_id, table_alias=CLIENT_DETAILS_TABLE_ALIAS)
    except Exception:  # noqa: BLE001
        return None


def _safe_fetch_supervisor_eid(client: BambooHRClient, employee_id: str) -> str:
    """Returns "" on any failure - a transient error must never block the rest of the sync or guess a value."""
    try:
        data = client.get_employee_fields(employee_id=employee_id, fields=["supervisorEId"])
    except BambooHRError:
        return ""
    return clean_text(data.get("supervisorEId")) if isinstance(data, dict) else ""


def _safe_fetch_supervisor_identity(
    client: BambooHRClient, supervisor_bamboo_id: str
) -> BambooEmployeeIdentity | None:
    """
    Resolves a supervisor's own bamboo id to a full BambooEmployeeIdentity
    (name, email, AND their own employeeNumber - never only name/email).
    None only on a genuine fetch failure or a response with absolutely no
    resolvable signal at all - a supervisor who resolves but has no
    visible/set work email (or employee number) still returns whatever IS
    available, so the manager id/name/number are preserved rather than
    discarded entirely just because one field is invisible to this API
    key (that is not the same as the supervisor not existing).
    """
    try:
        data = client.get_employee_fields(
            employee_id=supervisor_bamboo_id, fields=["displayName", "workEmail", "employeeNumber"]
        )
    except BambooHRError:
        return None
    if not isinstance(data, dict):
        return None
    email = clean_text(data.get("workEmail"))
    name = clean_text(data.get("displayName"))
    employee_number = clean_text(data.get("employeeNumber"))
    if not name and not email and not employee_number:
        return None
    return BambooEmployeeIdentity(
        bamboo_employee_id=supervisor_bamboo_id,
        employee_number=employee_number,
        display_name=name,
        work_email=email,
    )


# --- Employee profile custom-report field IDs -------------------------------
EMPLOYEE_ID_FIELD = "id"
# BambooHR's standard "employeeNumber" field (a built-in field name, not
# a numeric custom-field id - same style as workEmail/firstName/lastName
# below). This is the company-assigned Employee Number, a distinct
# identifier from EMPLOYEE_ID_FIELD ("id", BambooHR's own internal
# record id) - the two must never be conflated (see Employee model's
# own comment and docs/integrations/bamboohr/BAMBOO_MAPPING.md).
EMPLOYEE_NUMBER_FIELD = "employeeNumber"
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
# Custom-report field 1358 was previously requested here as "Preferred
# name" (docs/integrations/bamboohr/BAMBOO_MAPPING.md). Live-verified against this tenant: the
# "Portal Employee Sync" custom report returns this field BLANK for 100%
# of employees (0/500) - it is the wrong/non-functional id for Preferred
# Name here, the same class of tenant-config mismatch already recorded for
# 4562/4589/4590/4591. The real, populated Preferred Name is read from
# GET /employees/directory -> "preferredName" (see build_sync_input
# below), which the sync already fetches. Kept as a named constant for
# traceability; deliberately NOT in EMPLOYEE_REPORT_FIELDS.
PREFERRED_NAME_FIELD = "1358"
CLIENT_NAME_FIELD = "4561"

# UAT correction (docs/integrations/bamboohr/BAMBOO_MAPPING.md, "Field-mapping investigation"):
# 4562/4589/4590/4591 are Client Details TABLE column ids (from GET
# /v1/meta/tables for the customWorkPattern table), never valid fields for
# the "Portal Employee Sync" custom report - they were previously included
# in EMPLOYEE_REPORT_FIELDS by mistake, which is exactly why
# employees.manager_name/manager_email/work_pattern/public_holiday_calendar
# were always empty (confirmed: 0/489 real employees had any value in any
# of the four columns).
#
# CLIENT_NAME_FIELD (4561) is DELIBERATELY NOT included here (v2.12.2) -
# it was previously assumed "harmless but unused" since the real
# client-name value is separately, correctly read from each Client
# Details row directly (see the per-row loop below). Live-confirmed this
# was wrong: requesting a per-Client-Details-engagement field in this
# employee-level report makes BambooHR return one "Portal Employee Sync"
# row per Client Details relationship instead of one row per employee -
# for any employee with 2+ such rows (current OR historical), only ONE
# of the resulting rows carries the real, populated profile; the rest
# are near-empty "ghost" rows (id + that row's own customClientName only,
# every other field blank). A naive last-write-wins read of these rows
# could silently lose a real employee's entire profile (name, Employee
# Number, email, phone, DOB, hire date, department, status - every field
# this report carries) to whichever row the API happened to return last.
# Confirmed live: removing this one field restores exactly one row per
# employee with zero duplicates (518 rows / 518 unique ids / 0 dupes,
# vs. 530 rows / 518 ids / 12 duplicated with it present).
EMPLOYEE_REPORT_FIELDS = [
    EMPLOYEE_ID_FIELD,
    EMPLOYEE_NUMBER_FIELD,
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
]

# --- Client Details table (per-employee, alias "customWorkPattern") ---------
CLIENT_DETAILS_TABLE_ALIAS = "customWorkPattern"
# Per-CLIENT-ENGAGEMENT fields living on each Client Details row (live-
# verified against this tenant's own GET /v1/meta/tables response for the
# customWorkPattern table - see docs/integrations/bamboohr/BAMBOO_MAPPING.md). Note the alias
# "customAustralianWorkingDaysandHours" is a confirmed Bamboo tenant
# label/alias mismatch for what is actually the Client Manager NAME field
# - not a mistake in this codebase, an artifact of the tenant's own field
# configuration, ported as-is from the proven legacy mapping.
CLIENT_MANAGER_NAME_FIELD = "4562"
CLIENT_MANAGER_NAME_ALIAS = "customAustralianWorkingDaysandHours"
CLIENT_MANAGER_PHONE_FIELD = "4588"
CLIENT_MANAGER_PHONE_ALIAS = "customManagerPhoneNumber"
CLIENT_MANAGER_EMAIL_FIELD = "4589"
CLIENT_MANAGER_EMAIL_ALIAS = "customManagerEmail"
CLIENT_WORK_PATTERN_FIELD = "4590"
CLIENT_WORK_PATTERN_ALIAS = "customWorkPattern1"
CLIENT_PUBLIC_HOLIDAY_FIELD = "4591"
CLIENT_PUBLIC_HOLIDAY_ALIAS = "customPublicHolidayCalendar"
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
    # The leave balance/parity custom report ("Portal Leave Balance
    # Sync") is keyed by Employee Number (employeeNumber), not by
    # BambooHR's internal id (docs/integrations/bamboohr/BAMBOO_MAPPING.md, live-verified
    # against the legacy sync's own proven field usage in
    # sync_leave_balances.py). EMPLOYEE_ID_FIELD is intentionally NOT
    # requested here - resolving a balance row must go through
    # employee_number only, never fall back to a BambooHR id this report
    # was never keyed by.
    fields = [EMPLOYEE_NUMBER_FIELD, STATUS_FIELD]
    for group in (LEAVE_FIELD_GROUP, TOIL_FIELD_GROUP):
        fields.extend(f"{group}{suffix}" for suffix in _BALANCE_SUFFIXES.values())
    return fields


@dataclass
class ReconciliationReport:
    """Safe aggregate-only counts - never employee names, emails, DOBs, or raw API payloads."""

    employees_found: int = 0
    active_employees: int = 0
    inactive_employees: int = 0
    unknown_status_employees: int = 0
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
    # Employee Number data-quality signals (Section 2/8, final identifier
    # decision) - never guessed/silently resolved, always surfaced.
    duplicate_employee_numbers: list[str] = field(default_factory=list)
    unresolved_leave_balance_employee_numbers: int = 0
    # Task 4/8 - confirmed future starters (Employee.employment_lifecycle_
    # state == FUTURE_STARTER, see app/services/employment_lifecycle.py).
    # future_starters_included is also counted once within
    # inactive_employees/unknown_status_employees above (whichever bucket
    # their raw status fell into) - this field exists purely to make the
    # eligible subset visible on its own, not to double-count employees.
    future_starters_included: int = 0
    # A non-Active record that carried a hire_date but did not qualify as
    # a future starter (hire_date not strictly after as_of, or the status
    # was Terminated) - never silently treated as eligible.
    future_starters_rejected: int = 0
    # v2.12.2 canary - employee ids for whom the "Portal Employee Sync"
    # custom report returned MORE THAN ONE row this run. Should always be
    # empty now that EMPLOYEE_REPORT_FIELDS no longer requests a
    # per-Client-Details-engagement field (see that comment for the full
    # root cause this guards against); non-empty here is the signal to
    # investigate a recurrence, never a silent data loss.
    duplicate_employee_report_rows: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "employees_found": self.employees_found,
            "active_employees": self.active_employees,
            "inactive_employees": self.inactive_employees,
            "unknown_status_employees": self.unknown_status_employees,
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
            "duplicate_employee_numbers": self.duplicate_employee_numbers,
            "unresolved_leave_balance_employee_numbers": self.unresolved_leave_balance_employee_numbers,
            "future_starters_included": self.future_starters_included,
            "future_starters_rejected": self.future_starters_rejected,
            "duplicate_employee_report_rows": self.duplicate_employee_report_rows,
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
    # docs/qa/CORE_UI_PARITY.md "Assigned Team" photo investigation). Never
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

    # Lightweight canary (v2.12.2), not a merge/fallback - behavior is
    # still simple last-write-wins, which is correct now that
    # EMPLOYEE_REPORT_FIELDS no longer requests a per-Client-Details-
    # engagement field (see that comment for the full root cause). This
    # only gives future visibility if a duplicate id ever recurs (e.g.
    # someone re-adds a per-engagement field later) - never silent again.
    report_by_id: dict[str, dict] = {}
    duplicate_employee_report_ids: set[str] = set()
    for row in report_rows:
        emp_id = clean_text(bamboo_get_value(row, EMPLOYEE_ID_FIELD, "id", "employeeId"))
        if not emp_id:
            continue
        if emp_id in report_by_id:
            duplicate_employee_report_ids.add(emp_id)
        report_by_id[emp_id] = row
    report.duplicate_employee_report_rows = sorted(duplicate_employee_report_ids)

    all_employee_ids = set(list_by_id) | set(report_by_id)

    employee_rows: list[dict[str, Any]] = []
    active_employee_ids: set[str] = set()
    # Confirmed future starters (Task 4) - tracked separately from
    # active_employee_ids, which keeps its existing, narrower meaning
    # ("confirmed Active") everywhere else it's already used (Reports To
    # resolution scope, leave balance/request eligibility) - a future
    # starter hasn't started yet and must never pick up leave data or
    # count toward those other active-only computations. This set is
    # consulted ONLY for the final persistence-eligibility filter below.
    future_starter_ids: set[str] = set()

    for emp_id in all_employee_ids:
        list_row = list_by_id.get(emp_id, {})
        rep_row = report_by_id.get(emp_id, {})

        status = clean_text(list_row.get("status")) or clean_text(
            bamboo_get_value(rep_row, STATUS_FIELD, "status")
        )
        hire_date = _parse_date(bamboo_get_value(rep_row, HIRE_DATE_FIELD, "hireDate"))
        is_active = is_active_status(status)
        if is_active:
            active_employee_ids.add(emp_id)
            report.active_employees += 1
        elif is_confirmed_inactive(status):
            report.inactive_employees += 1
        else:
            report.unknown_status_employees += 1

        lifecycle_state = resolve_employment_lifecycle_state(status=status, hire_date=hire_date, as_of=as_of)
        if lifecycle_state == FUTURE_STARTER:
            future_starter_ids.add(emp_id)
            report.future_starters_included += 1
        elif not is_active and hire_date is not None:
            # Had SOME hire_date evidence but didn't qualify (not
            # strictly future, or the status was Terminated) - a data
            # anomaly worth surfacing, never silently treated as eligible.
            report.future_starters_rejected += 1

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

        # BambooHR "Preferred Name" - read from GET /employees/directory
        # (the reliable, populated source for this tenant: ~82% of active
        # employees have one). List Employees is the secondary source if a
        # directory row is missing. Custom-report field 1358 is NOT used -
        # it is blank for every employee here (see PREFERRED_NAME_FIELD's
        # comment). A first-name substitute, not a full name; consumed only
        # via resolve_display_name.
        preferred_name = clean_text(dir_row.get("preferredName")) or clean_text(
            list_row.get("preferredName")
        )

        # Company Employee Number (BambooHR "employeeNumber" standard
        # field) - a distinct human-facing identifier from emp_id
        # (BambooHR's own internal record id, "id"). Never derived from
        # or compared against emp_id anywhere - see Employee model's
        # own comment. Blank when BambooHR reports no employee number,
        # never guessed.
        employee_number = clean_text(bamboo_get_value(rep_row, EMPLOYEE_NUMBER_FIELD, "employeeNumber"))

        employee_rows.append(
            {
                "bamboo_employee_id": emp_id,
                "employee_number": employee_number,
                "first_name": first_name,
                "last_name": last_name,
                "preferred_name": preferred_name,
                # Resolved here (not left as the raw, sometimes-blank
                # Bamboo displayName) so a genuinely blank source value
                # never persists as a blank Employee.display_name - see
                # app/services/display_name.py's own docstring for the
                # full precedence. Preferred Name is now the first tier:
                # a two-part preferred name is used verbatim, a single-part
                # one is paired with the legal last name, otherwise legal
                # "first last". Tier 5 ("Unnamed employee") is excluded at
                # this layer (allow_unnamed_fallback=False): an unresolved
                # name stays "" in the database, never the placeholder
                # string, so it stays distinguishable from a
                # genuinely-resolved one for any future backfill pass.
                "display_name": resolve_display_name(
                    preferred_name,
                    clean_text(list_row.get("displayName")),
                    first_name,
                    last_name,
                    work_email,
                    allow_unnamed_fallback=False,
                ),
                "work_email": work_email,
                # BambooHR employee Department (v2.28.0, CP-02) - the source
                # of the Back of House rule (app/services/employee_eligibility.py).
                # Trimmed verbatim; "" when BambooHR reports none. None (never
                # written) when this employee's custom-report row is missing
                # entirely, so an unreadable source can never be mistaken
                # for a confirmed (blank) Front of House department.
                "department": (
                    clean_text(bamboo_get_value(rep_row, DEPARTMENT_FIELD, "department")) if rep_row else None
                ),
                "mobile_phone": clean_text(bamboo_get_value(rep_row, MOBILE_PHONE_FIELD, "mobilePhone")),
                "job_title": clean_text(bamboo_get_value(rep_row, JOB_TITLE_FIELD, "jobTitle")),
                # Canonicalized once here so this row's status always
                # agrees with the is_active/is_confirmed_inactive/
                # unknown-status partition just computed above (no
                # separate "blank means Inactive" special case - a blank
                # status is Unknown, exactly like normalize_employee_status
                # says, never silently treated as a confirmed inactive).
                "status": normalize_employee_status(status),
                "employment_lifecycle_state": lifecycle_state,
                "photo_url": photo_url,
                "date_of_birth": _parse_date(bamboo_get_value(rep_row, DOB_FIELD, "dateOfBirth")),
                "hire_date": hire_date,
                # work_pattern/public_holiday_calendar are populated below,
                # after Client Details rows are fetched (they are
                # genuinely per-client-engagement fields - see the
                # CLIENT_WORK_PATTERN_FIELD/CLIENT_PUBLIC_HOLIDAY_FIELD
                # comment above). manager_name/manager_email/
                # manager_bamboo_id are populated below too, via the
                # Reports To two-step resolution - never from this
                # custom-report response, which never carried them
                # correctly (see EMPLOYEE_REPORT_FIELDS's comment).
                "work_pattern": "",
                "public_holiday_calendar": "",
                "manager_bamboo_id": "",
                "manager_employee_number": "",
                "manager_name": "",
                "manager_email": "",
            }
        )

    report.employees_found = len(employee_rows)

    # --- Reports To / Diji BP identity (UAT mapping fix) ------------------
    # supervisorEId is only ever returned by the single-employee endpoint
    # (GET /employees/{id}?fields=supervisorEId) - the bulk directory/
    # jobInfo endpoints only ever return the supervisor's display NAME as
    # free text, never a stable id (docs/integrations/bamboohr/BAMBOO_MAPPING.md). Once we have
    # a supervisor id, resolve it to a name/email via an in-memory index
    # built from the employee population THIS RUN ALREADY FETCHED, rather
    # than a second per-supervisor API call - a supervisor is almost
    # always also an active employee already present in employee_rows.
    # Only a supervisor absent from that index (e.g. inactive/terminated,
    # or otherwise outside this run's active population) triggers one
    # extra live lookup. Bounded concurrency mirrors the legacy sync's own
    # proven pattern (fetch_bamboo_supervisor_eids_bulk) - each distinct
    # id is fetched at most once, a transient failure leaves the field
    # blank (never guesses, never carries over a stale value incorrectly).
    employee_by_id = {row["bamboo_employee_id"]: row for row in employee_rows}

    def _composed_name(row: dict[str, Any]) -> str:
        return row.get("display_name") or f"{row.get('first_name', '')} {row.get('last_name', '')}".strip()

    # Includes every employee this run fetched who has AT LEAST ONE
    # resolvable signal (name, email, or employee number) - a supervisor
    # may still be resolvable from their BambooHR id, Employee Number,
    # and/or name alone, so work_email is no longer required on its own
    # (excluding email-less-but-otherwise-populated rows previously
    # forced an unnecessary live fallback fetch even though the identity
    # was already fully available in this run's own fetched population).
    # An employee id merely present in this run (e.g. only via
    # list_employees, with no custom-report row at all) but with every
    # field genuinely blank is NOT a usable identity - it must still
    # trigger the live fallback fetch exactly like an id absent from the
    # population entirely, never resolve to an empty name/email/number.
    employee_identity_index: dict[str, BambooEmployeeIdentity] = {
        emp_id: BambooEmployeeIdentity(
            bamboo_employee_id=emp_id,
            employee_number=row.get("employee_number", ""),
            display_name=_composed_name(row),
            work_email=row.get("work_email", ""),
        )
        for emp_id, row in employee_by_id.items()
        if row.get("employee_number") or _composed_name(row) or row.get("work_email")
    }

    supervisor_ids: dict[str, str] = {}
    with ThreadPoolExecutor(max_workers=REPORTS_TO_MAX_WORKERS) as pool:
        futures = {
            pool.submit(_safe_fetch_supervisor_eid, client, emp_id): emp_id
            for emp_id in sorted(active_employee_ids)
        }
        for future in as_completed(futures):
            emp_id = futures[future]
            supervisor_id = future.result()
            if supervisor_id:
                supervisor_ids[emp_id] = supervisor_id

    distinct_supervisor_ids = sorted(set(supervisor_ids.values()))
    supervisor_identity_by_id: dict[str, BambooEmployeeIdentity] = {}
    supervisor_ids_needing_live_fetch = [
        sup_id for sup_id in distinct_supervisor_ids if sup_id not in employee_identity_index
    ]
    for sup_id in distinct_supervisor_ids:
        if sup_id in employee_identity_index:
            supervisor_identity_by_id[sup_id] = employee_identity_index[sup_id]
    with ThreadPoolExecutor(max_workers=REPORTS_TO_MAX_WORKERS) as pool:
        futures = {
            pool.submit(_safe_fetch_supervisor_identity, client, sup_id): sup_id
            for sup_id in supervisor_ids_needing_live_fetch
        }
        for future in as_completed(futures):
            sup_id = futures[future]
            identity = future.result()
            if identity:
                supervisor_identity_by_id[sup_id] = identity

    # supervisorEId (manager_bamboo_id) is a raw BambooHR technical id -
    # never copied into manager_employee_number, which comes exclusively
    # from the supervisor's own resolved employeeNumber above.
    for emp_id, supervisor_id in supervisor_ids.items():
        identity = supervisor_identity_by_id.get(supervisor_id)
        if not identity:
            continue
        row = employee_by_id[emp_id]
        row["manager_bamboo_id"] = supervisor_id
        row["manager_employee_number"] = identity.employee_number
        row["manager_name"] = identity.display_name
        row["manager_email"] = identity.work_email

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

    # Fetched concurrently (one GET per active employee - hundreds of
    # sequential round-trips otherwise) but PROCESSED below in the exact
    # same sorted order as before: only the I/O wait is parallelized, not
    # the aggregation logic that follows, which depends on that order for
    # deterministic client/assignment discovery (see the pass-1/pass-2
    # comment above).
    detail_rows_by_employee: dict[str, list[dict]] = {}
    with ThreadPoolExecutor(max_workers=CLIENT_DETAILS_MAX_WORKERS) as pool:
        futures = {
            pool.submit(_safe_fetch_client_details, client, emp_id): emp_id
            for emp_id in sorted(active_employee_ids)
        }
        for future in as_completed(futures):
            emp_id = futures[future]
            detail_rows = future.result()
            if detail_rows is None:
                fetch_failed_ids.add(emp_id)
                report.failed_client_detail_fetches += 1
            else:
                detail_rows_by_employee[emp_id] = detail_rows

    for emp_id in sorted(active_employee_ids):
        if emp_id not in detail_rows_by_employee:
            continue
        detail_rows = detail_rows_by_employee[emp_id]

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
                    "client_details_row_id": row_id or source_key,
                    "start_date": None,
                    # Per-CLIENT-ENGAGEMENT Client Manager identity, read
                    # directly from this same Client Details row (never
                    # from the employee custom report - see
                    # EMPLOYEE_REPORT_FIELDS's comment above). A missing
                    # value is stored as "" (never guessed/defaulted) -
                    # see docs/integrations/bamboohr/BAMBOO_MAPPING.md.
                    "client_manager_name": clean_text(
                        raw.get(CLIENT_MANAGER_NAME_ALIAS) or raw.get(CLIENT_MANAGER_NAME_FIELD)
                    ),
                    "client_manager_email": clean_text(
                        raw.get(CLIENT_MANAGER_EMAIL_ALIAS) or raw.get(CLIENT_MANAGER_EMAIL_FIELD)
                    ),
                    "client_manager_phone": clean_text(
                        raw.get(CLIENT_MANAGER_PHONE_ALIAS) or raw.get(CLIENT_MANAGER_PHONE_FIELD)
                    ),
                    "work_pattern": clean_text(
                        raw.get(CLIENT_WORK_PATTERN_ALIAS) or raw.get(CLIENT_WORK_PATTERN_FIELD)
                    ),
                    "public_holiday_calendar": clean_text(
                        raw.get(CLIENT_PUBLIC_HOLIDAY_ALIAS) or raw.get(CLIENT_PUBLIC_HOLIDAY_FIELD)
                    ),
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

    # Employee-level work_pattern/public_holiday_calendar convenience
    # mirror (see Employee model's own comment) - takes the PRIMARY
    # (first-processed) current Client Details row's values for a
    # multi-client employee, the same "reuse one representative value"
    # simplification the legacy sync used for job title across multiple
    # concurrent clients. The authoritative per-client values remain on
    # each assignment row regardless.
    first_assignment_per_employee: dict[str, dict[str, Any]] = {}
    for a_row in assignment_rows:
        first_assignment_per_employee.setdefault(a_row["employee_bamboo_id"], a_row)
    for emp_id, a_row in first_assignment_per_employee.items():
        emp_row = employee_by_id.get(emp_id)
        if emp_row is None:
            continue
        emp_row["work_pattern"] = a_row.get("work_pattern", "")
        emp_row["public_holiday_calendar"] = a_row.get("public_holiday_calendar", "")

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

    # The leave balance report is keyed by Employee Number, never
    # BambooHR id - resolve employee_number -> bamboo_employee_id only
    # to look up this employee's active status and primary client
    # (internal bookkeeping); the persisted row still carries
    # "employee_number" as its employee-resolution key, per the required
    # flow: employeeNumber -> Employee.employee_number -> Employee.id.
    # A blank or duplicate Employee Number can never resolve here - never
    # falls back to a BambooHR id this report was never keyed by.
    bamboo_id_by_employee_number: dict[str, str] = {}
    duplicate_employee_numbers: set[str] = set()
    for emp_row in employee_rows:
        number = emp_row.get("employee_number")
        if not number:
            continue
        existing_bamboo_id = bamboo_id_by_employee_number.get(number)
        if existing_bamboo_id and existing_bamboo_id != emp_row["bamboo_employee_id"]:
            duplicate_employee_numbers.add(number)
        else:
            bamboo_id_by_employee_number[number] = emp_row["bamboo_employee_id"]
    report.duplicate_employee_numbers = sorted(duplicate_employee_numbers)

    for row in balance_report_rows:
        employee_number = clean_text(bamboo_get_value(row, EMPLOYEE_NUMBER_FIELD, "employeeNumber"))
        emp_id = bamboo_id_by_employee_number.get(employee_number) if employee_number else None
        is_duplicate = employee_number in duplicate_employee_numbers
        unresolved = not employee_number or is_duplicate or emp_id not in active_employee_ids
        if unresolved:
            balance_groups = ((LEAVE_TYPE_BAMBOO_ID, LEAVE_FIELD_GROUP), (TOIL_TYPE_BAMBOO_ID, TOIL_FIELD_GROUP))
            for _type_id, group in balance_groups:
                current_balance = bamboo_get_value(row, f"{group}{_BALANCE_SUFFIXES['current_balance']}")
                if clean_text(current_balance):
                    report.unresolved_leave_balance_employee_numbers += 1
            continue
        for type_id, group in ((LEAVE_TYPE_BAMBOO_ID, LEAVE_FIELD_GROUP), (TOIL_TYPE_BAMBOO_ID, TOIL_FIELD_GROUP)):
            current_balance = bamboo_get_value(row, f"{group}{_BALANCE_SUFFIXES['current_balance']}")
            time_taken = bamboo_get_value(row, f"{group}{_BALANCE_SUFFIXES['time_taken']}")
            if not clean_text(current_balance):
                report.skipped_leave_balance_rows += 1
                continue

            def metric(name: str, _row: dict[str, Any] = row, _group: str = group) -> Any:
                return bamboo_get_value(_row, f"{_group}{_BALANCE_SUFFIXES[name]}")

            leave_balance_rows.append(
                {
                    "employee_number": employee_number,
                    "client_source_key": primary_client_key_by_employee.get(emp_id),
                    "bamboo_type_id": type_id,
                    "as_of_date": as_of,
                    "balance": to_number_or_zero(current_balance),
                    "used_year_to_date": to_number_or_zero(time_taken),
                    "units": leave_type_units_by_id.get(type_id, "hours"),
                    "retrieved_at": datetime.now(UTC),
                    # Authoritative BambooHR accrual metrics, same unit as
                    # "balance"; blank stays None (never a fabricated 0).
                    "time_accrued": to_number_or_none(metric("time_accrued")),
                    "available_balance": to_number_or_none(metric("available_balance")),
                    "time_scheduled": to_number_or_none(metric("time_scheduled")),
                    "adjustments": to_number_or_none(metric("adjustments")),
                    "balance_effective_date": _parse_date(metric("effective_date")),
                }
            )
    report.leave_balances_found = len(leave_balance_rows)

    # --- Leave (time off) requests, current calendar year ---
    # Plus (v2.28.0, CP-03 Team Member Leave Approval) every still-REQUESTED
    # request from today to 31 Dec next year, so a request submitted in
    # December for January leave is never missed. Deduplicated by request
    # id; the current-year rows (and their existing behaviour) win.
    start, end = _year_start_and_end(as_of)
    raw_rows = list(client.get_time_off_requests(start=start, end=end))
    seen_ids = {clean_text(bamboo_get_value(r, "id", "requestId", "bambooRequestId")) for r in raw_rows}
    pending_end = f"{as_of.year + 1}-12-31"
    for row in client.get_time_off_requests(start=as_of.isoformat(), end=pending_end, status="requested"):
        rid = clean_text(bamboo_get_value(row, "id", "requestId", "bambooRequestId"))
        if rid and rid not in seen_ids:
            seen_ids.add(rid)
            raw_rows.append(row)

    leave_request_rows: list[dict[str, Any]] = []
    for row in raw_rows:
        parsed = parse_time_off_row(row)
        emp_id = parsed.employee_bamboo_id
        if not (parsed.request_id and emp_id and parsed.type_id and parsed.start_date and parsed.end_date):
            report.skipped_leave_request_rows += 1
            continue
        if emp_id not in active_employee_ids:
            report.skipped_leave_request_rows += 1
            continue

        leave_request_rows.append(
            {
                "bamboo_request_id": parsed.request_id,
                "employee_bamboo_id": emp_id,
                "client_source_key": primary_client_key_by_employee.get(emp_id),
                "bamboo_type_id": parsed.type_id,
                "status": parsed.status,
                "start_date": parsed.start_date,
                "end_date": parsed.end_date,
                "amount": parsed.amount,
                "units": parsed.units,
                "bamboo_created_at": parsed.created_at,
                "bamboo_updated_at": parsed.updated_at,
                "bamboo_last_changed_by": parsed.last_changed_by or None,
                "approve_action": parsed.approve_action,
                "bypass_action": parsed.bypass_action,
                "request_version": parsed.version,
            }
        )
    report.leave_requests_found = len(leave_request_rows)

    # Active-employees-only platform database
    # (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md): the full population above
    # (employee_rows) is fetched and built in memory for reconciliation,
    # the Reports To identity index, and reporting - but only confirmed-
    # Active rows are ever handed to sync_employees_stage. An explicitly
    # inactive or unknown-status employee is never inserted, and an
    # existing employee is never updated from a non-Active source row -
    # both are reachable only through reconcile_missing_employees_stage +
    # purge_confirmed_inactive_employees_stage (app/services/sync/stages.py),
    # which the orchestrator derives from this now-Active-only
    # employee_rows list ("who is confirmed active this run" - anyone
    # currently Active in the DB but absent from this list, including an
    # explicitly-inactive-but-still-listed employee, is soft-deactivated
    # then purged).
    persistable_ids = active_employee_ids | future_starter_ids
    active_only_employee_rows = [row for row in employee_rows if row["bamboo_employee_id"] in persistable_ids]

    sync_input = SyncInput(
        leave_type_rows=leave_type_rows,
        client_rows=list(client_rows_by_key.values()),
        employee_rows=active_only_employee_rows,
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
