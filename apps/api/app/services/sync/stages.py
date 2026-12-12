"""
Sync stage functions. Each takes already-fetched, normalized rows and
returns a counts dict suitable for SyncRun.step_results. The BambooHR
fetch-and-normalize glue that calls BambooHRClient and shapes its raw
responses into these row dicts is not yet wired end-to-end — see
docs/releases/DELIVERY_STATUS.md. The client (app/integrations/bamboo/client.py),
normalizers (app/integrations/bamboo/normalize.py), safe-resolution rules
(app/integrations/bamboo/upsert_rules.py), and everything below this
docstring are real and independently tested against fixtures.

None of these functions commit — the orchestrator (app/services/sync/
orchestrator.py) owns the transaction so a DRY_RUN can flush (to compute
real counts/ids) and then roll back everything at the end.
"""
import logging
import re
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import true
from sqlalchemy.orm import Session

from app.integrations.bamboo.client_manager_parsing import parse_client_managers
from app.models.client import Client
from app.models.client_manager import ClientManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveType
from app.repositories.client_managers import (
    link_assignment_manager,
    mark_assignment_managers_not_current,
    upsert_client_manager,
)
from app.repositories.clients import load_known_client_names_normalized, upsert_client
from app.repositories.employee_client_assignments import (
    close_stale_assignments_for_employee,
    upsert_employee_client_assignment,
)
from app.repositories.employees import upsert_employee
from app.repositories.leave import upsert_leave_balance_snapshot, upsert_leave_request, upsert_leave_type
from app.services.employee_cleanup import (
    count_unknown_status_employees,
    find_confirmed_inactive_employees_for_purge,
    purge_inactive_employees,
)
from app.services.employee_status import ACTIVE_STATUS_CANONICAL
from app.services.employment_lifecycle import FUTURE_STARTER, INACTIVE, PERSISTABLE_STATES

# If a run would deactivate more than this fraction of the current active
# roster, something is more likely wrong with the BambooHR response (a
# truncated page, an empty/garbage payload) than with the roster itself -
# skip reconciliation entirely rather than mass-deactivating real people.
RECONCILE_GUARD_RATIO = 0.5

logger = logging.getLogger(__name__)


def sync_clients_stage(db: Session, client_rows: list[dict[str, Any]]) -> dict[str, Any]:
    created = updated = duplicate_singletons_prevented = 0
    created_source_keys: list[str] = []
    for row in client_rows:
        client, was_created = upsert_client(db, name=row["name"], source_key=row["source_key"])
        created += int(was_created)
        updated += int(not was_created)
        if was_created:
            created_source_keys.append(row["source_key"])
        elif client.source_key != row["source_key"]:
            # Task 1/8 - the singleton-reuse path in upsert_client() fired:
            # this row's OWN source_key didn't match any existing client,
            # but its resolved classification (dijital_team/
            # internal_bench) already has a live canonical row under a
            # DIFFERENT source_key, which was reused instead of creating
            # a second one. Detected here (not inside upsert_client
            # itself) by comparing the returned row's actual source_key
            # against the one this call asked for, so upsert_client's
            # simple (Client, bool) return shape never has to change for
            # every other caller.
            duplicate_singletons_prevented += 1
    return {
        "created": created,
        "updated": updated,
        "total": len(client_rows),
        "created_source_keys": created_source_keys,
        "duplicate_singletons_prevented": duplicate_singletons_prevented,
    }


def sync_employees_stage(db: Session, employee_rows: list[dict[str, Any]]) -> dict[str, int]:
    """
    Active-employees-only platform database (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md),
    widened by exactly one well-evidenced case (Task 4): the caller
    (app/integrations/bamboo/source.py's build_sync_input) is responsible
    for only ever including confirmed-Active OR confirmed-future-starter
    rows here (employment_lifecycle_state in PERSISTABLE_STATES - see
    app/services/employment_lifecycle.py) - an ordinary non-Active,
    non-future-starter BambooHR employee must never enter platform
    persistence at all, not even temporarily via a create-then-purge
    round trip. This stage still enforces that itself as defense in
    depth (never trusts a caller's filtering alone for something this
    consequential): any row whose employment_lifecycle_state isn't one
    of the two persistable values is skipped entirely - never inserted,
    never used to update an existing row's other fields. An existing
    employee who has genuinely gone inactive (or whose future-starter
    hire lapses/cancels) is handled exclusively through the controlled
    soft-deactivate-then-purge path (reconcile_missing_employees_stage +
    purge_confirmed_inactive_employees_stage below), never through this
    upsert.
    """
    created = updated = skipped_not_active = 0
    future_starters = missing_employee_number = 0
    for row in employee_rows:
        # A row qualifies via either signal - the canonical Active status
        # (the original, unwidened rule - still sufficient on its own,
        # so a caller/test that only sets status never has to know
        # employment_lifecycle_state exists) OR an explicit
        # employment_lifecycle_state of FUTURE_STARTER (Task 4). Neither
        # alone is treated as authoritative over the other; either is
        # enough to admit the row.
        is_persistable = row.get("status") == ACTIVE_STATUS_CANONICAL or (
            row.get("employment_lifecycle_state") in PERSISTABLE_STATES
        )
        if not is_persistable:
            skipped_not_active += 1
            continue
        fields = {k: v for k, v in row.items() if k != "bamboo_employee_id"}
        if row.get("employment_lifecycle_state") == FUTURE_STARTER:
            future_starters += 1
        department = fields.pop("department", None)
        employee, was_created = upsert_employee(db, bamboo_employee_id=row["bamboo_employee_id"], **fields)
        # v2.28.0 (CP-02): Department is written explicitly - including a
        # blank value - so moving an employee OUT of a Back of House
        # department takes effect on the next sync (the generic upsert
        # never overwrites with a blank). None = source row unavailable:
        # leave the stored value untouched.
        if department is not None and employee.department != department:
            employee.department = department
        created += int(was_created)
        updated += int(not was_created)
        if not employee.employee_number:
            missing_employee_number += 1

    # One cheap aggregate query (no per-row queries): count employees with
    # a nonblank manager_employee_number that doesn't match any existing
    # employee's employee_number. db.flush() first so this transaction's
    # own inserts/updates from the loop above are visible to the query -
    # this codebase's sessions use autoflush=False (app/core/db.py).
    db.flush()
    manager_number_unresolved = (
        db.query(Employee)
        .filter(Employee.manager_employee_number != "")
        .filter(
            ~Employee.manager_employee_number.in_(
                db.query(Employee.employee_number).filter(Employee.employee_number != "")
            )
        )
        .count()
    )
    return {
        "created": created,
        "updated": updated,
        "total": len(employee_rows),
        "skipped_not_active": skipped_not_active,
        "future_starters": future_starters,
        "missing_employee_number": missing_employee_number,
        "manager_number_unresolved": manager_number_unresolved,
    }


def reconcile_missing_employees_stage(
    db: Session,
    *,
    seen_bamboo_ids: set[str],
    pagination_confirmed: bool,
    as_of: date | None = None,
) -> dict[str, Any]:
    """
    Soft-deactivates any employee the DB currently marks Active whose
    bamboo_employee_id is absent from seen_bamboo_ids - which, since the
    active-employees-only correction (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md),
    the orchestrator derives from confirmed-Active rows only. This
    therefore now uniformly covers BOTH an employee genuinely removed
    from BambooHR entirely AND one BambooHR still lists but reports
    Inactive/Terminated - neither case is ever "handled by the normal
    upsert in sync_employees_stage" any more, since that stage now
    hard-skips any non-Active row rather than upserting it. This
    function itself never hard-deletes - employees has dependent FK
    tables
    (leave_requests, leave_balance_snapshots, employee_client_assignments,
    manager_employee_assignments) with no
    ondelete=CASCADE, so a delete needs the ordered cleanup in
    app/services/employee_cleanup.py, not an ad-hoc one here.

    That physical deletion is NOT skipped forever, though: the platform
    database is active-employees-only (docs/integrations/bamboohr/BAMBOOHR_ACTIVE_EMPLOYEES_ONLY.md
    supersedes an earlier "retain inactive employees for history"
    assumption - BambooHR itself remains the system of record for
    history). purge_confirmed_inactive_employees_stage below runs in the
    same orchestrator call, immediately after this stage, and physically
    removes every employee this stage (or the ordinary status upsert)
    just marked Inactive/Terminated, provided the run has a resolvable
    actor for the mandatory AuditEvent FK.

    Only runs when pagination_confirmed is True - the caller must only
    pass True when every expected BambooHR /employees page was actually
    fetched this run (build_sync_input raises rather than returning a
    partial employee_rows list on any page failure, so a SyncInput that
    reached here at all already proves full pagination completed - tests
    that want to simulate a partial/incomplete run pass False directly).
    Also guarded against a suspiciously empty or small `seen_bamboo_ids`
    (RECONCILE_GUARD_RATIO) so a bad/truncated API response can never mass
    -deactivate the roster.
    """
    as_of = as_of or datetime.now(UTC).date()

    if not pagination_confirmed:
        return {
            "status": "skipped_partial_pagination",
            "active_before": None,
            "active_after": None,
            "inactive_marked": 0,
        }

    # Task 4: a confirmed future starter (employment_lifecycle_state ==
    # FUTURE_STARTER) is persistence-eligible alongside a genuinely
    # Active employee, and must be reconciled the exact same way if their
    # hire is cancelled/lapses or they're no longer reported by this
    # run's BambooHR fetch at all - otherwise they'd persist forever with
    # no path back to INACTIVE/purge. seen_bamboo_ids (passed by the
    # orchestrator) already reflects both eligible states this run.
    currently_active = (
        db.query(Employee)
        .filter(
            (Employee.status == ACTIVE_STATUS_CANONICAL) | (Employee.employment_lifecycle_state == FUTURE_STARTER)
        )
        .all()
    )
    active_before = len(currently_active)

    if not seen_bamboo_ids:
        return {
            "status": "skipped_guard_triggered",
            "reason": "this run's employee fetch reported zero employees",
            "active_before": active_before,
            "active_after": active_before,
            "inactive_marked": 0,
        }

    to_deactivate = [e for e in currently_active if e.bamboo_employee_id not in seen_bamboo_ids]

    if active_before > 0 and (len(to_deactivate) / active_before) > RECONCILE_GUARD_RATIO:
        return {
            "status": "skipped_guard_triggered",
            "reason": (
                f"would deactivate {len(to_deactivate)} of {active_before} active employees "
                f"({len(to_deactivate) / active_before:.0%}), over the "
                f"{RECONCILE_GUARD_RATIO:.0%} safety threshold"
            ),
            "active_before": active_before,
            "active_after": active_before,
            "inactive_marked": 0,
        }

    for employee in to_deactivate:
        employee.status = "Inactive"
        employee.employment_lifecycle_state = INACTIVE
        close_stale_assignments_for_employee(db, employee_id=employee.id, keep_source_keys=set(), as_of=as_of)

    if to_deactivate:
        db.flush()

    return {
        "status": "applied",
        "active_before": active_before,
        "active_after": active_before - len(to_deactivate),
        "inactive_marked": len(to_deactivate),
    }


def purge_confirmed_inactive_employees_stage(
    db: Session,
    *,
    reconciliation_status: str,
    physical_purge_enabled: bool,
    actor_user_id: uuid.UUID | None,
) -> dict[str, Any]:
    """
    Physically deletes every confirmed-inactive (Inactive/Terminated -
    never Unknown/blank) employee projection and its dependents, in the
    same transaction as the rest of this sync run. This is the real,
    default production behavior of a verified-complete sync (UAT
    remediation round 2) - not an optional flag left permanently off.

    Only runs when the roster reconciliation above actually applied
    (reconciliation_status == "applied") - that step is what validates
    the incoming active roster (pagination-complete, non-empty, within
    the shrink-ratio guard). Purging itself never shrinks the active
    count (it only ever touches already-inactive rows), so it is
    deliberately NOT re-validated against that same guard - it piggybacks
    on the roster validation already having passed this run.

    physical_purge_enabled is the Settings.sync_physical_purge_enabled
    operational off-switch (checked by the caller, passed in here rather
    than importing Settings directly, keeping this module settings-free
    like every other stage). actor_user_id is required for the audit
    trail (AuditEvent.actor_user_id is a mandatory FK) - if the caller
    has no real actor to attribute this to (e.g. a script run with no
    resolvable admin/system user), purge is skipped rather than guessing.
    """
    unknown_status_count = count_unknown_status_employees(db)

    if not physical_purge_enabled:
        return {"status": "skipped_disabled_by_config", "purged": 0, "unknown_status_count": unknown_status_count}
    if reconciliation_status != "applied":
        return {
            "status": "skipped_reconciliation_not_applied",
            "reason": f"reconciliation status was '{reconciliation_status}', not 'applied'",
            "purged": 0,
            "unknown_status_count": unknown_status_count,
        }
    if actor_user_id is None:
        return {"status": "skipped_no_actor", "purged": 0, "unknown_status_count": unknown_status_count}

    targets = find_confirmed_inactive_employees_for_purge(db)
    if not targets:
        return {"status": "applied", "purged": 0, "unknown_status_count": unknown_status_count}

    report = purge_inactive_employees(db, employees=targets, actor_user_id=actor_user_id)
    return {
        "status": "applied",
        "purged": report.employees_purged,
        "leave_requests_removed": report.leave_requests_removed,
        "leave_balance_snapshots_removed": report.leave_balance_snapshots_removed,
        "manager_employee_assignments_removed": report.manager_employee_assignments_removed,
        "employee_client_assignments_removed": report.employee_client_assignments_removed,
        "unknown_status_count": unknown_status_count,
    }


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

    created = updated = closed = deduped = 0
    client_managers_from_multi_value_fields = 0
    ambiguous_manager_source_rows = 0
    rows_by_employee: dict[str, list[dict[str, Any]]] = {}
    for row in assignment_rows:
        rows_by_employee.setdefault(row["employee_bamboo_id"], []).append(row)

    employee_ids_seen: set[str] = active_employee_bamboo_ids or (set(rows_by_employee) | fetch_failed)

    # Task 3 reconciliation: which ClientManager rows were actually
    # reaffirmed this run, and for which clients is this run's manager
    # data reliable enough to trust a "no longer seen" signal (a client
    # is only eligible for manager deactivation if at least one of its
    # employees' Client Details fetch succeeded this run - mirrors the
    # existing fetch-failure guard used for assignment closing above).
    all_seen_manager_ids: set[uuid.UUID] = set()
    clients_with_reliable_manager_data: set[uuid.UUID] = set()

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
            if employee_bamboo_id not in fetch_failed:
                clients_with_reliable_manager_data.add(client.id)
            # These stay read from the sync row dict (built in
            # app/integrations/bamboo/source.py from the raw BambooHR
            # Client Details row) purely to feed the NORMALIZED Client
            # Manager relationship below - EmployeeClientAssignment
            # itself no longer stores them (schema cleanup). Each field
            # can carry MORE THAN ONE manager (comma/semicolon/&/newline-
            # separated) - see app/integrations/bamboo/client_manager_parsing.py
            # for the full pairing rule.
            manager_name = row.get("client_manager_name", "")
            manager_email = row.get("client_manager_email", "")
            manager_phone = row.get("client_manager_phone", "")
            assignment, was_created = upsert_employee_client_assignment(
                db,
                employee_id=employee.id,
                client_id=client.id,
                source_key=row["source_key"],
                start_date=row.get("start_date"),
                work_pattern=row.get("work_pattern", ""),
                public_holiday_calendar=row.get("public_holiday_calendar", ""),
            )
            created += int(was_created)
            updated += int(not was_created)

            # Normalized Client Manager relationship(s) (correction pass -
            # see docs/integrations/bamboohr/BAMBOOHR_CLIENT_STATUS_AND_MANAGERS.md). Only
            # created when this row actually carries a manager name/email/
            # phone value - a row with none of the three never produces a
            # ClientManager/junction row (never guessed/fabricated). A
            # single row can legitimately produce MORE THAN ONE manager
            # (multi-value fields) - every resolved manager is linked to
            # this same assignment.
            parsed = parse_client_managers(manager_name, manager_email, manager_phone)
            if len(parsed.managers) > 1:
                client_managers_from_multi_value_fields += len(parsed.managers)
            if parsed.ambiguous_values:
                ambiguous_manager_source_rows += 1

            manager_ids: set[uuid.UUID] = set()
            for entry in parsed.managers:
                manager = upsert_client_manager(
                    db,
                    client_id=client.id,
                    manager_name=entry["name"],
                    manager_email=entry["email"],
                    manager_phone=entry["phone"],
                    source="BAMBOO_HR",
                    client_details_row_id=row.get("client_details_row_id", row["source_key"]),
                )
                manager_ids.add(manager.id)
                all_seen_manager_ids.add(manager.id)
                link_assignment_manager(
                    db,
                    employee_client_assignment_id=assignment.id,
                    client_manager_id=manager.id,
                    source="BAMBOO_HR",
                )

            if manager_ids:
                mark_assignment_managers_not_current(
                    db, employee_client_assignment_id=assignment.id, keep_client_manager_ids=manager_ids
                )
            else:
                mark_assignment_managers_not_current(
                    db, employee_client_assignment_id=assignment.id, keep_client_manager_ids=set()
                )

        if employee_bamboo_id not in fetch_failed:
            closed += close_stale_assignments_for_employee(
                db, employee_id=employee.id, keep_source_keys=keep_source_keys, as_of=as_of
            )
            deduped += _dedupe_current_assignments_by_client(db, employee_id=employee.id, as_of=as_of)

    manager_ids_deactivated = _reconcile_stale_client_managers(
        db, reliable_client_ids=clients_with_reliable_manager_data, seen_manager_ids=all_seen_manager_ids
    )

    # Task 8 reconciliation visibility - a genuine multi-client employee
    # is one whose Bamboo Client Details rows resolved to more than one
    # DISTINCT client this run (never just "more than one row" - two rows
    # for the same client are the dedup case above, not a multi-client
    # employee).
    multi_client_employees = sum(
        1
        for rows in rows_by_employee.values()
        if len({row["client_source_key"] for row in rows}) > 1
    )

    return {
        "created": created,
        "updated": updated,
        "closed": closed,
        "deduped_same_client_duplicates": deduped,
        "multi_client_employees": multi_client_employees,
        "client_managers_from_multi_value_fields": client_managers_from_multi_value_fields,
        "ambiguous_manager_source_rows": ambiguous_manager_source_rows,
        "manager_ids_deactivated": manager_ids_deactivated,
    }


def _reconcile_stale_client_managers(
    db: Session, *, reliable_client_ids: set[uuid.UUID], seen_manager_ids: set[uuid.UUID]
) -> int:
    """
    Task 3 requirement: "If a manager disappears from the authoritative
    client source, reconcile the stale row according to the repository's
    existing safe reconciliation pattern" - mirrors
    sync_client_active_status_stage's own is_active flip (never a
    physical delete, preserving history/audit trail).

    Scoped to reliable_client_ids only - a client whose Client Details
    fetch failed for every one of its employees this run contributes no
    reliable "still current" evidence either way, so its managers are
    left exactly as-is rather than risking a false deactivation from
    incomplete data (the same fail-safe reasoning as the assignment/
    Client active-status reconciliation elsewhere in this file).
    """
    if not reliable_client_ids:
        return 0

    stale = (
        db.query(ClientManager)
        .filter(
            ClientManager.client_id.in_(reliable_client_ids),
            ClientManager.is_active == true(),
            ~ClientManager.id.in_(seen_manager_ids) if seen_manager_ids else True,
        )
        .all()
    )
    for manager in stale:
        manager.is_active = False
    if stale:
        db.flush()
    return len(stale)


_SOURCE_KEY_ROW_ID_RE = re.compile(r"(\d+)$")


def _dedupe_current_assignments_by_client(db: Session, *, employee_id: uuid.UUID, as_of: date) -> int:
    """
    Same employee + same client + more than one CURRENT assignment is
    never a legitimate state (confirmed real occurrence - BambooHR itself
    can carry two separate Client Details rows for the identical
    employee/client engagement, e.g. a superseded rate/date-range entry
    left CURRENT rather than closed at the source). Same employee +
    DIFFERENT clients is untouched here - that is the legitimate
    multi-client case and must never be deduplicated.

    Deterministic tie-break (never arbitrary/DB-order-dependent): keep
    the assignment whose source_key carries the highest trailing numeric
    Client Details row id (BambooHR ids are assigned incrementally, so a
    higher id is the more recently created source row); if a source_key
    doesn't end in a parseable number, its row is never preferred over
    one that does. The remaining row(s) are closed (never deleted) so
    every prior assignment stays in history/reporting.
    """

    def _sort_key(a: EmployeeClientAssignment) -> tuple[int, str]:
        match = _SOURCE_KEY_ROW_ID_RE.search(a.source_key or "")
        return (int(match.group(1)) if match else -1, a.source_key or "")

    current = (
        db.query(EmployeeClientAssignment)
        .filter(EmployeeClientAssignment.employee_id == employee_id, EmployeeClientAssignment.status == "CURRENT")
        .all()
    )
    by_client: dict[uuid.UUID, list[EmployeeClientAssignment]] = {}
    for assignment in current:
        by_client.setdefault(assignment.client_id, []).append(assignment)

    closed = 0
    for group in by_client.values():
        if len(group) <= 1:
            continue
        group.sort(key=_sort_key, reverse=True)
        for stale in group[1:]:
            stale.status = "CLOSED"
            stale.end_date = as_of
            closed += 1
    if closed:
        db.flush()
    return closed


def sync_client_active_status_stage(
    db: Session,
    *,
    newly_created_client_source_keys: set[str] | None = None,
    fetch_failed_employee_bamboo_ids: set[str] | None = None,
) -> dict[str, Any]:
    """
    Derives Client.is_active (UAT correction - see
    docs/integrations/bamboohr/BAMBOOHR_CLIENT_STATUS_AND_MANAGERS.md). BambooHR has no direct
    client-status field (confirmed - legacy's Dataverse ds_status is
    write-only-active, and its only "inactive" mechanism is a disabled-
    by-default physical delete this project deliberately does not
    replicate). The rule, stated by the business owner: a client is
    active when at least one ACTIVE employee has a CURRENT Client Details
    assignment to it. A client is never physically deleted here - only
    is_active flips, so history/reporting is always preserved.

    Safety: if any employee's Client Details fetch failed this run
    (fetch_failed_employee_bamboo_ids non-empty), that employee's
    assignments may be incomplete/stale for reasons unrelated to the
    client itself, so DEACTIVATION is suppressed entirely this run - a
    partial/failed sync must never falsely mark a client inactive.
    Activation/reactivation is always safe to apply (it only ever adds
    evidence, never removes it) and is never suppressed.
    """
    qualifying_client_ids = {
        row[0]
        for row in db.query(EmployeeClientAssignment.client_id)
        .join(Employee, EmployeeClientAssignment.employee_id == Employee.id)
        .filter(
            EmployeeClientAssignment.status == "CURRENT",
            Employee.status == ACTIVE_STATUS_CANONICAL,
        )
        .distinct()
        .all()
    }

    created_keys = newly_created_client_source_keys or set()
    run_was_complete = not (fetch_failed_employee_bamboo_ids or set())

    active = newly_discovered = reactivated = newly_inactive = unchanged = unresolved = 0

    for client in db.query(Client).all():
        qualifies = client.id in qualifying_client_ids

        if qualifies:
            if client.source_key in created_keys:
                newly_discovered += 1
            elif not client.is_active:
                reactivated += 1
            else:
                unchanged += 1
            client.is_active = True
            active += 1
        elif not client.is_active:
            unchanged += 1
        elif run_was_complete:
            client.is_active = False
            newly_inactive += 1
        else:
            # Would deactivate, but this run's employee data is
            # incomplete (a fetch failure elsewhere) - leave the client
            # exactly as-is and flag it for a future complete run rather
            # than guessing.
            unresolved += 1

    db.flush()

    return {
        "status": "applied" if run_was_complete else "applied_deactivation_suppressed",
        "active": active,
        "newly_discovered": newly_discovered,
        "reactivated": reactivated,
        "newly_inactive": newly_inactive,
        "unchanged": unchanged,
        "unresolved": unresolved,
    }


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
    """
    Resolves each row by Employee Number (BambooHR "employeeNumber" -
    the leave balance/parity custom report's own key, docs/integrations/bamboohr/BAMBOO_MAPPING.md),
    never by bamboo_employee_id and never falling back to it. A blank
    employee_number, or one that doesn't resolve to exactly one Employee
    row (zero matches, or - defensively - more than one, though
    build_sync_input already de-duplicates upstream), is reported as
    unresolved and the row is skipped rather than guessed.
    """
    created = updated = skipped = unresolved_employee_number = 0
    for row in balance_rows:
        employee_number = row.get("employee_number", "")
        employee = None
        if employee_number:
            matches = db.query(Employee).filter(Employee.employee_number == employee_number).all()
            if len(matches) == 1:
                employee = matches[0]
        if not employee:
            unresolved_employee_number += 1
            continue

        leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == row["bamboo_type_id"]).first()
        if not leave_type:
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
            time_accrued=row.get("time_accrued"),
            available_balance=row.get("available_balance"),
            time_scheduled=row.get("time_scheduled"),
            adjustments=row.get("adjustments"),
            balance_effective_date=row.get("balance_effective_date"),
        )
        created += int(was_created)
        updated += int(not was_created)
    return {
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "unresolved_employee_number": unresolved_employee_number,
    }


def sync_leave_requests_stage(db: Session, request_rows: list[dict[str, Any]]) -> dict[str, int]:
    created = updated = skipped = unresolved_bamboo_id = 0
    for row in request_rows:
        employee = db.query(Employee).filter(Employee.bamboo_employee_id == row["employee_bamboo_id"]).first()
        leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == row["bamboo_type_id"]).first()
        if not employee:
            unresolved_bamboo_id += 1
            skipped += 1
            continue
        if not leave_type:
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
            bamboo_created_at=row.get("bamboo_created_at"),
            bamboo_updated_at=row.get("bamboo_updated_at"),
            bamboo_last_changed_by=row.get("bamboo_last_changed_by"),
            approve_action=row.get("approve_action"),
            bypass_action=row.get("bypass_action"),
            request_version=row.get("request_version"),
        )
        created += int(was_created)
        updated += int(not was_created)
    return {
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "unresolved_bamboo_id": unresolved_bamboo_id,
    }


def leave_approval_stage(db: Session, *, actor_user_id: uuid.UUID | None) -> dict[str, Any]:
    """v2.28.0 Team Member Leave Approval post-sync step (LIVE mode only, runs
    right after sync_leave_requests_stage): settles open portal decisions from
    the just-synced BambooHR status (attribution only ever from the ledger),
    obsoletes notifications for changed/handled requests and, when
    LEAVE_APPROVAL_NOTIFICATIONS_ENABLED, queues new ones; v2.31.0 also
    creates/resolves in-app notifications. Flushes only."""
    from app.core.config import get_settings
    from app.services.leave_approval import reconcile_open_decisions
    from app.services.leave_approval_provenance import observe_synced_decisions
    from app.services.notifications.leave_approval_inbox import sync_leave_approval_inbox
    from app.services.notifications.leave_approval_notifications import queue_leave_approval_notifications

    # Isolated in a savepoint: a failure here must never roll back the
    # employee/leave data this sync run has already written.
    try:
        with db.begin_nested():
            decisions = reconcile_open_decisions(db)
            notifications = queue_leave_approval_notifications(db, get_settings(), actor_user_id=actor_user_id)
    except Exception as exc:
        logger.exception("leave_approval sync stage failed")
        return {"status": "error", "error": type(exc).__name__}
    # v2.29.0: externally observed decisions (origin + idempotent audit) in
    # their own savepoint - a failure never undoes the step above.
    try:
        with db.begin_nested():
            observed = observe_synced_decisions(db, get_settings(), actor_user_id=actor_user_id)
    except Exception as exc:  # noqa: BLE001
        observed = {"status": "error", "error": type(exc).__name__}
    # v2.31.0 in-app notifications (LEAVE_APPROVAL_UI_ENABLED only, independent
    # of the email flag) - runs after the observation above so a native
    # BambooHR decision resolves items in the same run. Own savepoint.
    try:
        with db.begin_nested():
            inbox = sync_leave_approval_inbox(db, get_settings()).as_dict()
    except Exception as exc:  # noqa: BLE001
        inbox = {"status": "error", "error": type(exc).__name__}
    return {
        "status": "ok",
        "decisions": decisions,
        "notifications": notifications.as_dict(),
        "observed": observed,
        "inbox": inbox,
    }


def reconcile_derived_access_stage(
    db: Session, *, actor_user_id: uuid.UUID | None, dry_run: bool, correlation_id: str
) -> dict[str, Any]:
    """
    Full derived-access reconciliation - the authoritative pass. Runs LAST
    (after employees, employee-client assignments and the client_managers
    junction have all been synced this run) so it sees the complete
    current picture. Never creates CLIENT_WIDE derived access; never
    expands a Business Partner to a whole client; respects active
    suppressions; soft-revokes (never deletes) relationships no longer
    observed. Nothing here commits - the orchestrator owns the
    transaction, and a DRY_RUN still produces a real proposed-change
    report before the whole thing rolls back.
    """
    from app.services.derived_access import reconcile_all

    result = reconcile_all(
        db, actor_user_id=actor_user_id, dry_run=dry_run, correlation_id=correlation_id
    )
    return result.as_step_result(dry_run=dry_run)


__all__ = [
    "leave_approval_stage",
    "load_known_client_names_normalized",
    "purge_confirmed_inactive_employees_stage",
    "reconcile_derived_access_stage",
    "reconcile_missing_employees_stage",
    "sync_client_active_status_stage",
    "sync_clients_stage",
    "sync_employee_client_assignments_stage",
    "sync_employees_stage",
    "sync_leave_balances_stage",
    "sync_leave_requests_stage",
    "sync_leave_types_stage",
]
