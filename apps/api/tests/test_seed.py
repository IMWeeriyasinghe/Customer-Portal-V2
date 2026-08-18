"""Repeatable-seed test (explicit requirement): running the seed script twice
against the same database must not duplicate or fail."""
import importlib.util
import sys
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.core.db import Base

_SEED_PATH = Path(__file__).resolve().parents[3] / "database" / "seed" / "seed_dev.py"


def _load_seed_module():
    spec = importlib.util.spec_from_file_location("seed_dev", _SEED_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["seed_dev"] = module
    spec.loader.exec_module(module)
    return module


def test_seed_script_is_idempotent(monkeypatch):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    session_local = sessionmaker(bind=engine, expire_on_commit=False)

    seed = _load_seed_module()
    monkeypatch.setattr(seed, "SessionLocal", session_local)
    monkeypatch.setattr(seed, "engine", engine)

    seed.run()

    counts_first = _row_counts(session_local)
    assert counts_first["users"] == 9
    assert counts_first["clients"] == 3
    assert counts_first["employees"] == 5

    seed.run()
    counts_second = _row_counts(session_local)

    assert counts_first == counts_second


def _row_counts(session_local) -> dict[str, int]:
    from app.models import (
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

    db = session_local()
    try:
        return {
            "users": db.query(User).count(),
            "clients": db.query(Client).count(),
            "employees": db.query(Employee).count(),
            "user_client_assignments": db.query(UserClientAssignment).count(),
            "employee_client_assignments": db.query(EmployeeClientAssignment).count(),
            "manager_employee_assignments": db.query(ManagerEmployeeAssignment).count(),
            "employee_bp_assignments": db.query(EmployeeBPAssignment).count(),
            "leave_types": db.query(LeaveType).count(),
            "leave_balance_snapshots": db.query(LeaveBalanceSnapshot).count(),
            "leave_requests": db.query(LeaveRequest).count(),
            "portal_announcements": db.query(PortalAnnouncement).count(),
            "portal_preassignments": db.query(PortalPreassignment).count(),
        }
    finally:
        db.close()
