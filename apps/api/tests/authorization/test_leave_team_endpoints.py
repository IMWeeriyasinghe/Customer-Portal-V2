"""Team-level Leave Management Dashboard endpoints - one bulk fetch each, correct scope isolation."""
from datetime import UTC, date, datetime

from app.models import LeaveBalanceSnapshot, LeaveType


def _add_second_leave_type(db):
    toil = LeaveType(bamboo_type_id="99", name="TOIL", units="hours")
    db.add(toil)
    db.flush()
    return toil


def test_team_balances_requires_authentication(client_factory):
    assert client_factory(None).get("/api/v1/leave/team-balances").status_code == 401


def test_falls_back_to_first_last_name_when_display_name_is_blank(client_factory, seeded):
    """Real Bamboo data can have a blank display_name - never show '' instead of a name."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    emp_a1.display_name = ""
    emp_a1.first_name = "Nadia"
    emp_a1.last_name = "Silva"
    db.commit()

    client = client_factory("client_user_a")

    balances_body = client.get("/api/v1/leave/team-balances").json()
    row = next(r for r in balances_body if r["employee_id"] == str(emp_a1.id))
    assert row["employee_name"] == "Nadia Silva"

    requests_body = client.get("/api/v1/leave/recent-requests").json()
    req_row = next(r for r in requests_body if r["employee_id"] == str(emp_a1.id))
    assert req_row["employee_name"] == "Nadia Silva"


def test_falls_back_to_email_when_display_name_and_names_are_all_blank(client_factory, seeded):
    """Third tier of the shared fallback (app/services/display_name.py) -
    never 'None None' or a bare space when only an email is available."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    emp_a1.display_name = ""
    emp_a1.first_name = ""
    emp_a1.last_name = ""
    emp_a1.work_email = "nadia.silva@example.com"
    db.commit()

    client = client_factory("client_user_a")

    balances_body = client.get("/api/v1/leave/team-balances").json()
    row = next(r for r in balances_body if r["employee_id"] == str(emp_a1.id))
    assert row["employee_name"] == "nadia.silva@example.com"

    requests_body = client.get("/api/v1/leave/recent-requests").json()
    req_row = next(r for r in requests_body if r["employee_id"] == str(emp_a1.id))
    assert req_row["employee_name"] == "nadia.silva@example.com"


def test_falls_back_to_unnamed_employee_when_nothing_is_available(client_factory, seeded):
    """Final defensive tier - never blank, never 'None None', never a bare space."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    emp_a1.display_name = ""
    emp_a1.first_name = ""
    emp_a1.last_name = ""
    emp_a1.work_email = ""
    db.commit()

    client = client_factory("client_user_a")

    balances_body = client.get("/api/v1/leave/team-balances").json()
    row = next(r for r in balances_body if r["employee_id"] == str(emp_a1.id))
    assert row["employee_name"] == "Unnamed employee"

    requests_body = client.get("/api/v1/leave/recent-requests").json()
    req_row = next(r for r in requests_body if r["employee_id"] == str(emp_a1.id))
    assert req_row["employee_name"] == "Unnamed employee"


def test_has_photo_reflects_employee_photo_url(client_factory, seeded):
    """Leave's avatars must wire up to the same has_photo signal StaffTable
    uses, not a hard-coded False (UAT remediation Gate 3 item 3)."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    emp_a1.photo_url = "https://bamboo.example/photo.jpg"
    db.commit()

    client = client_factory("client_user_a")

    balances_row = next(
        r for r in client.get("/api/v1/leave/team-balances").json() if r["employee_id"] == str(emp_a1.id)
    )
    assert balances_row["has_photo"] is True

    requests_row = next(
        r for r in client.get("/api/v1/leave/recent-requests").json() if r["employee_id"] == str(emp_a1.id)
    )
    assert requests_row["has_photo"] is True


def test_team_balances_groups_by_employee_with_all_types(client_factory, seeded):
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    client_a = seeded["clients"]["a"]
    leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == "88").first()
    toil = _add_second_leave_type(db)
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp_a1.id,
            client_id=client_a.id,
            leave_type_id=toil.id,
            as_of_date=date(2026, 8, 18),
            balance=-5.0,
            used_year_to_date=10.0,
            units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.commit()

    client = client_factory("client_user_a")
    body = client.get("/api/v1/leave/team-balances").json()
    row = next(r for r in body if r["employee_id"] == str(emp_a1.id))

    type_names = {b["leave_type_name"] for b in row["balances"]}
    assert type_names == {leave_type.name, "TOIL"}
    toil_balance = next(b for b in row["balances"] if b["leave_type_name"] == "TOIL")
    assert toil_balance["balance"] == -5.0


def test_team_balances_uses_only_the_latest_snapshot_per_type(client_factory, seeded):
    """Two snapshot dates for the same employee+type - only the newer one should appear."""
    db = seeded["db"]
    emp_a1 = seeded["employees"]["a1"]
    client_a = seeded["clients"]["a"]
    leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == "88").first()
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp_a1.id,
            client_id=client_a.id,
            leave_type_id=leave_type.id,
            as_of_date=date(2026, 9, 1),
            balance=99.0,
            used_year_to_date=1.0,
            units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.commit()

    client = client_factory("client_user_a")
    body = client.get("/api/v1/leave/team-balances").json()
    row = next(r for r in body if r["employee_id"] == str(emp_a1.id))
    matching = [b for b in row["balances"] if b["leave_type_name"] == leave_type.name]

    assert len(matching) == 1
    assert matching[0]["balance"] == 99.0


def test_team_balances_never_includes_an_out_of_scope_employee(client_factory, seeded):
    client = client_factory("client_user_a")
    body = client.get("/api/v1/leave/team-balances").json()
    out_of_scope_id = str(seeded["employees"]["c1"].id)
    assert all(r["employee_id"] != out_of_scope_id for r in body)


def test_recent_requests_requires_authentication(client_factory):
    assert client_factory(None).get("/api/v1/leave/recent-requests").status_code == 401


def test_recent_requests_computes_inclusive_duration_days(client_factory, seeded):
    client = client_factory("client_user_a")
    body = client.get("/api/v1/leave/recent-requests").json()
    row = next(r for r in body if r["bamboo_request_id"] == "req-a1-1")
    # seeded request: 2026-09-01 to 2026-09-02 inclusive = 2 days
    assert row["duration_days"] == 2
    assert row["employee_name"] == "Nadia Silva"
    assert row["client_name"] == "Acme Corp"


def test_recent_requests_never_includes_an_out_of_scope_employee(client_factory, seeded):
    client = client_factory("client_user_a")
    body = client.get("/api/v1/leave/recent-requests").json()
    out_of_scope_id = str(seeded["employees"]["c1"].id)
    assert all(r["employee_id"] != out_of_scope_id for r in body)


def test_portal_admin_sees_every_employee_with_a_balance(client_factory, seeded):
    """Only a1 has a seeded balance in conftest; admin sees c1's new one too, a scoped user doesn't."""
    db = seeded["db"]
    client_c = seeded["clients"]["c"]
    emp_c1 = seeded["employees"]["c1"]
    leave_type = db.query(LeaveType).filter(LeaveType.bamboo_type_id == "88").first()
    db.add(
        LeaveBalanceSnapshot(
            employee_id=emp_c1.id,
            client_id=client_c.id,
            leave_type_id=leave_type.id,
            as_of_date=date(2026, 8, 18),
            balance=10.0,
            used_year_to_date=0.0,
            units="hours",
            retrieved_at=datetime.now(UTC),
        )
    )
    db.commit()

    admin_body = client_factory("admin").get("/api/v1/leave/team-balances").json()
    admin_ids = {r["employee_id"] for r in admin_body}
    assert str(emp_c1.id) in admin_ids
    assert str(seeded["employees"]["a1"].id) in admin_ids

    scoped_body = client_factory("client_user_a").get("/api/v1/leave/team-balances").json()
    scoped_ids = {r["employee_id"] for r in scoped_body}
    assert str(emp_c1.id) not in scoped_ids
