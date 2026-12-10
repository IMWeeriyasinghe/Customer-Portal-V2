"""
Portal Administration - Data Explorer (read-only).

A Portal-Admin-only, GET-only diagnostic/support surface for browsing raw
platform tables. Enforcement is entirely server-side
(require_permission("data_explorer.view") - held only by the
portal_administrator role / the legacy is_portal_admin shim, never delegated
- see app/api/deps.py) so this is never merely hidden behind a frontend
route guard.

Table access is governed by an explicit ALLOWLIST below: the only valid
`table_key` values are its keys, each mapped to a specific SQLAlchemy model
AND a hand-picked, explicit list of exposed columns. There is deliberately
no code path that accepts an arbitrary table/model name and resolves it via
getattr/globals/dynamic reflection - an unlisted key is rejected (404)
before any query is built. Every exposed column has been checked against
its model definition; none of the models in this codebase carry a
password/token/secret/connection-string field (see app/models/user.py -
identity is Entra-object-id based, not password-based), so no column-level
redaction is needed here, only deliberate selection.

employee_bp_assignments / EmployeeBPAssignment is intentionally NOT
allowlisted here - that table is being removed entirely in a separate,
concurrent change; adding it to this read-only explorer now would just be
more surface to delete later.
"""
import uuid
from dataclasses import dataclass

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.api.deps import require_permission
from app.core.db import get_db
from app.models.assignment import ManagerEmployeeAssignment, UserClientAssignment
from app.models.client import Client
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest, LeaveType
from app.models.user import User
from app.schemas.data_explorer import (
    DataExplorerColumnOut,
    DataExplorerRowsOut,
    DataExplorerTableOut,
    DataExplorerTablesOut,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/admin/data-explorer", tags=["admin", "data-explorer"])

DEFAULT_PAGE_SIZE = 25
MAX_PAGE_SIZE = 200


@dataclass(frozen=True)
class ColumnSpec:
    key: str
    label: str
    # Internal UUID primary/foreign key - diagnostic only, never a business
    # identifier (see module docstring).
    diagnostic: bool = False


@dataclass(frozen=True)
class TableSpec:
    model: type
    label: str
    columns: tuple[ColumnSpec, ...]
    # Case-insensitive "contains" search is applied only across these
    # (string) columns - deliberately not every column, and never a
    # UUID/date/numeric one.
    search_columns: tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# The allowlist. This is the ONLY place table access is granted - a
# table_key not present here is always rejected (404), and a column not
# listed on a TableSpec is never returned even if the underlying model has
# it (e.g. EmployeeClientAssignment.employee_client_assignment_id-style
# internal columns are selected deliberately below, not enumerated via
# reflection).
# ---------------------------------------------------------------------------
ALLOWLIST: dict[str, TableSpec] = {
    "employees": TableSpec(
        model=Employee,
        label="Employees",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("bamboo_employee_id", "BambooHR ID"),
            ColumnSpec("employee_number", "Employee Number"),
            ColumnSpec("first_name", "First Name"),
            ColumnSpec("last_name", "Last Name"),
            ColumnSpec("preferred_name", "Preferred Name"),
            ColumnSpec("display_name", "Display Name"),
            ColumnSpec("work_email", "Work Email"),
            ColumnSpec("mobile_phone", "Mobile Phone"),
            ColumnSpec("job_title", "Job Title"),
            ColumnSpec("status", "Status"),
            ColumnSpec("photo_url", "Photo URL"),
            ColumnSpec("date_of_birth", "Date of Birth"),
            ColumnSpec("hire_date", "Hire Date"),
            ColumnSpec("work_pattern", "Work Pattern"),
            ColumnSpec("public_holiday_calendar", "Public Holiday Calendar"),
            ColumnSpec("manager_bamboo_id", "Manager BambooHR ID"),
            ColumnSpec("manager_employee_number", "Manager Employee Number"),
            ColumnSpec("manager_name", "Manager Name"),
            ColumnSpec("manager_email", "Manager Email"),
            ColumnSpec("employment_lifecycle_state", "Employment Lifecycle State"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=(
            "display_name", "first_name", "last_name", "preferred_name", "work_email", "job_title",
            "employee_number", "bamboo_employee_id",
        ),
    ),
    "clients": TableSpec(
        model=Client,
        label="Clients",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("name", "Name"),
            ColumnSpec("name_normalized", "Name (Normalized)"),
            ColumnSpec("source_key", "Source Key"),
            ColumnSpec("is_active", "Active"),
            ColumnSpec("classification", "Classification"),
            ColumnSpec("is_internal_bench", "Internal Bench"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("name", "name_normalized", "source_key"),
    ),
    "client_managers": TableSpec(
        model=ClientManager,
        label="Client Managers",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("client_id", "Client (Internal ID)", diagnostic=True),
            ColumnSpec("manager_name", "Manager Name"),
            ColumnSpec("manager_email", "Manager Email"),
            ColumnSpec("manager_email_normalized", "Manager Email (Normalized)"),
            ColumnSpec("manager_phone", "Manager Phone"),
            ColumnSpec("source", "Source"),
            ColumnSpec("source_key", "Source Key"),
            ColumnSpec("is_active", "Active"),
            ColumnSpec("first_seen_at", "First Seen At"),
            ColumnSpec("last_seen_at", "Last Seen At"),
            ColumnSpec("last_synced_at", "Last Synced At"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("manager_name", "manager_email", "manager_phone", "source_key"),
    ),
    "employee_client_assignments": TableSpec(
        model=EmployeeClientAssignment,
        label="Employee <-> Client Assignments",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("employee_id", "Employee (Internal ID)", diagnostic=True),
            ColumnSpec("client_id", "Client (Internal ID)", diagnostic=True),
            ColumnSpec("source_key", "Source Key"),
            ColumnSpec("status", "Status"),
            ColumnSpec("start_date", "Start Date"),
            ColumnSpec("end_date", "End Date"),
            ColumnSpec("work_pattern", "Work Pattern"),
            ColumnSpec("public_holiday_calendar", "Public Holiday Calendar"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("source_key", "status", "work_pattern"),
    ),
    "employee_client_assignment_managers": TableSpec(
        model=EmployeeClientAssignmentManager,
        label="Employee-Client Assignment <-> Client Manager Links",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec(
                "employee_client_assignment_id", "Employee-Client Assignment (Internal ID)", diagnostic=True
            ),
            ColumnSpec("client_manager_id", "Client Manager (Internal ID)", diagnostic=True),
            ColumnSpec("source", "Source"),
            ColumnSpec("source_key", "Source Key"),
            ColumnSpec("is_current", "Current"),
            ColumnSpec("first_seen_at", "First Seen At"),
            ColumnSpec("last_seen_at", "Last Seen At"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("source_key", "source"),
    ),
    "user_client_assignments": TableSpec(
        model=UserClientAssignment,
        label="User <-> Client Assignments",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("user_id", "User (Internal ID)", diagnostic=True),
            ColumnSpec("client_id", "Client (Internal ID)", diagnostic=True),
            ColumnSpec("assignment_type", "Assignment Type"),
            ColumnSpec("manager_scope", "Manager Scope"),
            ColumnSpec("status", "Status"),
            ColumnSpec("granted_by_user_id", "Granted By (Internal ID)", diagnostic=True),
            ColumnSpec("revoked_by_user_id", "Revoked By (Internal ID)", diagnostic=True),
            ColumnSpec("revoked_at", "Revoked At"),
            ColumnSpec("source", "Source"),
            ColumnSpec("effective_start", "Effective Start"),
            ColumnSpec("effective_end", "Effective End"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("assignment_type", "manager_scope", "status", "source"),
    ),
    "manager_employee_assignments": TableSpec(
        model=ManagerEmployeeAssignment,
        label="Manager <-> Employee Assignments (Team Members)",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("user_client_assignment_id", "User-Client Assignment (Internal ID)", diagnostic=True),
            ColumnSpec("employee_id", "Employee (Internal ID)", diagnostic=True),
            ColumnSpec("status", "Status"),
            ColumnSpec("revoked_at", "Revoked At"),
            ColumnSpec("source", "Source"),
            ColumnSpec("effective_start", "Effective Start"),
            ColumnSpec("effective_end", "Effective End"),
            ColumnSpec("granted_by_user_id", "Granted By (Internal ID)", diagnostic=True),
            ColumnSpec("revoked_by_user_id", "Revoked By (Internal ID)", diagnostic=True),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("status", "source"),
    ),
    "leave_types": TableSpec(
        model=LeaveType,
        label="Leave Types",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("bamboo_type_id", "BambooHR ID"),
            ColumnSpec("name", "Name"),
            ColumnSpec("units", "Units"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("name", "bamboo_type_id"),
    ),
    "leave_balances": TableSpec(
        model=LeaveBalanceSnapshot,
        label="Leave Balances",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("employee_id", "Employee (Internal ID)", diagnostic=True),
            ColumnSpec("client_id", "Client (Internal ID)", diagnostic=True),
            ColumnSpec("leave_type_id", "Leave Type (Internal ID)", diagnostic=True),
            ColumnSpec("as_of_date", "As Of Date"),
            ColumnSpec("balance", "Balance"),
            ColumnSpec("used_year_to_date", "Used Year to Date"),
            ColumnSpec("units", "Units"),
            ColumnSpec("retrieved_at", "Retrieved At"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("units",),
    ),
    "leave_requests": TableSpec(
        model=LeaveRequest,
        label="Leave Requests",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("employee_id", "Employee (Internal ID)", diagnostic=True),
            ColumnSpec("client_id", "Client (Internal ID)", diagnostic=True),
            ColumnSpec("leave_type_id", "Leave Type (Internal ID)", diagnostic=True),
            ColumnSpec("bamboo_request_id", "BambooHR ID"),
            ColumnSpec("status", "Status"),
            ColumnSpec("start_date", "Start Date"),
            ColumnSpec("end_date", "End Date"),
            ColumnSpec("amount", "Amount"),
            ColumnSpec("units", "Units"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("bamboo_request_id", "status", "units"),
    ),
    "users": TableSpec(
        model=User,
        label="Portal Users",
        columns=(
            ColumnSpec("id", "Internal ID", diagnostic=True),
            ColumnSpec("entra_object_id", "Entra Object ID"),
            ColumnSpec("email", "Email"),
            ColumnSpec("email_normalized", "Email (Normalized)"),
            ColumnSpec("display_name", "Display Name"),
            ColumnSpec("is_portal_admin", "Portal Admin"),
            ColumnSpec("is_active", "Active"),
            ColumnSpec("created_at", "Created At"),
            ColumnSpec("updated_at", "Updated At"),
        ),
        search_columns=("email", "display_name"),
    ),
}


@router.get("/tables", response_model=DataExplorerTablesOut)
def list_data_explorer_tables(
    admin: User = Depends(require_permission("data_explorer.view")),
) -> DataExplorerTablesOut:
    """Lists the allowlisted tables available to browse. No row data here, so not audit-logged."""
    return DataExplorerTablesOut(
        tables=[DataExplorerTableOut(key=key, label=spec.label) for key, spec in ALLOWLIST.items()]
    )


@router.get("/{table_key}", response_model=DataExplorerRowsOut)
def get_data_explorer_rows(
    table_key: str,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    q: str | None = Query(default=None, description="Case-insensitive contains search, applied where supported"),
    sort: str | None = Query(default=None, description="Column key to sort by (allowlisted per table)"),
    dir: str = Query(default="asc", pattern="^(asc|desc)$"),
    export: bool = Query(default=False, description="Set when the caller is exporting this view to a file"),
    admin: User = Depends(require_permission("data_explorer.view")),
    db: Session = Depends(get_db),
) -> DataExplorerRowsOut:
    """
    Read-only page of rows for one allowlisted table. table_key must be one
    of the ALLOWLIST keys above (see GET /tables) - anything else is a 404,
    never a dynamic lookup. Records one audit_events row per call
    (data_explorer.view, or data_explorer.export when the caller passes
    export=true) via the same record_audit_event() helper every other admin
    action already uses.
    """
    spec = ALLOWLIST.get(table_key)
    if spec is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown Data Explorer table: {table_key!r}"
        )

    query = db.query(spec.model)
    # v2.28.0 (CP-02): Back of House rows are hidden from a viewer without
    # employees.back_of_house.view - the Employees table by id, and every
    # employee-linked table by its employee_id column. Empty (no-op) while
    # BACK_OF_HOUSE_EXCLUSION_ENABLED is off.
    from app.services.employee_eligibility import hidden_employee_ids_for
    from app.services.permissions import compute_permissions

    hidden = hidden_employee_ids_for(db, compute_permissions(db, admin).permissions)
    if hidden:
        if spec.model is Employee:
            query = query.filter(Employee.id.notin_(hidden))
        elif hasattr(spec.model, "employee_id"):
            query = query.filter(spec.model.employee_id.notin_(hidden))
        elif spec.model is EmployeeClientAssignmentManager:
            hidden_assignments = db.query(EmployeeClientAssignment.id).filter(
                EmployeeClientAssignment.employee_id.in_(hidden)
            )
            query = query.filter(
                EmployeeClientAssignmentManager.employee_client_assignment_id.notin_(hidden_assignments)
            )

    normalized_q = " ".join(q.strip().lower().split()) if q else ""
    if normalized_q and spec.search_columns:
        like = f"%{normalized_q}%"
        conditions = [func.lower(getattr(spec.model, col_name)).like(like) for col_name in spec.search_columns]
        query = query.filter(or_(*conditions))

    total = query.count()

    # Sort is validated against this table's own column allowlist - never
    # an arbitrary attribute, never raw SQL. Unknown/absent -> id order.
    allowed_sort = {col.key for col in spec.columns}
    if sort and sort in allowed_sort:
        sort_attr = getattr(spec.model, sort)
        order_col = sort_attr.desc() if dir == "desc" else sort_attr.asc()
        query = query.order_by(order_col, spec.model.id)
    else:
        query = query.order_by(spec.model.id)

    rows = query.offset((page - 1) * page_size).limit(page_size).all()

    record_audit_event(
        db,
        actor_user_id=admin.id,
        action="data_explorer.export" if export else "data_explorer.view",
        correlation_id=str(uuid.uuid4()),
        target_type="data_explorer_table",
        target_id=table_key,
        details={
            "page": page,
            "page_size": page_size,
            "has_search": bool(normalized_q),
            "sort": sort if (sort and sort in {c.key for c in spec.columns}) else None,
        },
    )

    return DataExplorerRowsOut(
        table=table_key,
        columns=[
            DataExplorerColumnOut(key=col.key, label=col.label, diagnostic=col.diagnostic) for col in spec.columns
        ],
        rows=[{col.key: getattr(row, col.key) for col in spec.columns} for row in rows],
        total=total,
        page=page,
        page_size=page_size,
    )
