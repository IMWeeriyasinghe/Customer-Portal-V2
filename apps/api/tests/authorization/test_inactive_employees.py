"""
UAT remediation (Gate 2 item 1.3 / docs/qa/CORE_UI_DATA_ISSUES.md #1): an
employee whose Employee.status is not the canonical "Active" value must
never appear in the Assigned Team listing, the staff detail/photo/leave
endpoints, or the Leave dashboard's team-facing bulk endpoints - for
anyone, including a Portal Admin, and with no "show inactive" escape
hatch.
"""


def test_inactive_employee_is_excluded_from_staff_listing(seeded, client_factory):
    seeded["employees"]["a2"].status = "Inactive"
    seeded["db"].commit()

    admin = client_factory("admin")
    names = {row["display_name"] for row in admin.get("/api/v1/staff").json()}

    assert "Tharindu Perera" not in names  # a2, now inactive
    assert "Nadia Silva" in names  # a1, still active


def test_inactive_employee_detail_photo_and_leave_endpoints_404(seeded, client_factory):
    inactive_id = seeded["employees"]["a2"].id
    seeded["employees"]["a2"].status = "Inactive"
    seeded["db"].commit()

    admin = client_factory("admin")

    assert admin.get(f"/api/v1/staff/{inactive_id}").status_code == 404
    assert admin.get(f"/api/v1/staff/{inactive_id}/photo").status_code == 404
    assert admin.get(f"/api/v1/staff/{inactive_id}/leave-balances").status_code == 404
    assert admin.get(f"/api/v1/staff/{inactive_id}/leave-requests").status_code == 404


def test_inactive_employee_excluded_from_leave_team_endpoints(seeded, client_factory):
    # a1 is the employee with the seeded leave balance/request fixture rows.
    seeded["employees"]["a1"].status = "Inactive"
    seeded["db"].commit()

    admin = client_factory("admin")

    balances = admin.get("/api/v1/leave/team-balances").json()
    assert all(row["employee_id"] != str(seeded["employees"]["a1"].id) for row in balances)

    requests = admin.get("/api/v1/leave/recent-requests").json()
    assert all(row["employee_id"] != str(seeded["employees"]["a1"].id) for row in requests)


def test_unrecognized_status_value_is_treated_as_inactive_not_active(seeded, client_factory):
    # A garbage/unexpected status string must never be treated as active by
    # accident - app/services/employee_status.py's normalize step maps
    # anything unrecognized to "Unknown", which is excluded just like a
    # real Inactive/Terminated value.
    seeded["employees"]["a2"].status = "OnLeaveOfAbsence"
    seeded["db"].commit()

    admin = client_factory("admin")
    names = {row["display_name"] for row in admin.get("/api/v1/staff").json()}

    assert "Tharindu Perera" not in names
