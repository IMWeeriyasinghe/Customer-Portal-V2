"""
upsert_employee_client_assignment() - client_id correction bug fix.

Real bug found via direct dev-live.db inspection: the Dijital Team/
Internal Bench classification fix created new, correctly-classified
Client rows and re-resolved affected employees onto them for every
OTHER consumer (ClientManager, leave sync's own client_id resolution),
but employee_client_assignments' own client_id was never refreshed on
an existing-source_key match, so those assignments stayed silently
pinned to the retired legacy client forever. This test proves the fix:
a resync with the same source_key but a newly-resolved client_id
corrects the existing row in place, not just once but repeatedly.
"""
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.db import Base
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.repositories.employee_client_assignments import upsert_employee_client_assignment


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    db = SessionLocal()
    yield db
    db.close()
    engine.dispose()


def _make_client(db, *, name: str, source_key: str, classification: str = "external") -> Client:
    client = Client(name=name, name_normalized=name.lower(), source_key=source_key, classification=classification)
    db.add(client)
    db.flush()
    return client


def _make_employee(db, *, bamboo_id: str) -> Employee:
    employee = Employee(
        bamboo_employee_id=bamboo_id, first_name="Synthetic", last_name=bamboo_id,
        display_name=f"Synthetic {bamboo_id}", job_title="Consultant", status="Active",
    )
    db.add(employee)
    db.flush()
    return employee


def test_resync_corrects_a_stale_client_id_on_existing_assignment(db_session):
    db = db_session
    legacy = _make_client(db, name="Dijital Team (legacy)", source_key="legacy-dt", classification="needs_review")
    canonical = _make_client(db, name="Dijital Team", source_key="dijitalteam", classification="dijital_team")
    employee = _make_employee(db, bamboo_id="e1")

    # First run (pre-fix state): resolves to the legacy client.
    assignment, created = upsert_employee_client_assignment(
        db, employee_id=employee.id, client_id=legacy.id, source_key="bamboohr:employee:e1:clientdetail:1",
    )
    assert created is True
    assert assignment.client_id == legacy.id

    # A later run correctly resolves the SAME Bamboo Client Details row
    # (same source_key) onto the new canonical client - must update the
    # existing row in place, not create a duplicate.
    assignment2, created2 = upsert_employee_client_assignment(
        db, employee_id=employee.id, client_id=canonical.id, source_key="bamboohr:employee:e1:clientdetail:1",
    )
    assert created2 is False
    assert assignment2.id == assignment.id
    assert assignment2.client_id == canonical.id

    all_rows = db.query(EmployeeClientAssignment).filter(EmployeeClientAssignment.employee_id == employee.id).all()
    assert len(all_rows) == 1
    assert all_rows[0].client_id == canonical.id


def test_client_id_correction_is_idempotent_across_repeated_resyncs(db_session):
    db = db_session
    canonical = _make_client(db, name="Dijital Team", source_key="dijitalteam", classification="dijital_team")
    employee = _make_employee(db, bamboo_id="e2")

    for _ in range(3):
        _assignment, _ = upsert_employee_client_assignment(
            db, employee_id=employee.id, client_id=canonical.id, source_key="bamboohr:employee:e2:clientdetail:9",
        )

    rows = db.query(EmployeeClientAssignment).filter(EmployeeClientAssignment.employee_id == employee.id).all()
    assert len(rows) == 1
    assert rows[0].client_id == canonical.id


def test_other_assignment_fields_still_refresh_alongside_client_id(db_session):
    db = db_session
    canonical = _make_client(db, name="Acme Corp", source_key="acme")
    employee = _make_employee(db, bamboo_id="e3")

    upsert_employee_client_assignment(
        db, employee_id=employee.id, client_id=canonical.id, source_key="k1", work_pattern="Mon-Fri",
    )
    assignment, _ = upsert_employee_client_assignment(
        db, employee_id=employee.id, client_id=canonical.id, source_key="k1", work_pattern="Tue-Sat",
    )
    assert assignment.work_pattern == "Tue-Sat"
    assert assignment.status == "CURRENT"


def test_closed_assignment_is_reopened_and_client_id_corrected_together(db_session):
    """A previously-closed assignment (source_key reappears in a later
    run) is reopened AND its client_id corrected in the same upsert -
    both the status flip and the client_id fix apply together, not just
    one of them."""
    db = db_session
    legacy = _make_client(db, name="Dijital Team (legacy)", source_key="legacy-dt2", classification="needs_review")
    canonical = _make_client(db, name="Dijital Team", source_key="dijitalteam2", classification="dijital_team")
    employee = _make_employee(db, bamboo_id="e4")

    assignment, _ = upsert_employee_client_assignment(
        db, employee_id=employee.id, client_id=legacy.id, source_key="bamboohr:employee:e4:clientdetail:5",
    )
    assignment.status = "CLOSED"
    assignment.end_date = date(2026, 1, 1)
    db.flush()

    reopened, created = upsert_employee_client_assignment(
        db, employee_id=employee.id, client_id=canonical.id, source_key="bamboohr:employee:e4:clientdetail:5",
    )
    assert created is False
    assert reopened.status == "CURRENT"
    assert reopened.end_date is None
    assert reopened.client_id == canonical.id
