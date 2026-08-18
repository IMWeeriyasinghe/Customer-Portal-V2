"""
Synthetic development/test seed data.

Covers every relationship type FLOW.md §13's authorization matrix needs to
exercise: Portal Admin, CLIENT_USER, CLIENT_MANAGER (both CLIENT_WIDE and
TEAM_SCOPED, including a team-scoped manager with zero team members),
DIJI_CS (assigned to two of three clients), DIJI_BP, and a user with no
active relationship at all. No real personal data — every name/email is
fictional (FLOW.md §1 rule 10).

Run from apps/api's venv:
    apps/api/.venv/Scripts/python.exe database/seed/seed_dev.py
"""
import sys
import uuid
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apps" / "api"))

from app.core.db import Base, SessionLocal, engine  # noqa: E402
from app.models import (  # noqa: E402
    Client,
    Employee,
    EmployeeBPAssignment,
    EmployeeClientAssignment,
    LeaveBalanceSnapshot,
    LeaveType,
    ManagerEmployeeAssignment,
    PortalAnnouncement,
    User,
    UserClientAssignment,
)
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, CLIENT_WIDE, DIJI_CS, TEAM_SCOPED  # noqa: E402


def normalize(email: str) -> str:
    return email.strip().lower()


def run() -> None:
    Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        # --- Clients -----------------------------------------------------
        client_a = Client(name="Acme Corp", name_normalized="acmecorp", source_key="acme-corp")
        client_b = Client(name="Beta Logistics", name_normalized="betalogistics", source_key="beta-logistics")
        client_c = Client(name="Cascade Retail", name_normalized="cascaderetail", source_key="cascade-retail")
        db.add_all([client_a, client_b, client_c])
        db.flush()

        # --- Users ---------------------------------------------------------
        portal_admin = User(
            entra_object_id=str(uuid.uuid4()),
            email="admin@dijitalteam.example",
            email_normalized=normalize("admin@dijitalteam.example"),
            display_name="Portal Admin (Synthetic)",
            is_portal_admin=True,
        )
        client_user_a = User(
            entra_object_id=str(uuid.uuid4()),
            email="client.user.a@acme.example",
            email_normalized=normalize("client.user.a@acme.example"),
            display_name="Client User — Acme",
        )
        manager_wide_a = User(
            entra_object_id=str(uuid.uuid4()),
            email="manager.wide.a@acme.example",
            email_normalized=normalize("manager.wide.a@acme.example"),
            display_name="Client-Wide Manager — Acme",
        )
        manager_team_b = User(
            entra_object_id=str(uuid.uuid4()),
            email="manager.team.b@beta.example",
            email_normalized=normalize("manager.team.b@beta.example"),
            display_name="Team-Scoped Manager — Beta (has team)",
        )
        manager_team_empty_b = User(
            entra_object_id=str(uuid.uuid4()),
            email="manager.empty.b@beta.example",
            email_normalized=normalize("manager.empty.b@beta.example"),
            display_name="Team-Scoped Manager — Beta (zero team members)",
        )
        diji_cs_ab = User(
            entra_object_id=str(uuid.uuid4()),
            email="cs.ab@dijitalteam.example",
            email_normalized=normalize("cs.ab@dijitalteam.example"),
            display_name="Diji CS — Acme & Beta",
        )
        diji_bp = User(
            entra_object_id=str(uuid.uuid4()),
            email="bp@dijitalteam.example",
            email_normalized=normalize("bp@dijitalteam.example"),
            display_name="Diji BP (Synthetic)",
        )
        no_relationship_user = User(
            entra_object_id=str(uuid.uuid4()),
            email="orphan@example.com",
            email_normalized=normalize("orphan@example.com"),
            display_name="Authenticated, No Relationship (Synthetic)",
        )
        db.add_all(
            [
                portal_admin,
                client_user_a,
                manager_wide_a,
                manager_team_b,
                manager_team_empty_b,
                diji_cs_ab,
                diji_bp,
                no_relationship_user,
            ]
        )
        db.flush()

        # --- User <-> Client relationships ---------------------------------
        db.add_all(
            [
                UserClientAssignment(user_id=client_user_a.id, client_id=client_a.id, assignment_type=CLIENT_USER),
                UserClientAssignment(
                    user_id=manager_wide_a.id,
                    client_id=client_a.id,
                    assignment_type=CLIENT_MANAGER,
                    manager_scope=CLIENT_WIDE,
                ),
                UserClientAssignment(
                    user_id=diji_cs_ab.id, client_id=client_a.id, assignment_type=DIJI_CS
                ),
                UserClientAssignment(
                    user_id=diji_cs_ab.id, client_id=client_b.id, assignment_type=DIJI_CS
                ),
            ]
        )
        team_manager_assignment = UserClientAssignment(
            user_id=manager_team_b.id,
            client_id=client_b.id,
            assignment_type=CLIENT_MANAGER,
            manager_scope=TEAM_SCOPED,
        )
        empty_team_manager_assignment = UserClientAssignment(
            user_id=manager_team_empty_b.id,
            client_id=client_b.id,
            assignment_type=CLIENT_MANAGER,
            manager_scope=TEAM_SCOPED,
        )
        db.add_all([team_manager_assignment, empty_team_manager_assignment])
        db.flush()

        # --- Employees -------------------------------------------------------
        emp_acme_1 = Employee(bamboo_employee_id="9001", first_name="Nadia", last_name="Silva", display_name="Nadia Silva", status="Active")
        emp_acme_2 = Employee(bamboo_employee_id="9002", first_name="Tharindu", last_name="Perera", display_name="Tharindu Perera", status="Active")
        emp_beta_1 = Employee(bamboo_employee_id="9003", first_name="Chamari", last_name="Fernando", display_name="Chamari Fernando", status="Active")
        emp_beta_2 = Employee(bamboo_employee_id="9004", first_name="Ruwan", last_name="Jayasuriya", display_name="Ruwan Jayasuriya", status="Active")
        emp_cascade_1 = Employee(bamboo_employee_id="9005", first_name="Amaya", last_name="Wickrama", display_name="Amaya Wickrama", status="Active")
        db.add_all([emp_acme_1, emp_acme_2, emp_beta_1, emp_beta_2, emp_cascade_1])
        db.flush()

        db.add_all(
            [
                EmployeeClientAssignment(employee_id=emp_acme_1.id, client_id=client_a.id, source_key="seed:9001:acme-corp", status="CURRENT", start_date=date(2024, 1, 15)),
                EmployeeClientAssignment(employee_id=emp_acme_2.id, client_id=client_a.id, source_key="seed:9002:acme-corp", status="CURRENT", start_date=date(2024, 3, 1)),
                EmployeeClientAssignment(employee_id=emp_beta_1.id, client_id=client_b.id, source_key="seed:9003:beta-logistics", status="CURRENT", start_date=date(2023, 11, 1)),
                EmployeeClientAssignment(employee_id=emp_beta_2.id, client_id=client_b.id, source_key="seed:9004:beta-logistics", status="CURRENT", start_date=date(2025, 2, 1)),
                EmployeeClientAssignment(employee_id=emp_cascade_1.id, client_id=client_c.id, source_key="seed:9005:cascade-retail", status="CURRENT", start_date=date(2024, 6, 1)),
            ]
        )

        # Team-scoped manager_team_b explicitly supports only emp_beta_1 (not emp_beta_2) —
        # exercises FLOW.md §13 case 6 (team-scoped sees only explicit members).
        db.add(
            ManagerEmployeeAssignment(
                user_client_assignment_id=team_manager_assignment.id, employee_id=emp_beta_1.id
            )
        )
        # manager_team_empty_b intentionally has zero ManagerEmployeeAssignment rows —
        # exercises FLOW.md §13 case 7 (zero team members => zero employees, not the whole client).

        db.add(EmployeeBPAssignment(user_id=diji_bp.id, employee_id=emp_acme_1.id))

        # --- Leave types / balances -------------------------------------------
        leave_type = LeaveType(bamboo_type_id="88", name="Leave", units="hours")
        toil_type = LeaveType(bamboo_type_id="86", name="Time Off in Lieu (TOIL)", units="hours")
        db.add_all([leave_type, toil_type])
        db.flush()

        db.add(
            LeaveBalanceSnapshot(
                employee_id=emp_acme_1.id,
                client_id=client_a.id,
                leave_type_id=leave_type.id,
                as_of_date=date.today(),
                balance=64.0,
                used_year_to_date=16.0,
                units="hours",
                retrieved_at=datetime.now(timezone.utc),
            )
        )

        # --- Dashboard announcements (Gate 4 UI parity) -----------------------
        db.add(
            PortalAnnouncement(
                title="Welcome to the Diji Customer Portal",
                subtitle="Your announcements and updates will appear here.",
                display_area="Hero",
                is_active=True,
                sort_order=0,
            )
        )
        db.add(
            PortalAnnouncement(
                title="Portal development in progress",
                subtitle="Staff and leave data shown here is synthetic seed data, not real personnel information.",
                display_area="News",
                is_active=True,
                sort_order=0,
            )
        )

        db.commit()
        print("Seed complete.")
        print(f"  Portal Admin:              {portal_admin.email}")
        print(f"  Client User (Acme):        {client_user_a.email}")
        print(f"  Client-Wide Manager (Acme):{manager_wide_a.email}")
        print(f"  Team-Scoped Manager (Beta, has team): {manager_team_b.email}")
        print(f"  Team-Scoped Manager (Beta, empty team): {manager_team_empty_b.email}")
        print(f"  Diji CS (Acme & Beta):     {diji_cs_ab.email}")
        print(f"  Diji BP:                   {diji_bp.email}")
        print(f"  No relationship:           {no_relationship_user.email}")
    finally:
        db.close()


if __name__ == "__main__":
    run()
