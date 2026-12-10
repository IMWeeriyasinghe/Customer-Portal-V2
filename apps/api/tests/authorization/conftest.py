"""
Shared fixtures for the FLOW.md §13 authorization matrix tests.

Builds the same relationship shapes as database/seed/seed_dev.py (Portal
Admin, Client User, Client-Wide Manager, Team-Scoped Manager with a team,
Team-Scoped Manager with an empty team, Diji CS across two clients, a
"diji_bp" user with no active relationship at all - employee_bp_assignments
was removed entirely, Diji BP is now display-only, see emp_a1's
manager_name/manager_email below - and a separate no-relationship user)
directly against an in-memory
SQLite database, then exposes a TestClient factory that authenticates
"as" a given seeded user by overriding get_current_user — the JWT
validation layer itself has its own separate unit tests
(tests/test_security.py) and is intentionally not re-exercised here so
these tests stay focused on scope/authorization behavior.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.core.db import Base, get_db
from app.main import app
from app.models import (
    Client,
    Employee,
    EmployeeClientAssignment,
    LeaveBalanceSnapshot,
    LeaveRequest,
    LeaveType,
    ManagerEmployeeAssignment,
    PortalAnnouncement,
    User,
    UserClientAssignment,
)
from app.models.assignment import (
    CLIENT_MANAGER,
    CLIENT_USER,
    CLIENT_WIDE,
    DIJI_CS,
    STATUS_REVOKED,
    TEAM_SCOPED,
)
from app.models.client_manager import ClientManager, EmployeeClientAssignmentManager

# A leave request start date that stays inside the default 90-day recent-requests window.
_RECENT_LEAVE_START = datetime.now(UTC).date() - timedelta(days=10)


@pytest.fixture()
def seeded():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()

    client_a = Client(name="Acme Corp", name_normalized="acmecorp", source_key="acme")
    client_b = Client(name="Beta Logistics", name_normalized="betalogistics", source_key="beta")
    client_c = Client(name="Cascade Retail", name_normalized="cascaderetail", source_key="cascade")
    db.add_all([client_a, client_b, client_c])
    db.flush()

    portal_admin = User(
        entra_object_id="admin-oid",
        email="admin@example.com",
        email_normalized="admin@example.com",
        is_portal_admin=True,
    )
    client_user_a = User(entra_object_id="cu-a-oid", email="cu.a@example.com", email_normalized="cu.a@example.com")
    manager_wide_a = User(
        entra_object_id="mgr-wide-a-oid", email="mgr.wide.a@example.com", email_normalized="mgr.wide.a@example.com"
    )
    manager_team_b = User(
        entra_object_id="mgr-team-b-oid", email="mgr.team.b@example.com", email_normalized="mgr.team.b@example.com"
    )
    manager_team_empty_b = User(
        entra_object_id="mgr-empty-b-oid",
        email="mgr.empty.b@example.com",
        email_normalized="mgr.empty.b@example.com",
    )
    diji_cs_ab = User(entra_object_id="cs-ab-oid", email="cs.ab@example.com", email_normalized="cs.ab@example.com")
    diji_bp = User(entra_object_id="bp-oid", email="bp@example.com", email_normalized="bp@example.com")
    no_relationship = User(
        entra_object_id="orphan-oid", email="orphan@example.com", email_normalized="orphan@example.com"
    )
    revoked_client_user_a = User(
        entra_object_id="revoked-oid", email="revoked@example.com", email_normalized="revoked@example.com"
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
            no_relationship,
            revoked_client_user_a,
        ]
    )
    db.flush()

    db.add_all(
        [
            UserClientAssignment(user_id=client_user_a.id, client_id=client_a.id, assignment_type=CLIENT_USER),
            UserClientAssignment(
                user_id=manager_wide_a.id,
                client_id=client_a.id,
                assignment_type=CLIENT_MANAGER,
                manager_scope=CLIENT_WIDE,
            ),
            UserClientAssignment(user_id=diji_cs_ab.id, client_id=client_a.id, assignment_type=DIJI_CS),
            UserClientAssignment(user_id=diji_cs_ab.id, client_id=client_b.id, assignment_type=DIJI_CS),
        ]
    )
    team_manager_assignment = UserClientAssignment(
        user_id=manager_team_b.id, client_id=client_b.id, assignment_type=CLIENT_MANAGER, manager_scope=TEAM_SCOPED
    )
    empty_team_manager_assignment = UserClientAssignment(
        user_id=manager_team_empty_b.id,
        client_id=client_b.id,
        assignment_type=CLIENT_MANAGER,
        manager_scope=TEAM_SCOPED,
    )
    revoked_assignment = UserClientAssignment(
        user_id=revoked_client_user_a.id,
        client_id=client_a.id,
        assignment_type=CLIENT_USER,
        status=STATUS_REVOKED,
        revoked_at=datetime.now(UTC),
    )
    db.add_all([team_manager_assignment, empty_team_manager_assignment, revoked_assignment])
    db.flush()

    emp_a1 = Employee(
        bamboo_employee_id="1",
        first_name="Nadia",
        last_name="Silva",
        display_name="Nadia Silva",
        job_title="Engineer",
    )
    emp_a2 = Employee(
        bamboo_employee_id="2",
        first_name="Tharindu",
        last_name="Perera",
        display_name="Tharindu Perera",
        job_title="Analyst",
    )
    emp_b1 = Employee(
        bamboo_employee_id="3",
        first_name="Chamari",
        last_name="Fernando",
        display_name="Chamari Fernando",
        job_title="Consultant",
    )
    emp_b2 = Employee(
        bamboo_employee_id="4",
        first_name="Ruwan",
        last_name="Jayasuriya",
        display_name="Ruwan Jayasuriya",
        job_title="Consultant",
    )
    emp_c1 = Employee(
        bamboo_employee_id="5",
        first_name="Amaya",
        last_name="Wickrama",
        display_name="Amaya Wickrama",
        job_title="Specialist",
    )
    db.add_all([emp_a1, emp_a2, emp_b1, emp_b2, emp_c1])
    db.flush()

    eca_a1 = EmployeeClientAssignment(
        employee_id=emp_a1.id,
        client_id=client_a.id,
        source_key="k1",
        status="CURRENT",
        start_date=date(2024, 1, 1),
    )
    eca_a2 = EmployeeClientAssignment(
        employee_id=emp_a2.id,
        client_id=client_a.id,
        source_key="k2",
        status="CURRENT",
        start_date=date(2024, 1, 1),
    )
    db.add_all(
        [
            eca_a1,
            eca_a2,
            EmployeeClientAssignment(
                employee_id=emp_b1.id,
                client_id=client_b.id,
                source_key="k3",
                status="CURRENT",
                start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=emp_b2.id,
                client_id=client_b.id,
                source_key="k4",
                status="CURRENT",
                start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=emp_c1.id,
                client_id=client_c.id,
                source_key="k5",
                status="CURRENT",
                start_date=date(2024, 1, 1),
            ),
        ]
    )
    db.flush()
    db.add(ManagerEmployeeAssignment(user_client_assignment_id=team_manager_assignment.id, employee_id=emp_b1.id))
    # diji_bp is kept as a plain seeded user with no active relationship at
    # all - employee_bp_assignments (the table that used to grant it
    # employee visibility) was removed entirely. Diji BP is now a
    # display-only concept sourced from Employee.manager_name/manager_email
    # (see emp_a1 below), not an authorization relationship.

    emp_a1.manager_name = "Business Partner Name"
    emp_a1.manager_email = "bp.manager@example.com"

    now = datetime.now(UTC)
    # client_manager_a: an ACTIVE client-level manager for client_a with NO
    # per-employee junction. Kept junction-free on purpose - several
    # prospective-scope / view-as-candidate tests use "cm.acme@example.com"
    # as a not-yet-logged-in manager identity and control its junctions
    # themselves. For the detail-panel tests it plays the role of "an active
    # manager of this client who is NOT linked to the selected employee" and
    # must therefore never appear in that employee's panel.
    client_manager_a = ClientManager(
        client_id=client_a.id,
        manager_name="Acme Client Manager",
        manager_email="cm.acme@example.com",
        manager_email_normalized="cm.acme@example.com",
        manager_phone="+94 71 000 0000",
        source_key="clientdetail:acme:cm1",
        is_active=True,
        first_seen_at=now,
        last_seen_at=now,
        last_synced_at=now,
    )
    # Two managers used only by the Assigned Team detail-panel tests, with
    # dedicated emails that no scope/prospective test resolves against.
    client_manager_detail_a = ClientManager(
        client_id=client_a.id,
        manager_name="Detail Panel Manager A",
        manager_email="cm.detail.a@example.com",
        manager_email_normalized="cm.detail.a@example.com",
        manager_phone="+94 71 000 0010",
        source_key="clientdetail:acme:detail-a",
        is_active=True,
        first_seen_at=now,
        last_seen_at=now,
        last_synced_at=now,
    )
    client_manager_detail_b = ClientManager(
        client_id=client_a.id,
        manager_name="Detail Panel Manager B",
        manager_email="cm.detail.b@example.com",
        manager_email_normalized="cm.detail.b@example.com",
        manager_phone="+94 71 000 0011",
        source_key="clientdetail:acme:detail-b",
        is_active=True,
        first_seen_at=now,
        last_seen_at=now,
        last_synced_at=now,
    )
    db.add_all([client_manager_a, client_manager_detail_a, client_manager_detail_b])
    db.flush()

    # Per-employee junctions (the relationship the detail panel now reads):
    #   emp_a1 -> client_manager_detail_a only            (single-manager)
    #   emp_a2 -> client_manager_detail_a + _detail_b     (multi-manager)
    #   emp_c1 -> none                                    (empty state)
    # client_manager_a is an active client_a manager linked to NEITHER, so
    # it proves a same-client manager is excluded unless junction-linked.
    db.add_all(
        [
            EmployeeClientAssignmentManager(
                employee_client_assignment_id=eca_a1.id,
                client_manager_id=client_manager_detail_a.id,
                source="BAMBOO_HR",
                source_key=f"{eca_a1.id}:{client_manager_detail_a.id}",
                is_current=True,
                first_seen_at=now,
                last_seen_at=now,
            ),
            EmployeeClientAssignmentManager(
                employee_client_assignment_id=eca_a2.id,
                client_manager_id=client_manager_detail_a.id,
                source="BAMBOO_HR",
                source_key=f"{eca_a2.id}:{client_manager_detail_a.id}",
                is_current=True,
                first_seen_at=now,
                last_seen_at=now,
            ),
            EmployeeClientAssignmentManager(
                employee_client_assignment_id=eca_a2.id,
                client_manager_id=client_manager_detail_b.id,
                source="BAMBOO_HR",
                source_key=f"{eca_a2.id}:{client_manager_detail_b.id}",
                is_current=True,
                first_seen_at=now,
                last_seen_at=now,
            ),
        ]
    )

    leave_type = LeaveType(bamboo_type_id="88", name="Leave", units="hours")
    db.add(leave_type)
    db.flush()
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp_a1.id,
            client_id=client_a.id,
            leave_type_id=leave_type.id,
            as_of_date=date(2026, 8, 18),
            balance=40.0,
            used_year_to_date=8.0,
            units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.add(
        LeaveRequest(
            employee_id=emp_a1.id,
            client_id=client_a.id,
            leave_type_id=leave_type.id,
            bamboo_request_id="req-a1-1",
            status="approved",
            # Relative to today: /leave/recent-requests only returns the last 90 days by default.
            start_date=_RECENT_LEAVE_START,
            end_date=_RECENT_LEAVE_START + timedelta(days=1),
            amount=16.0,
            units="hours",
        )
    )
    db.add(
        PortalAnnouncement(
            title="Welcome", subtitle="Portal is live", display_area="Hero", is_active=True, sort_order=0
        )
    )
    db.add(
        PortalAnnouncement(
            title="News item", subtitle="Something happened", display_area="News", is_active=True, sort_order=0
        )
    )
    db.commit()

    data = {
        "db": db,
        "clients": {"a": client_a, "b": client_b, "c": client_c},
        "users": {
            "admin": portal_admin,
            "client_user_a": client_user_a,
            "manager_wide_a": manager_wide_a,
            "manager_team_b": manager_team_b,
            "manager_team_empty_b": manager_team_empty_b,
            "diji_cs_ab": diji_cs_ab,
            "diji_bp": diji_bp,
            "no_relationship": no_relationship,
            "revoked_client_user_a": revoked_client_user_a,
        },
        "employees": {"a1": emp_a1, "a2": emp_a2, "b1": emp_b1, "b2": emp_b2, "c1": emp_c1},
        "employee_client_assignments": {"a1": eca_a1, "a2": eca_a2},
        "client_managers": {
            "a": client_manager_a,
            "detail_a": client_manager_detail_a,
            "detail_b": client_manager_detail_b,
        },
    }

    yield data

    db.close()
    engine.dispose()


@pytest.fixture()
def client_factory(seeded):
    """
    Returns a function client_factory(user_key_or_none) -> TestClient authenticated
    as that seeded user (or unauthenticated if None).
    """

    def _override_get_db():
        yield seeded["db"]

    def make(user_key: str | None) -> TestClient:
        app.dependency_overrides[get_db] = _override_get_db
        if user_key is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            user = seeded["users"][user_key]
            app.dependency_overrides[get_current_user] = lambda u=user: u
        return TestClient(app)

    yield make

    app.dependency_overrides.clear()
    # The Overview summary endpoint keeps a small process-global TTL cache;
    # clear it between tests so one test's in-memory DB can't serve another's.
    from app.api.v1.admin import _OVERVIEW_SUMMARY_CACHE

    _OVERVIEW_SUMMARY_CACHE.clear()
