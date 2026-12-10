"""
Regression tests for the 10 required multi-client / Internal Bench
scenarios (non-negotiable legacy-parity and business rules):

 1. Anna is assigned to Client A and Client B and appears once in each
    authorized client view.
 2. Anna is not represented as two canonical employee records.
 3. Duplicate current assignment rows for Anna and Client A render as one
    authoritative relationship.
 4. A Client A user cannot obtain Anna's Client B relationship or
    Client B-specific information.
 5. Internal Bench employees are clearly identified for authorized
    internal users.
 6. Internal Bench employees never appear to an ordinary external client
    user.
 7. Historical assignments do not appear in current-assignment views.
 8. BambooHR re-synchronization does not create duplicate employees or
    employee-client assignments.
 9. Leave information remains attached to the correct canonical employee
    across multiple client relationships.
10. Search, filters, totals and dashboard counts follow the same dedupe
    and visibility rules.

Self-contained fixture (does not reuse tests/authorization/conftest.py's
`seeded` fixture, to avoid perturbing its exact employee/relationship
counts relied on elsewhere).
"""
from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.core.db import Base, get_db
from app.main import app
from app.models.assignment import CLIENT_USER, DIJI_CS, UserClientAssignment
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest, LeaveType
from app.models.user import User
from app.services.scope import compute_scope


@pytest.fixture()
def bench_seeded():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()

    client_a = Client(name="Client A", name_normalized="clienta", source_key="client-a")
    client_b = Client(name="Client B", name_normalized="clientb", source_key="client-b")
    bench = Client(
        name="Internal Bench",
        name_normalized="internalbench",
        source_key="internalbench",
        is_internal_bench=True,
        classification="internal_bench",
    )
    db.add_all([client_a, client_b, bench])
    db.flush()

    anna = Employee(
        bamboo_employee_id="anna-1",
        first_name="Anna",
        last_name="Silva",
        display_name="Anna Silva",
        job_title="Consultant",
    )
    ben = Employee(
        bamboo_employee_id="ben-1",
        first_name="Ben",
        last_name="Perera",
        display_name="Ben Perera",
        job_title="Engineer",
    )
    db.add_all([anna, ben])
    db.flush()

    # Anna: current at both Client A and Client B.
    db.add_all(
        [
            EmployeeClientAssignment(
                employee_id=anna.id, client_id=client_a.id, source_key="anna-a-1", status="CURRENT",
                start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=anna.id, client_id=client_b.id, source_key="anna-b-1", status="CURRENT",
                start_date=date(2024, 6, 1),
            ),
        ]
    )
    # Duplicate CURRENT row for Anna + Client A (e.g. a split-schedule
    # Client Details row from Bamboo) - same employee, same client,
    # different source_key.
    db.add(
        EmployeeClientAssignment(
            employee_id=anna.id, client_id=client_a.id, source_key="anna-a-2-duplicate", status="CURRENT",
            start_date=date(2024, 1, 1),
        )
    )
    # Historical (CLOSED) assignment for Anna at a client she is no longer
    # current at - must never appear in a current-assignment view.
    old_client = Client(name="Old Client", name_normalized="oldclient", source_key="old-client")
    db.add(old_client)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=anna.id, client_id=old_client.id, source_key="anna-old-1", status="CLOSED",
            start_date=date(2022, 1, 1), end_date=date(2023, 12, 31),
        )
    )

    # Ben: Internal Bench only.
    db.add(
        EmployeeClientAssignment(
            employee_id=ben.id, client_id=bench.id, source_key="ben-bench-1", status="CURRENT",
            start_date=date(2024, 1, 1),
        )
    )
    db.flush()

    leave_type = LeaveType(bamboo_type_id="88", name="Leave", units="hours")
    db.add(leave_type)
    db.flush()
    db.add(
        LeaveBalanceSnapshot(
            employee_id=anna.id, client_id=client_a.id, leave_type_id=leave_type.id,
            as_of_date=date(2026, 8, 19), balance=40.0, used_year_to_date=8.0, units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.add(
        LeaveRequest(
            employee_id=anna.id, client_id=client_b.id, leave_type_id=leave_type.id,
            bamboo_request_id="anna-req-1", status="approved", start_date=date(2026, 9, 1),
            end_date=date(2026, 9, 2), amount=16.0, units="hours",
        )
    )

    portal_admin = User(
        entra_object_id="admin-oid",
        email="admin@example.com",
        email_normalized="admin@example.com",
        is_portal_admin=True,
    )
    client_user_a = User(entra_object_id="cu-a-oid", email="cu.a@example.com", email_normalized="cu.a@example.com")
    client_user_b = User(entra_object_id="cu-b-oid", email="cu.b@example.com", email_normalized="cu.b@example.com")
    diji_cs_ab = User(entra_object_id="cs-ab-oid", email="cs.ab@example.com", email_normalized="cs.ab@example.com")
    diji_cs_bench = User(
        entra_object_id="cs-bench-oid", email="cs.bench@example.com", email_normalized="cs.bench@example.com"
    )
    db.add_all([portal_admin, client_user_a, client_user_b, diji_cs_ab, diji_cs_bench])
    db.flush()

    db.add_all(
        [
            UserClientAssignment(user_id=client_user_a.id, client_id=client_a.id, assignment_type=CLIENT_USER),
            UserClientAssignment(user_id=client_user_b.id, client_id=client_b.id, assignment_type=CLIENT_USER),
            UserClientAssignment(user_id=diji_cs_ab.id, client_id=client_a.id, assignment_type=DIJI_CS),
            UserClientAssignment(user_id=diji_cs_ab.id, client_id=client_b.id, assignment_type=DIJI_CS),
            UserClientAssignment(user_id=diji_cs_bench.id, client_id=bench.id, assignment_type=DIJI_CS),
        ]
    )
    db.commit()

    data = {
        "db": db,
        "clients": {"a": client_a, "b": client_b, "bench": bench, "old": old_client},
        "employees": {"anna": anna, "ben": ben},
        "users": {
            "admin": portal_admin,
            "client_user_a": client_user_a,
            "client_user_b": client_user_b,
            "diji_cs_ab": diji_cs_ab,
            "diji_cs_bench": diji_cs_bench,
        },
    }
    yield data
    db.close()
    engine.dispose()


@pytest.fixture()
def bench_client_factory(bench_seeded):
    def _override_get_db():
        yield bench_seeded["db"]

    def make(user_key: str) -> TestClient:
        app.dependency_overrides[get_db] = _override_get_db
        user = bench_seeded["users"][user_key]
        app.dependency_overrides[get_current_user] = lambda u=user: u
        return TestClient(app)

    yield make
    app.dependency_overrides.clear()


# --- 1/2/3/4: multi-client Anna --------------------------------------------


def test_scenario_1_and_2_anna_appears_once_per_authorized_client_view_never_duplicated(
    bench_client_factory, bench_seeded
):
    client_a_id = str(bench_seeded["clients"]["a"].id)
    client_b_id = str(bench_seeded["clients"]["b"].id)

    client_view_a = bench_client_factory("client_user_a").get(f"/api/v1/staff?client_id={client_a_id}")
    client_view_b = bench_client_factory("client_user_b").get(f"/api/v1/staff?client_id={client_b_id}")

    names_a = [row["display_name"] for row in client_view_a.json()]
    names_b = [row["display_name"] for row in client_view_b.json()]
    assert names_a.count("Anna Silva") == 1
    assert names_b.count("Anna Silva") == 1

    # Not two canonical employee records: the employee_id is identical in
    # both views.
    id_in_a = next(row["employee_id"] for row in client_view_a.json() if row["display_name"] == "Anna Silva")
    id_in_b = next(row["employee_id"] for row in client_view_b.json() if row["display_name"] == "Anna Silva")
    assert id_in_a == id_in_b


def test_unfiltered_list_shows_anna_exactly_once_per_client_scoped_viewer(bench_client_factory, bench_seeded):
    """The real frontend fetches /staff with no client_id filter at all
    (client-side filtering) - this is the direct end-to-end proof for
    Task 5.2 ("client-scoped users see only their client row") without
    relying on the caller to pass client_id itself."""
    view_a = bench_client_factory("client_user_a").get("/api/v1/staff?limit=500").json()
    view_b = bench_client_factory("client_user_b").get("/api/v1/staff?limit=500").json()

    anna_rows_a = [r for r in view_a if r["display_name"] == "Anna Silva"]
    anna_rows_b = [r for r in view_b if r["display_name"] == "Anna Silva"]

    assert len(anna_rows_a) == 1
    assert anna_rows_a[0]["client_name"] == "Client A"

    assert len(anna_rows_b) == 1
    assert anna_rows_b[0]["client_name"] == "Client B"


def test_admin_unfiltered_list_shows_anna_twice_once_per_client(bench_client_factory, bench_seeded):
    view_admin = bench_client_factory("admin").get("/api/v1/staff?limit=500").json()
    anna_rows = [r for r in view_admin if r["display_name"] == "Anna Silva"]

    assert len(anna_rows) == 2
    assert {r["client_name"] for r in anna_rows} == {"Client A", "Client B"}
    assert len({r["assignment_id"] for r in anna_rows}) == 2


def test_scenario_3_duplicate_current_rows_for_anna_and_client_a_render_as_one_relationship(
    bench_client_factory, bench_seeded
):
    anna_id = str(bench_seeded["employees"]["anna"].id)

    resp = bench_client_factory("client_user_a").get(f"/api/v1/staff/{anna_id}")

    assert resp.status_code == 200
    body = resp.json()
    client_a_relationships = [
        r for r in body["client_relationships"] if r["client_id"] == str(bench_seeded["clients"]["a"].id)
    ]
    assert len(client_a_relationships) == 1


def test_scenario_4_client_a_user_cannot_obtain_anna_client_b_relationship(bench_client_factory, bench_seeded):
    anna_id = str(bench_seeded["employees"]["anna"].id)
    client_b_id = str(bench_seeded["clients"]["b"].id)

    resp = bench_client_factory("client_user_a").get(f"/api/v1/staff/{anna_id}")
    assert resp.status_code == 200
    body = resp.json()

    seen_client_ids = {r["client_id"] for r in body["client_relationships"]}
    assert client_b_id not in seen_client_ids
    assert body["client_id"] != client_b_id
    assert body["client_name"] != "Client B"

    # Explicitly requesting the Client B context for Anna must 404, not
    # leak it.
    explicit = bench_client_factory("client_user_a").get(f"/api/v1/staff/{anna_id}?client_id={client_b_id}")
    assert explicit.status_code == 404


def test_admin_and_cs_with_both_clients_see_both_of_annas_relationships(bench_client_factory, bench_seeded):
    anna_id = str(bench_seeded["employees"]["anna"].id)

    for user_key in ("admin", "diji_cs_ab"):
        resp = bench_client_factory(user_key).get(f"/api/v1/staff/{anna_id}")
        assert resp.status_code == 200
        client_names = {r["client_name"] for r in resp.json()["client_relationships"]}
        assert client_names == {"Client A", "Client B"}


# --- 5/6: Internal Bench ----------------------------------------------------


def test_scenario_5_internal_bench_employee_visible_and_labeled_for_authorized_internal_user(
    bench_client_factory, bench_seeded
):
    ben_id = str(bench_seeded["employees"]["ben"].id)

    resp = bench_client_factory("diji_cs_bench").get(f"/api/v1/staff/{ben_id}")

    assert resp.status_code == 200
    body = resp.json()
    assert body["client_name"] == "Internal Bench"
    # The frontend must label Bench from this explicit flag, never by
    # matching the client name string.
    assert body["is_internal_bench"] is True
    assert body["client_relationships"][0]["is_internal_bench"] is True

    list_resp = bench_client_factory("diji_cs_bench").get("/api/v1/staff?limit=500")
    ben_row = next(row for row in list_resp.json() if row["display_name"] == "Ben Perera")
    assert ben_row["is_internal_bench"] is True


def test_scenario_6_internal_bench_employee_never_appears_to_external_client_user(
    bench_client_factory, bench_seeded
):
    ben_id = str(bench_seeded["employees"]["ben"].id)

    for user_key in ("client_user_a", "client_user_b"):
        list_resp = bench_client_factory(user_key).get("/api/v1/staff?limit=500")
        assert "Ben Perera" not in [row["display_name"] for row in list_resp.json()]

        detail_resp = bench_client_factory(user_key).get(f"/api/v1/staff/{ben_id}")
        assert detail_resp.status_code == 404  # not found, not "forbidden" - never confirms existence


def test_scope_never_grants_bench_visibility_even_with_a_stray_client_user_relationship(bench_seeded):
    """
    Defense in depth: even if a CLIENT_USER/CLIENT_MANAGER relationship to
    the bench-flagged client existed (an admin should never grant this),
    compute_scope must still exclude it.
    """
    db = bench_seeded["db"]
    stray_user = User(entra_object_id="stray-oid", email="stray@example.com", email_normalized="stray@example.com")
    db.add(stray_user)
    db.flush()
    db.add(
        UserClientAssignment(
            user_id=stray_user.id, client_id=bench_seeded["clients"]["bench"].id, assignment_type=CLIENT_USER
        )
    )
    db.commit()

    scope = compute_scope(db, stray_user)

    assert bench_seeded["clients"]["bench"].id not in scope.visible_client_ids
    assert bench_seeded["employees"]["ben"].id not in scope.visible_employee_ids
    assert scope.client_relationships == []


# --- 7: historical assignments ----------------------------------------------


def test_scenario_7_historical_assignment_does_not_appear_in_current_view(bench_client_factory, bench_seeded):
    anna_id = str(bench_seeded["employees"]["anna"].id)

    resp = bench_client_factory("admin").get(f"/api/v1/staff/{anna_id}")

    assert resp.status_code == 200
    client_names = {r["client_name"] for r in resp.json()["client_relationships"]}
    assert "Old Client" not in client_names


# --- 8: idempotent re-sync (delegates to the existing sync integration tests) ---


def test_scenario_8_resync_does_not_duplicate_employees_or_assignments(db_session):
    from app.services.sync.orchestrator import MODE_LIVE, SyncInput, run_full_sync

    sync_input = SyncInput(
        client_rows=[{"name": "Client A", "source_key": "client-a"}],
        employee_rows=[{"bamboo_employee_id": "anna-1", "display_name": "Anna Silva", "status": "Active"}],
        assignment_rows=[
            {
                "employee_bamboo_id": "anna-1",
                "client_source_key": "client-a",
                "source_key": "anna-a-1",
                "start_date": date(2024, 1, 1),
            }
        ],
        as_of=date(2026, 8, 19),
    )

    run_full_sync(db_session, sync_input, mode=MODE_LIVE)
    run_full_sync(db_session, sync_input, mode=MODE_LIVE)

    from app.models.client import Client as ClientModel
    from app.models.employee import EmployeeClientAssignment as ECA

    assert db_session.query(Employee).filter_by(bamboo_employee_id="anna-1").count() == 1
    assert db_session.query(ClientModel).filter_by(source_key="client-a").count() == 1
    assert db_session.query(ECA).filter_by(source_key="anna-a-1").count() == 1


# --- 9: leave data attached to canonical employee across clients -----------


def test_scenario_9_leave_data_attached_to_canonical_employee_across_client_relationships(
    bench_client_factory, bench_seeded
):
    anna_id = str(bench_seeded["employees"]["anna"].id)

    balances_via_a = bench_client_factory("client_user_a").get(f"/api/v1/staff/{anna_id}/leave-balances")
    requests_via_a = bench_client_factory("client_user_a").get(f"/api/v1/staff/{anna_id}/leave-requests")

    assert balances_via_a.status_code == 200
    assert len(balances_via_a.json()) == 1
    assert requests_via_a.status_code == 200
    assert len(requests_via_a.json()) == 1
    assert requests_via_a.json()[0]["bamboo_request_id"] == "anna-req-1"

    # Same canonical employee's leave data is reachable via her OTHER
    # authorized client relationship too - it isn't split or hidden by
    # which client the leave row happened to be tagged with at sync time.
    balances_via_b = bench_client_factory("client_user_b").get(f"/api/v1/staff/{anna_id}/leave-balances")
    assert balances_via_b.status_code == 200
    assert len(balances_via_b.json()) == 1


# --- 10: search/filter/totals follow the same rules -------------------------


def test_scenario_10_totals_and_search_respect_dedupe_and_visibility(bench_client_factory, bench_seeded):
    client_a_id = str(bench_seeded["clients"]["a"].id)

    resp = bench_client_factory("client_user_a").get(f"/api/v1/staff?client_id={client_a_id}&limit=500")
    assert resp.status_code == 200
    assert resp.headers["X-Total-Count"] == "1"  # Anna once, despite the duplicate current row
    assert len(resp.json()) == 1

    search_resp = bench_client_factory("client_user_a").get(
        f"/api/v1/staff?client_id={client_a_id}&q=anna&limit=500"
    )
    assert len(search_resp.json()) == 1

    bench_search = bench_client_factory("client_user_a").get(
        f"/api/v1/staff?client_id={client_a_id}&q=ben&limit=500"
    )
    assert bench_search.json() == []  # Bench employee never surfaces even via search for an external client user
