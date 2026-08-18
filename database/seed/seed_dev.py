"""
Synthetic development/test seed data. Safe to run repeatedly — every
record is get-or-created by its natural/business key (email, client
source_key, bamboo_employee_id, etc.), never blindly inserted, so running
this script twice against the same database produces the same rows
instead of duplicates or a unique-constraint error.

Covers every relationship type FLOW.md §13's authorization matrix needs to
exercise: Portal Admin, CLIENT_USER, CLIENT_MANAGER (both CLIENT_WIDE and
TEAM_SCOPED, including a team-scoped manager with zero team members),
DIJI_CS (assigned to two of three clients), DIJI_BP, a revoked
relationship, a pending preassignment, and a user with no active
relationship at all. No real personal data — every name/email is
fictional (FLOW.md §1 rule 10).

Run from apps/api's venv (from anywhere — the database path is resolved
independently of the current working directory, see app/core/config.py):
    apps/api/.venv/Scripts/python.exe database/seed/seed_dev.py
"""
import sys
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "api"))

from sqlalchemy.orm import Session  # noqa: E402

from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.models import (  # noqa: E402
    Client,
    Employee,
    EmployeeBPAssignment,
    EmployeeClientAssignment,
    LeaveBalanceSnapshot,
    LeaveRequest,
    LeaveType,
    ManagerEmployeeAssignment,
    PortalAnnouncement,
    PortalPreassignment,
    User,
    UserClientAssignment,
)
from app.models.assignment import (  # noqa: E402
    CLIENT_MANAGER,
    CLIENT_USER,
    CLIENT_WIDE,
    DIJI_CS,
    STATUS_ACTIVE,
    STATUS_REVOKED,
    TEAM_SCOPED,
)
from app.models.preassignment import STATUS_PENDING  # noqa: E402


def normalize(email: str) -> str:
    return email.strip().lower()


def get_or_create_client(db: Session, *, name: str, source_key: str) -> Client:
    existing = db.query(Client).filter(Client.source_key == source_key).first()
    if existing:
        existing.name = name
        return existing
    row = Client(name=name, name_normalized=normalize(name).replace(" ", ""), source_key=source_key)
    db.add(row)
    db.flush()
    return row


def get_or_create_user(db: Session, *, email: str, display_name: str, is_portal_admin: bool = False) -> User:
    normalized = normalize(email)
    existing = db.query(User).filter(User.email_normalized == normalized).first()
    if existing:
        existing.display_name = display_name
        existing.is_portal_admin = is_portal_admin
        return existing
    row = User(
        entra_object_id=str(uuid.uuid4()),
        email=email,
        email_normalized=normalized,
        display_name=display_name,
        is_portal_admin=is_portal_admin,
        is_active=True,
    )
    db.add(row)
    db.flush()
    return row


def get_or_create_assignment(
    db: Session,
    *,
    user: User,
    client: Client,
    assignment_type: str,
    manager_scope: str | None = None,
    status: str = STATUS_ACTIVE,
) -> UserClientAssignment:
    existing = (
        db.query(UserClientAssignment)
        .filter(
            UserClientAssignment.user_id == user.id,
            UserClientAssignment.client_id == client.id,
            UserClientAssignment.assignment_type == assignment_type,
        )
        .first()
    )
    if existing:
        existing.manager_scope = manager_scope
        existing.status = status
        existing.revoked_at = datetime.now(UTC) if status == STATUS_REVOKED else None
        return existing
    row = UserClientAssignment(
        user_id=user.id,
        client_id=client.id,
        assignment_type=assignment_type,
        manager_scope=manager_scope,
        status=status,
        revoked_at=datetime.now(UTC) if status == STATUS_REVOKED else None,
    )
    db.add(row)
    db.flush()
    return row


def get_or_create_employee(db: Session, *, bamboo_employee_id: str, **fields) -> Employee:
    existing = db.query(Employee).filter(Employee.bamboo_employee_id == bamboo_employee_id).first()
    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        return existing
    row = Employee(bamboo_employee_id=bamboo_employee_id, **fields)
    db.add(row)
    db.flush()
    return row


def get_or_create_employee_client_assignment(
    db: Session, *, employee: Employee, client: Client, source_key: str, start_date: date
) -> EmployeeClientAssignment:
    existing = db.query(EmployeeClientAssignment).filter(EmployeeClientAssignment.source_key == source_key).first()
    if existing:
        existing.status = "CURRENT"
        existing.end_date = None
        return existing
    row = EmployeeClientAssignment(
        employee_id=employee.id, client_id=client.id, source_key=source_key, status="CURRENT", start_date=start_date
    )
    db.add(row)
    db.flush()
    return row


def get_or_create_manager_employee_assignment(
    db: Session, *, user_client_assignment: UserClientAssignment, employee: Employee
) -> ManagerEmployeeAssignment:
    existing = (
        db.query(ManagerEmployeeAssignment)
        .filter(
            ManagerEmployeeAssignment.user_client_assignment_id == user_client_assignment.id,
            ManagerEmployeeAssignment.employee_id == employee.id,
        )
        .first()
    )
    if existing:
        existing.status = STATUS_ACTIVE
        existing.revoked_at = None
        return existing
    row = ManagerEmployeeAssignment(user_client_assignment_id=user_client_assignment.id, employee_id=employee.id)
    db.add(row)
    db.flush()
    return row


def get_or_create_bp_assignment(db: Session, *, user: User, employee: Employee) -> EmployeeBPAssignment:
    existing = (
        db.query(EmployeeBPAssignment)
        .filter(EmployeeBPAssignment.user_id == user.id, EmployeeBPAssignment.employee_id == employee.id)
        .first()
    )
    if existing:
        existing.status = STATUS_ACTIVE
        existing.revoked_at = None
        return existing
    row = EmployeeBPAssignment(user_id=user.id, employee_id=employee.id)
    db.add(row)
    db.flush()
    return row


def get_or_create_leave_type(db: Session, *, bamboo_type_id: str, name: str, units: str = "hours") -> LeaveType:
    existing = db.query(LeaveType).filter(LeaveType.bamboo_type_id == bamboo_type_id).first()
    if existing:
        existing.name = name
        existing.units = units
        return existing
    row = LeaveType(bamboo_type_id=bamboo_type_id, name=name, units=units)
    db.add(row)
    db.flush()
    return row


def get_or_create_leave_balance(
    db: Session, *, employee: Employee, client: Client, leave_type: LeaveType, as_of_date: date, **fields
) -> LeaveBalanceSnapshot:
    existing = (
        db.query(LeaveBalanceSnapshot)
        .filter(
            LeaveBalanceSnapshot.employee_id == employee.id,
            LeaveBalanceSnapshot.leave_type_id == leave_type.id,
            LeaveBalanceSnapshot.as_of_date == as_of_date,
        )
        .first()
    )
    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        return existing
    row = LeaveBalanceSnapshot(
        employee_id=employee.id, client_id=client.id, leave_type_id=leave_type.id, as_of_date=as_of_date, **fields
    )
    db.add(row)
    db.flush()
    return row


def get_or_create_leave_request(
    db: Session, *, bamboo_request_id: str, employee: Employee, client: Client, leave_type: LeaveType, **fields
) -> LeaveRequest:
    existing = db.query(LeaveRequest).filter(LeaveRequest.bamboo_request_id == bamboo_request_id).first()
    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        return existing
    row = LeaveRequest(
        bamboo_request_id=bamboo_request_id,
        employee_id=employee.id,
        client_id=client.id,
        leave_type_id=leave_type.id,
        **fields,
    )
    db.add(row)
    db.flush()
    return row


def get_or_create_announcement(db: Session, *, title: str, **fields) -> PortalAnnouncement:
    existing = db.query(PortalAnnouncement).filter(PortalAnnouncement.title == title).first()
    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        return existing
    row = PortalAnnouncement(title=title, **fields)
    db.add(row)
    db.flush()
    return row


def get_or_create_preassignment(db: Session, *, email: str, **fields) -> PortalPreassignment:
    normalized = normalize(email)
    existing = db.query(PortalPreassignment).filter(PortalPreassignment.email_normalized == normalized).first()
    if existing:
        for key, value in fields.items():
            setattr(existing, key, value)
        return existing
    row = PortalPreassignment(email=email, email_normalized=normalized, **fields)
    db.add(row)
    db.flush()
    return row


def run() -> None:
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        # --- Clients -----------------------------------------------------
        client_a = get_or_create_client(db, name="Acme Corp", source_key="acme-corp")
        client_b = get_or_create_client(db, name="Beta Logistics", source_key="beta-logistics")
        client_c = get_or_create_client(db, name="Cascade Retail", source_key="cascade-retail")

        # --- Users -----------------------------------------------------------
        portal_admin = get_or_create_user(db, email="admin@dijitalteam.example", display_name="Portal Admin (Synthetic)", is_portal_admin=True)
        client_user_a = get_or_create_user(db, email="client.user.a@acme.example", display_name="Client User — Acme")
        manager_wide_a = get_or_create_user(db, email="manager.wide.a@acme.example", display_name="Client-Wide Manager — Acme")
        manager_team_b = get_or_create_user(db, email="manager.team.b@beta.example", display_name="Team-Scoped Manager — Beta (has team)")
        manager_team_empty_b = get_or_create_user(db, email="manager.empty.b@beta.example", display_name="Team-Scoped Manager — Beta (zero team members)")
        diji_cs_ab = get_or_create_user(db, email="cs.ab@dijitalteam.example", display_name="Diji CS — Acme & Beta")
        diji_bp = get_or_create_user(db, email="bp@dijitalteam.example", display_name="Diji BP (Synthetic)")
        no_relationship_user = get_or_create_user(db, email="orphan@example.com", display_name="Authenticated, No Relationship (Synthetic)")
        revoked_user = get_or_create_user(db, email="revoked@example.com", display_name="Revoked Relationship (Synthetic)")

        # --- User <-> Client relationships ---------------------------------
        get_or_create_assignment(db, user=client_user_a, client=client_a, assignment_type=CLIENT_USER)
        get_or_create_assignment(db, user=manager_wide_a, client=client_a, assignment_type=CLIENT_MANAGER, manager_scope=CLIENT_WIDE)
        get_or_create_assignment(db, user=diji_cs_ab, client=client_a, assignment_type=DIJI_CS)
        get_or_create_assignment(db, user=diji_cs_ab, client=client_b, assignment_type=DIJI_CS)
        team_manager_assignment = get_or_create_assignment(db, user=manager_team_b, client=client_b, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED)
        get_or_create_assignment(db, user=manager_team_empty_b, client=client_b, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED)
        get_or_create_assignment(db, user=revoked_user, client=client_a, assignment_type=CLIENT_USER, status=STATUS_REVOKED)

        # --- Employees ---------------------------------------------------------
        emp_acme_1 = get_or_create_employee(
            db, bamboo_employee_id="9001", first_name="Nadia", last_name="Silva", display_name="Nadia Silva",
            status="Active", job_title="Senior Engineer", work_email="nadia.silva@acme.example",
            date_of_birth=date(1990, 4, 12), hire_date=date(2022, 1, 10),
            work_pattern="Mon-Fri, 9am-5pm", public_holiday_calendar="Sri Lanka",
        )
        emp_acme_2 = get_or_create_employee(
            db, bamboo_employee_id="9002", first_name="Tharindu", last_name="Perera", display_name="Tharindu Perera",
            status="Active", job_title="Business Analyst", work_email="tharindu.perera@acme.example",
            date_of_birth=date(1993, 8, 2), hire_date=date(2023, 3, 1),
            work_pattern="Mon-Fri, 9am-5pm", public_holiday_calendar="Sri Lanka",
        )
        emp_beta_1 = get_or_create_employee(
            db, bamboo_employee_id="9003", first_name="Chamari", last_name="Fernando", display_name="Chamari Fernando",
            status="Active", job_title="Consultant", work_email="chamari.fernando@beta.example",
            date_of_birth=date(1988, 11, 20), hire_date=date(2021, 6, 15),
            work_pattern="Mon-Fri, 8am-4pm", public_holiday_calendar="Sri Lanka",
        )
        emp_beta_2 = get_or_create_employee(
            db, bamboo_employee_id="9004", first_name="Ruwan", last_name="Jayasuriya", display_name="Ruwan Jayasuriya",
            status="Active", job_title="Consultant", work_email="ruwan.jayasuriya@beta.example",
            date_of_birth=date(1995, 2, 28), hire_date=date(2025, 2, 1),
            work_pattern="Mon-Fri, 8am-4pm", public_holiday_calendar="Sri Lanka",
        )
        emp_cascade_1 = get_or_create_employee(
            db, bamboo_employee_id="9005", first_name="Amaya", last_name="Wickrama", display_name="Amaya Wickrama",
            status="Active", job_title="Specialist", work_email="amaya.wickrama@cascade.example",
            date_of_birth=date(1992, 6, 6), hire_date=date(2024, 6, 1),
            work_pattern="Mon-Fri, 9am-5pm", public_holiday_calendar="Sri Lanka",
        )

        get_or_create_employee_client_assignment(db, employee=emp_acme_1, client=client_a, source_key="seed:9001:acme-corp", start_date=date(2022, 1, 10))
        get_or_create_employee_client_assignment(db, employee=emp_acme_2, client=client_a, source_key="seed:9002:acme-corp", start_date=date(2023, 3, 1))
        get_or_create_employee_client_assignment(db, employee=emp_beta_1, client=client_b, source_key="seed:9003:beta-logistics", start_date=date(2021, 6, 15))
        get_or_create_employee_client_assignment(db, employee=emp_beta_2, client=client_b, source_key="seed:9004:beta-logistics", start_date=date(2025, 2, 1))
        get_or_create_employee_client_assignment(db, employee=emp_cascade_1, client=client_c, source_key="seed:9005:cascade-retail", start_date=date(2024, 6, 1))

        # Team-scoped manager_team_b explicitly supports only emp_beta_1 (not emp_beta_2) —
        # exercises FLOW.md §13 case 6 (team-scoped sees only explicit members).
        get_or_create_manager_employee_assignment(db, user_client_assignment=team_manager_assignment, employee=emp_beta_1)
        # manager_team_empty_b intentionally has zero ManagerEmployeeAssignment rows —
        # exercises FLOW.md §13 case 7 (zero team members => zero employees, not the whole client).

        get_or_create_bp_assignment(db, user=diji_bp, employee=emp_acme_1)

        # --- Leave types / balances / requests ----------------------------------
        leave_type = get_or_create_leave_type(db, bamboo_type_id="88", name="Leave", units="hours")
        toil_type = get_or_create_leave_type(db, bamboo_type_id="86", name="Time Off in Lieu (TOIL)", units="hours")

        today = datetime.now(UTC).date()
        get_or_create_leave_balance(
            db, employee=emp_acme_1, client=client_a, leave_type=leave_type, as_of_date=today,
            balance=64.0, used_year_to_date=16.0, units="hours", retrieved_at=datetime.now(UTC),
        )
        get_or_create_leave_balance(
            db, employee=emp_acme_1, client=client_a, leave_type=toil_type, as_of_date=today,
            balance=8.0, used_year_to_date=2.0, units="hours", retrieved_at=datetime.now(UTC),
        )
        get_or_create_leave_balance(
            db, employee=emp_beta_1, client=client_b, leave_type=leave_type, as_of_date=today,
            balance=40.0, used_year_to_date=24.0, units="hours", retrieved_at=datetime.now(UTC),
        )

        get_or_create_leave_request(
            db, bamboo_request_id="seed-req-1", employee=emp_acme_1, client=client_a, leave_type=leave_type,
            status="approved", start_date=date(today.year, 9, 1), end_date=date(today.year, 9, 3),
            amount=24.0, units="hours",
        )
        get_or_create_leave_request(
            db, bamboo_request_id="seed-req-2", employee=emp_beta_1, client=client_b, leave_type=leave_type,
            status="pending", start_date=date(today.year, 10, 5), end_date=date(today.year, 10, 5),
            amount=8.0, units="hours",
        )

        # --- Dashboard announcements (Gate 4 UI parity) -----------------------
        get_or_create_announcement(
            db, title="Welcome to the Diji Customer Portal",
            subtitle="Your announcements and updates will appear here.",
            display_area="Hero", is_active=True, sort_order=0,
        )
        get_or_create_announcement(
            db, title="Portal development in progress",
            subtitle="Staff and leave data shown here is synthetic seed data, not real personnel information.",
            display_area="News", is_active=True, sort_order=0,
        )
        get_or_create_announcement(
            db, title="New Assigned Staff filters available",
            subtitle="Search, filter, and sort your team from the Assigned Staff page.",
            display_area="News", is_active=True, sort_order=1,
        )

        # --- Portal preassignments (approved access intent before first login) ---
        get_or_create_preassignment(
            db, email="preassigned.user@acme.example", intended_role=CLIENT_USER,
            client_id_hint=str(client_a.id), status=STATUS_PENDING,
        )

        db.commit()
        print("Seed complete (idempotent - safe to re-run).")
        print(f"  Portal Admin:              {portal_admin.email}")
        print(f"  Client User (Acme):        {client_user_a.email}")
        print(f"  Client-Wide Manager (Acme):{manager_wide_a.email}")
        print(f"  Team-Scoped Manager (Beta, has team): {manager_team_b.email}")
        print(f"  Team-Scoped Manager (Beta, empty team): {manager_team_empty_b.email}")
        print(f"  Diji CS (Acme & Beta):     {diji_cs_ab.email}")
        print(f"  Diji BP:                   {diji_bp.email}")
        print(f"  No relationship:           {no_relationship_user.email}")
        print(f"  Revoked relationship:      {revoked_user.email}")
    finally:
        db.close()


if __name__ == "__main__":
    run()
