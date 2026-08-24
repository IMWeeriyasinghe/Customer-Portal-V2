"""
Regression test proving GET /api/v1/admin/employees no longer issues one
SQL query per employee (the same N+1 pattern already fixed for GET
/api/v1/staff, found separately - live Azure Dev timing showed this
specific endpoint taking 3.3s for ~330 employees, tracing back to
current_client_for_employee being called in a loop). See
visible_client_relationships_for_employees in app/repositories/employees.py,
now reused here the same way it's used by GET /staff.
"""
from datetime import date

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
    db.add(client_a)
    db.flush()

    portal_admin = User(
        entra_object_id="admin-oid", email="admin@example.com", email_normalized="admin@example.com",
        is_portal_admin=True,
    )
    db.add(portal_admin)
    db.flush()

    for i in range(employee_count):
        emp = Employee(
            bamboo_employee_id=f"emp-{i}", first_name=f"First{i}", last_name=f"Last{i}",
            display_name=f"First{i} Last{i}", job_title="Consultant", status="Active",
        )
        db.add(emp)
        db.flush()
        db.add(EmployeeClientAssignment(
            employee_id=emp.id, client_id=client_a.id, source_key=f"emp-{i}-a", status="CURRENT",
            start_date=date(2024, 1, 1),
        ))
    db.commit()

    return engine, db, portal_admin


def _query_count_for_admin_employees(employee_count: int) -> int:
    engine, db, portal_admin = _seed(employee_count)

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

        count["n"] = 0
        response = client.get("/api/v1/admin/employees")
        assert response.status_code == 200
        assert len(response.json()) == employee_count
    finally:
        event.remove(engine, "before_cursor_execute", _on_execute)
        app.dependency_overrides.clear()
        db.close()
        engine.dispose()

    return count["n"]


def test_admin_employees_query_count_does_not_scale_with_employee_count():
    small_count = _query_count_for_admin_employees(employee_count=3)
    large_count = _query_count_for_admin_employees(employee_count=25)

    assert small_count == large_count, (
        f"Query count scaled with roster size ({small_count} for 3 employees vs "
        f"{large_count} for 25) - this is the N+1 regression this test guards against."
    )
    assert large_count <= 10, f"Expected a small constant number of queries, got {large_count}"
