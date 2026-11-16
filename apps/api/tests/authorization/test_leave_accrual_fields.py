"""
Backlog #2 (TOIL and leave accruals displayed): BambooHR's accrual metrics
are returned on the existing, already-scoped leave endpoints - never on a
new endpoint, never to an out-of-scope caller, never fabricated as 0 when
not synced, and Adjustments (internal) is never exposed.
"""
from datetime import UTC, date, datetime

from app.models import LeaveBalanceSnapshot, LeaveType

_ACCRUAL_KEYS = ("time_accrued", "available_balance", "time_scheduled", "balance_effective_date")


def _add_accrual_snapshot(seeded, *, type_id="88", name="Leave"):
    db = seeded["db"]
    emp = seeded["employees"]["a1"]
    leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == type_id).first()
    if leave_type is None:
        leave_type = LeaveType(bamboo_type_id=type_id, name=name, units="hours")
        db.add(leave_type)
        db.flush()
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp.id,
            client_id=seeded["clients"]["a"].id,
            leave_type_id=leave_type.id,
            as_of_date=date(2026, 9, 1),
            balance=12.5,
            used_year_to_date=4.0,
            units="hours",
            retrieved_at=datetime.now(UTC),
            time_accrued=16.5,
            available_balance=9.0,
            time_scheduled=3.5,
            adjustments=-1.0,
            balance_effective_date=date(2026, 8, 31),
        )
    )
    db.commit()
    return emp


def test_staff_leave_balances_return_accrual_fields_and_never_adjustments(client_factory, seeded):
    emp = _add_accrual_snapshot(seeded, type_id="86", name="TOIL")
    body = client_factory("client_user_a").get(f"/api/v1/staff/{emp.id}/leave-balances").json()
    toil = next(b for b in body if b["leave_type_name"] == "TOIL")
    assert toil["time_accrued"] == 16.5
    assert toil["available_balance"] == 9.0
    assert toil["time_scheduled"] == 3.5
    assert toil["balance_effective_date"] == "2026-08-31"
    assert toil["units"] == "hours"
    assert all("adjustments" not in b for b in body)


def test_snapshot_without_accrual_data_returns_null_never_zero(client_factory, seeded):
    """The seeded pre-migration-shaped snapshot (no accrual values) reads back as null."""
    emp = seeded["employees"]["a1"]
    body = client_factory("client_user_a").get(f"/api/v1/staff/{emp.id}/leave-balances").json()
    leave = next(b for b in body if b["leave_type_name"] == "Leave")
    for key in _ACCRUAL_KEYS:
        assert leave[key] is None, key


def test_team_balances_return_accrual_fields_for_in_scope_employee(client_factory, seeded):
    emp = _add_accrual_snapshot(seeded)
    body = client_factory("client_user_a").get("/api/v1/leave/team-balances").json()
    row = next(r for r in body if r["employee_id"] == str(emp.id))
    leave = next(b for b in row["balances"] if b["leave_type_name"] == "Leave")
    assert leave["balance"] == 12.5
    assert leave["time_accrued"] == 16.5
    assert leave["available_balance"] == 9.0
    assert leave["time_scheduled"] == 3.5
    assert leave["as_of_date"] == "2026-09-01"
    assert "adjustments" not in leave


def test_team_balances_never_include_out_of_scope_employee_accruals(client_factory, seeded):
    _add_accrual_snapshot(seeded)
    out_of_scope = str(seeded["employees"]["c1"].id)
    body = client_factory("client_user_a").get("/api/v1/leave/team-balances").json()
    assert all(r["employee_id"] != out_of_scope for r in body)
