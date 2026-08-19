"""
Functional tests for scripts/reconcile_dijital_team_classification.py,
run as a subprocess against a throwaway sqlite file - mirrors how
test_cleanup_inactive_employees-style scripts are actually invoked in
practice (via --database-url), so these tests exercise the real CLI
entrypoint, not just its internals.
"""
import json
import subprocess
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.models.client import Client
from app.models.employee import Employee, EmployeeClientAssignment
from app.models.user import User

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "reconcile_dijital_team_classification.py"


def _make_db(tmp_path: Path) -> str:
    db_path = tmp_path / "scratch.db"
    url = f"sqlite:///{db_path}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    needs_review = Client(
        name="Dijital Team", name_normalized="dijitalteam", source_key="dijitalteam:legacy-needs-review",
        is_internal_bench=False, classification="needs_review",
    )
    db.add(needs_review)
    db.flush()

    emp_evidence_bench = Employee(
        bamboo_employee_id="rec-001", display_name="Synthetic Rec One", status="Active",
    )
    emp_evidence_dijital = Employee(
        bamboo_employee_id="rec-002", display_name="Synthetic Rec Two", status="Active",
    )
    emp_no_evidence = Employee(
        bamboo_employee_id="rec-003", display_name="Synthetic Rec Three", status="Active",
    )
    db.add_all([emp_evidence_bench, emp_evidence_dijital, emp_no_evidence])
    db.flush()

    db.add_all(
        [
            EmployeeClientAssignment(
                employee_id=emp_evidence_bench.id, client_id=needs_review.id, source_key="rec-001-a",
                status="CURRENT",
            ),
            EmployeeClientAssignment(
                employee_id=emp_evidence_dijital.id, client_id=needs_review.id, source_key="rec-002-a",
                status="CURRENT",
            ),
            EmployeeClientAssignment(
                employee_id=emp_no_evidence.id, client_id=needs_review.id, source_key="rec-003-a",
                status="CURRENT",
            ),
        ]
    )

    admin = User(
        entra_object_id="admin-oid", email="admin@example.com", email_normalized="admin@example.com",
        is_portal_admin=True,
    )
    db.add(admin)
    db.commit()
    db.close()
    return url


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True, text=True, cwd=str(SCRIPT.parents[1]),
    )


def test_report_only_mode_without_source_file_never_reclassifies(tmp_path):
    url = _make_db(tmp_path)
    result = _run("--database-url", url)
    assert result.returncode == 0
    assert "no authoritative source evidence available" in result.stdout
    assert "3 employee(s) currently on a needs_review" in result.stdout
    assert "0 of 3 employee(s) have sufficient evidence" in result.stdout
    assert "left unchanged - no source evidence" in result.stdout


def test_dry_run_with_source_file_proposes_without_writing(tmp_path):
    url = _make_db(tmp_path)
    source_file = tmp_path / "source.json"
    source_file.write_text(
        json.dumps(
            {
                "rec-001": {"department": "Internal Bench", "explicit_client_field": ""},
                "rec-002": {"department": "", "explicit_client_field": "Dijital Team"},
            }
        ),
        encoding="utf-8",
    )

    result = _run("--database-url", url, "--source-file", str(source_file))
    assert result.returncode == 0
    assert "rec-001: needs_review -> internal_bench" in result.stdout
    assert "rec-002: needs_review -> dijital_team" in result.stdout
    assert "rec-003: needs_review -> needs_review" in result.stdout
    assert "DRY RUN - no changes made" in result.stdout

    engine = create_engine(url)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    # No new client rows or assignment changes were written in dry-run.
    assert db.query(Client).count() == 1
    assert db.query(EmployeeClientAssignment).filter_by(status="CLOSED").count() == 0
    db.close()


def test_apply_creates_distinct_client_rows_and_closes_old_assignment(tmp_path):
    url = _make_db(tmp_path)
    source_file = tmp_path / "source.json"
    source_file.write_text(
        json.dumps(
            {
                "rec-001": {"department": "Internal Bench", "explicit_client_field": ""},
                "rec-002": {"department": "", "explicit_client_field": "Dijital Team"},
            }
        ),
        encoding="utf-8",
    )

    result = _run("--database-url", url, "--source-file", str(source_file), "--apply")
    assert result.returncode == 0
    assert "APPLIED" in result.stdout

    engine = create_engine(url)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()

    # The legacy needs_review row is untouched - never renamed/reused.
    legacy = db.query(Client).filter_by(source_key="dijitalteam:legacy-needs-review").one()
    assert legacy.classification == "needs_review"

    bench_client = db.query(Client).filter_by(classification="internal_bench").one()
    dijital_client = db.query(Client).filter_by(classification="dijital_team").one()
    assert bench_client.id != dijital_client.id != legacy.id

    rec001 = db.query(Employee).filter_by(bamboo_employee_id="rec-001").one()
    rec002 = db.query(Employee).filter_by(bamboo_employee_id="rec-002").one()
    rec003 = db.query(Employee).filter_by(bamboo_employee_id="rec-003").one()

    def current_client_id(employee_id):
        row = (
            db.query(EmployeeClientAssignment)
            .filter_by(employee_id=employee_id, status="CURRENT")
            .one()
        )
        return row.client_id

    assert current_client_id(rec001.id) == bench_client.id
    assert current_client_id(rec002.id) == dijital_client.id
    # No evidence supplied for rec-003 - it must remain on the legacy
    # needs_review row, never guessed into either bucket.
    assert current_client_id(rec003.id) == legacy.id

    # The old CURRENT row for rec-001/rec-002 was closed, not deleted.
    assert db.query(EmployeeClientAssignment).filter_by(source_key="rec-001-a", status="CLOSED").count() == 1
    assert db.query(EmployeeClientAssignment).filter_by(source_key="rec-002-a", status="CLOSED").count() == 1
    db.close()
