"""
UAT Round 3 - Dijital Team / Internal Bench classification fix.

A single shared fixture (synthetic ids/departments only, never a real
person's name) threads a genuine Dijital Team employee, a genuine
Internal Bench employee, a normal external-client employee, an
unreconciled legacy "needs_review" employee, and a legitimate
multi-assignment employee through every consumer surface (Assigned Team
list/detail, Leave team-balances/recent-requests, Admin clients/
employees) for one Portal Admin caller, so a label disagreement between
any two surfaces would be caught here rather than needing N independent
fixtures that could quietly drift apart.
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
from app.models.assignment import CLIENT_USER, UserClientAssignment
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.leave import LeaveBalanceSnapshot, LeaveRequest, LeaveType
from app.models.user import User
from app.repositories.clients import upsert_client
from app.services.client_classification import classify_client
from app.services.scope import compute_scope

# A leave request start date that stays inside the default 90-day recent-requests window.
_recent = datetime.now(UTC).date() - timedelta(days=10)


@pytest.fixture()
def classification_seeded():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()

    dijital_team, _ = upsert_client(db, name="Dijital Team", source_key="dijitalteam")
    internal_bench, _ = upsert_client(db, name="Internal Bench", source_key="internalbench")
    external_client, _ = upsert_client(db, name="Synthetic Client Q", source_key="synthetic-client-q")
    second_client, _ = upsert_client(db, name="Synthetic Client R", source_key="synthetic-client-r")

    # The legacy ambiguous row: pre-fix data always looked like this (name
    # "Dijital Team", is_internal_bench=True) and the migration moves it
    # to classification="needs_review" with a retired source_key - this
    # fixture recreates that post-migration end state directly.
    needs_review_client = Client(
        name="Dijital Team",
        name_normalized="dijitalteam",
        source_key="dijitalteam:legacy-needs-review",
        is_internal_bench=False,
        classification="needs_review",
    )
    db.add(needs_review_client)
    db.flush()

    emp_dijital = Employee(
        bamboo_employee_id="synthetic-001", first_name="Synthetic", last_name="One",
        display_name="Synthetic One", job_title="Consultant", status="Active",
    )
    emp_bench = Employee(
        bamboo_employee_id="synthetic-002", first_name="Synthetic", last_name="Two",
        display_name="Synthetic Two", job_title="Bench Consultant", status="Active",
    )
    emp_external = Employee(
        bamboo_employee_id="synthetic-003", first_name="Synthetic", last_name="Three",
        display_name="Synthetic Three", job_title="Analyst", status="Active",
    )
    emp_needs_review = Employee(
        bamboo_employee_id="synthetic-004", first_name="Synthetic", last_name="Four",
        display_name="Synthetic Four", job_title="Unresolved Legacy Record", status="Active",
    )
    emp_multi = Employee(
        bamboo_employee_id="synthetic-005", first_name="Synthetic", last_name="Five",
        display_name="Synthetic Five", job_title="Multi-Client Consultant", status="Active",
    )
    db.add_all([emp_dijital, emp_bench, emp_external, emp_needs_review, emp_multi])
    db.flush()

    db.add_all(
        [
            EmployeeClientAssignment(
                employee_id=emp_dijital.id, client_id=dijital_team.id, source_key="a1",
                status="CURRENT", start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=emp_bench.id, client_id=internal_bench.id, source_key="a2",
                status="CURRENT", start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=emp_external.id, client_id=external_client.id, source_key="a3",
                status="CURRENT", start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=emp_needs_review.id, client_id=needs_review_client.id, source_key="a4",
                status="CURRENT", start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=emp_multi.id, client_id=external_client.id, source_key="a5",
                status="CURRENT", start_date=date(2024, 1, 1),
            ),
            EmployeeClientAssignment(
                employee_id=emp_multi.id, client_id=second_client.id, source_key="a6",
                status="CURRENT", start_date=date(2024, 6, 1),
            ),
        ]
    )

    leave_type = LeaveType(bamboo_type_id="88", name="Leave", units="hours")
    db.add(leave_type)
    db.flush()
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp_dijital.id, client_id=dijital_team.id, leave_type_id=leave_type.id,
            as_of_date=date(2026, 8, 19), balance=40.0, used_year_to_date=8.0, units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.add(
        LeaveRequest(
            employee_id=emp_bench.id, client_id=internal_bench.id, leave_type_id=leave_type.id,
            bamboo_request_id="synthetic-req-1", status="approved",
            # Relative to today: /leave/recent-requests only returns the last 90 days by default.
            start_date=_recent, end_date=_recent + timedelta(days=1), amount=16.0, units="hours",
        )
    )

    admin = User(
        entra_object_id="admin-oid", email="admin@example.com",
        email_normalized="admin@example.com", is_portal_admin=True,
    )
    db.add(admin)
    db.commit()

    data = {
        "db": db,
        "clients": {
            "dijital_team": dijital_team,
            "internal_bench": internal_bench,
            "external": external_client,
            "second": second_client,
            "needs_review": needs_review_client,
        },
        "employees": {
            "dijital": emp_dijital, "bench": emp_bench, "external": emp_external,
            "needs_review": emp_needs_review, "multi": emp_multi,
        },
        "admin": admin,
    }
    yield data
    db.close()
    engine.dispose()


@pytest.fixture()
def admin_client(classification_seeded):
    def _override_get_db():
        yield classification_seeded["db"]

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_current_user] = lambda: classification_seeded["admin"]
    yield TestClient(app)
    app.dependency_overrides.clear()


# --- classify_client() is the single source of truth ------------------------


def test_classify_client_never_aliases_dijital_team_and_internal_bench(classification_seeded):
    clients = classification_seeded["clients"]
    assert classify_client(clients["dijital_team"]) == "dijital_team"
    assert classify_client(clients["internal_bench"]) == "internal_bench"
    assert classify_client(clients["external"]) == "external"
    assert classify_client(clients["needs_review"]) == "needs_review"

    # is_internal_bench stays strictly in sync - never True for anything
    # other than a confirmed internal_bench row.
    assert clients["dijital_team"].is_internal_bench is False
    assert clients["internal_bench"].is_internal_bench is True
    assert clients["needs_review"].is_internal_bench is False


def test_upsert_client_never_overwrites_a_needs_review_row(classification_seeded):
    db = classification_seeded["db"]
    # A sync upsert matching the SAME retired source_key (should not
    # normally happen post-migration, but is asserted here as a
    # defense-in-depth guarantee) must not silently reclassify it.
    client, created = upsert_client(db, name="Dijital Team", source_key="dijitalteam:legacy-needs-review")
    assert created is False
    assert client.classification == "needs_review"
    assert client.is_internal_bench is False


def test_upsert_client_reuses_existing_singleton_instead_of_creating_a_second_dijital_team(classification_seeded):
    """A future sync that resolves 'Dijital Team' under a different
    source_key than the existing canonical row (e.g. a different Bamboo
    export shape) must reuse the existing dijital_team row, never create
    a second one - the actual recreation-prevention guarantee."""
    db = classification_seeded["db"]
    canonical = classification_seeded["clients"]["dijital_team"]

    client, created = upsert_client(db, name="Dijital Team", source_key="a-completely-different-source-key")
    assert created is False
    assert client.id == canonical.id

    dijital_rows = db.query(Client).filter(Client.classification == "dijital_team").all()
    assert len(dijital_rows) == 1


def test_upsert_client_reuses_existing_internal_bench_singleton_too(classification_seeded):
    db = classification_seeded["db"]
    canonical = classification_seeded["clients"]["internal_bench"]

    client, created = upsert_client(db, name="Internal Bench", source_key="another-different-source-key")
    assert created is False
    assert client.id == canonical.id

    bench_rows = db.query(Client).filter(Client.classification == "internal_bench").all()
    assert len(bench_rows) == 1


def test_upsert_client_never_reuses_a_needs_review_row_as_the_singleton(classification_seeded):
    """The retired legacy row must never be picked up by the singleton
    reuse path even though it shares the same name - only a live
    (non-needs_review) dijital_team row is a valid reuse target."""
    db = classification_seeded["db"]
    canonical = classification_seeded["clients"]["dijital_team"]

    client, created = upsert_client(db, name="Dijital Team", source_key="yet-another-source-key")
    assert client.id == canonical.id
    assert client.classification == "dijital_team"
    assert created is False


def test_sync_clients_stage_counts_a_prevented_duplicate_singleton(classification_seeded):
    from app.services.sync.stages import sync_clients_stage

    db = classification_seeded["db"]
    result = sync_clients_stage(
        db, [{"name": "Dijital Team", "source_key": "a-completely-different-source-key"}]
    )
    assert result["duplicate_singletons_prevented"] == 1
    assert result["created"] == 0


def test_sync_clients_stage_never_counts_an_ordinary_client_update_as_prevented(classification_seeded):
    from app.services.sync.stages import sync_clients_stage

    db = classification_seeded["db"]
    result = sync_clients_stage(db, [{"name": "Synthetic Client Q", "source_key": "synthetic-client-q"}])
    assert result["duplicate_singletons_prevented"] == 0
    assert result["updated"] == 1


def test_needs_review_client_excluded_from_external_role_visibility(classification_seeded):
    db = classification_seeded["db"]
    stray = User(entra_object_id="stray-oid", email="stray@example.com", email_normalized="stray@example.com")
    db.add(stray)
    db.flush()
    db.add(
        UserClientAssignment(
            user_id=stray.id, client_id=classification_seeded["clients"]["needs_review"].id,
            assignment_type=CLIENT_USER,
        )
    )
    db.commit()

    scope = compute_scope(db, stray)
    assert classification_seeded["clients"]["needs_review"].id not in scope.visible_client_ids
    assert scope.client_relationships == []


# --- consumer re-verification: every surface agrees ------------------------


def test_assigned_team_list_and_detail_agree_with_the_classifier(admin_client, classification_seeded):
    list_resp = admin_client.get("/api/v1/staff?limit=500")
    assert list_resp.status_code == 200
    rows_by_name = {row["display_name"]: row for row in list_resp.json()}

    assert rows_by_name["Synthetic One"]["classification"] == "dijital_team"
    assert rows_by_name["Synthetic One"]["is_internal_bench"] is False
    assert rows_by_name["Synthetic Two"]["classification"] == "internal_bench"
    assert rows_by_name["Synthetic Two"]["is_internal_bench"] is True
    assert rows_by_name["Synthetic Three"]["classification"] == "external"
    assert rows_by_name["Synthetic Four"]["classification"] == "needs_review"
    assert rows_by_name["Synthetic Four"]["is_internal_bench"] is False

    dijital_id = rows_by_name["Synthetic One"]["employee_id"]
    detail_resp = admin_client.get(f"/api/v1/staff/{dijital_id}")
    assert detail_resp.json()["classification"] == "dijital_team"
    assert detail_resp.json()["client_relationships"][0]["classification"] == "dijital_team"


def test_multi_assignment_employee_no_double_count_no_aliasing(admin_client, classification_seeded):
    multi_id = str(classification_seeded["employees"]["multi"].id)
    resp = admin_client.get(f"/api/v1/staff/{multi_id}")
    assert resp.status_code == 200
    body = resp.json()
    classifications = {r["classification"] for r in body["client_relationships"]}
    assert classifications == {"external"}
    assert len(body["client_relationships"]) == 2


# --- Task 5: one visible list row per employee-client assignment -----------


def test_multi_client_employee_produces_one_row_per_assignment_for_admin(admin_client, classification_seeded):
    multi_id = str(classification_seeded["employees"]["multi"].id)
    resp = admin_client.get("/api/v1/staff?limit=500")
    assert resp.status_code == 200
    rows = [r for r in resp.json() if r["employee_id"] == multi_id]

    assert len(rows) == 2
    client_names = {r["client_name"] for r in rows}
    assert client_names == {"Synthetic Client Q", "Synthetic Client R"}
    # Each row carries a distinct assignment_id - never the same row key
    # for two different client rows of the same employee.
    assignment_ids = {r["assignment_id"] for r in rows}
    assert len(assignment_ids) == 2
    assert all(aid is not None for aid in assignment_ids)


def test_single_client_employee_still_produces_exactly_one_row(admin_client, classification_seeded):
    dijital_id = str(classification_seeded["employees"]["dijital"].id)
    resp = admin_client.get("/api/v1/staff?limit=500")
    rows = [r for r in resp.json() if r["employee_id"] == dijital_id]
    assert len(rows) == 1
    assert rows[0]["client_name"] == "Dijital Team"


def test_client_id_filter_narrows_a_multi_client_employee_to_one_row(admin_client, classification_seeded):
    second_client_id = str(classification_seeded["clients"]["second"].id)
    multi_id = str(classification_seeded["employees"]["multi"].id)

    resp = admin_client.get(f"/api/v1/staff?client_id={second_client_id}&limit=500")
    rows = [r for r in resp.json() if r["employee_id"] == multi_id]
    assert len(rows) == 1
    assert rows[0]["client_name"] == "Synthetic Client R"


# --- Task 6: the detail panel is assignment-specific, not employee-wide ----


def test_detail_scoped_to_one_client_returns_only_that_relationship(admin_client, classification_seeded):
    multi_id = str(classification_seeded["employees"]["multi"].id)
    external_client_id = str(classification_seeded["clients"]["external"].id)

    resp = admin_client.get(f"/api/v1/staff/{multi_id}?client_id={external_client_id}")
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["client_relationships"]) == 1
    assert body["client_relationships"][0]["client_id"] == external_client_id
    assert body["client_id"] == external_client_id
    assert body["client_name"] == "Synthetic Client Q"


def test_detail_scoped_to_the_other_client_returns_only_that_one(admin_client, classification_seeded):
    multi_id = str(classification_seeded["employees"]["multi"].id)
    second_client_id = str(classification_seeded["clients"]["second"].id)

    resp = admin_client.get(f"/api/v1/staff/{multi_id}?client_id={second_client_id}")
    body = resp.json()
    assert len(body["client_relationships"]) == 1
    assert body["client_relationships"][0]["client_id"] == second_client_id
    # Never leaks the OTHER client relationship, even for a Portal Admin
    # (Task 6: "This is a deliberate demo/privacy simplification and
    # must apply even for Admin presentation").
    assert "Synthetic Client Q" not in [r["client_name"] for r in body["client_relationships"]]


def test_detail_without_client_id_keeps_full_list_for_backward_compatibility(admin_client, classification_seeded):
    multi_id = str(classification_seeded["employees"]["multi"].id)
    resp = admin_client.get(f"/api/v1/staff/{multi_id}")
    body = resp.json()
    assert len(body["client_relationships"]) == 2


def test_leave_endpoints_agree_with_the_classifier(admin_client):
    balances = admin_client.get("/api/v1/leave/team-balances")
    assert balances.status_code == 200
    by_name = {row["employee_name"]: row for row in balances.json()}
    assert by_name["Synthetic One"]["classification"] == "dijital_team"

    requests = admin_client.get("/api/v1/leave/recent-requests")
    assert requests.status_code == 200
    req_by_name = {row["employee_name"]: row for row in requests.json()}
    assert req_by_name["Synthetic Two"]["classification"] == "internal_bench"
    assert req_by_name["Synthetic Two"]["is_internal_bench"] is True


def test_admin_client_and_employee_lists_agree_with_the_classifier(admin_client):
    clients_resp = admin_client.get("/api/v1/admin/clients")
    assert clients_resp.status_code == 200
    by_name = {row["name"]: row for row in clients_resp.json()}
    assert by_name["Dijital Team"]["classification"] in ("dijital_team", "needs_review")
    assert by_name["Internal Bench"]["classification"] == "internal_bench"
    # Exactly one row must be the reconciled "dijital_team" row, distinct
    # from the retired "needs_review" legacy row - both are named
    # "Dijital Team" in this fixture (mirroring real post-migration data)
    # so classification, not name, must be what a caller keys off.
    dijital_named = [row for row in clients_resp.json() if row["name"] == "Dijital Team"]
    classifications = {row["classification"] for row in dijital_named}
    assert classifications == {"dijital_team", "needs_review"}
    assert "internal_bench" not in classifications

    employees_resp = admin_client.get("/api/v1/admin/employees")
    assert employees_resp.status_code == 200
    emp_by_name = {row["display_name"]: row for row in employees_resp.json()}
    assert emp_by_name["Synthetic One"]["classification"] == "dijital_team"
    assert emp_by_name["Synthetic Four"]["classification"] == "needs_review"
