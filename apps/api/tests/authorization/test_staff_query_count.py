"""
Regression test proving GET /staff no longer issues one SQL query per
visible employee (an N+1 that used to dominate its response time for any
non-trivial roster - see visible_client_relationships_for_employees in
app/repositories/employees.py, which batches the relationship lookup into
one round trip for the whole roster instead of one per employee).

Proven directly by counting executed SELECT statements via SQLAlchemy's
before_cursor_execute event, not just by asserting response correctness -
a correctness-only test would happily pass against the old N+1 code too.
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_current_user
from app.core.db import Base, get_db
from app.main import app
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.user import User


def _seed(employee_count: int):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()

    client_a = Client(name="Client A", name_normalized="clienta", source_key="client-a")
    client_b = Client(name="Client B", name_normalized="clientb", source_key="client-b")
    db.add_all([client_a, client_b])
    db.flush()

    portal_admin = User(
        entra_object_id="admin-oid", email="admin@example.com", email_normalized="admin@example.com",
        is_portal_admin=True,
    )
    db.add(portal_admin)
    db.flush()

    employees = []
    for i in range(employee_count):
        emp = Employee(
            bamboo_employee_id=f"emp-{i}", first_name=f"First{i}", last_name=f"Last{i}",
            display_name=f"First{i} Last{i}", job_title="Consultant",
        )
        db.add(emp)
        db.flush()
        # Every other employee gets a second client relationship too, so
        # the batch grouping is exercised for both single- and
        # multi-relationship employees in the same run.
        db.add(EmployeeClientAssignment(
            employee_id=emp.id, client_id=client_a.id, source_key=f"emp-{i}-a", status="CURRENT",
            start_date=date(2024, 1, 1),
        ))
        if i % 2 == 0:
            db.add(EmployeeClientAssignment(
                employee_id=emp.id, client_id=client_b.id, source_key=f"emp-{i}-b", status="CURRENT",
                start_date=date(2024, 1, 1),
            ))
        employees.append(emp)
    db.commit()

    return engine, db, portal_admin, employees


def _query_count_for_staff_list(employee_count: int) -> int:
    engine, db, portal_admin, _ = _seed(employee_count)

    count = {"n": 0}

    def _on_execute(*args, **kwargs):
        count["n"] += 1

    event.listen(engine, "before_cursor_execute", _on_execute)
    try:
        def _override_get_db():
            yield db

        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_current_user] = lambda: portal_admin
        client = TestClient(app)

        count["n"] = 0  # reset - only count queries issued by the request itself
        response = client.get("/api/v1/staff")
        assert response.status_code == 200
        assert len(response.json()) >= employee_count  # sanity: got real rows back
    finally:
        event.remove(engine, "before_cursor_execute", _on_execute)
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()

    return count["n"]


def test_staff_list_query_count_does_not_scale_with_employee_count():
    """
    The specific regression this test guards against: the relationship
    lookup used to run once per employee (visible_client_relationships_for_employee
    called in a loop), so query count scaled linearly with roster size.
    After batching (visible_client_relationships_for_employees), the query
    count for the relationship lookup is O(1) regardless of roster size -
    proven here by asserting the SAME total query count for a small and a
    much larger roster, not just "a small number" in isolation (which
    could coincidentally look small for a tiny fixture either way).
    """
    small_count = _query_count_for_staff_list(employee_count=3)
    large_count = _query_count_for_staff_list(employee_count=25)

    assert small_count == large_count, (
        f"Query count scaled with roster size ({small_count} for 3 employees vs "
        f"{large_count} for 25) - this is exactly the N+1 regression this test exists to catch."
    )
    # Also assert an absolute sane upper bound (list_visible_employees + the
    # batched relationship query + a couple of scope-computation queries) -
    # a handful, not dozens.
    assert large_count <= 10, f"Expected a small constant number of queries, got {large_count}"


@pytest.mark.parametrize("employee_count", [1, 10])
def test_staff_list_correctness_unaffected_by_batching(employee_count):
    """
    Companion correctness check alongside the query-count test above -
    every employee's relationships must still be correctly attributed to
    them, not mixed up by the batch grouping.
    """
    engine, db, portal_admin, employees = _seed(employee_count)
    try:
        def _override_get_db():
            yield db

        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_current_user] = lambda: portal_admin
        client = TestClient(app)

        response = client.get("/api/v1/staff")
        assert response.status_code == 200
        rows = response.json()

        for i, emp in enumerate(employees):
            emp_rows = [r for r in rows if r["employee_id"] == str(emp.id)]
            expected_relationship_count = 2 if i % 2 == 0 else 1
            assert len(emp_rows) == expected_relationship_count, (
                f"employee {i} expected {expected_relationship_count} rows, got {len(emp_rows)}: {emp_rows}"
            )
            client_names = {r["client_name"] for r in emp_rows}
            if i % 2 == 0:
                assert client_names == {"Client A", "Client B"}
            else:
                assert client_names == {"Client A"}
    finally:
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()
