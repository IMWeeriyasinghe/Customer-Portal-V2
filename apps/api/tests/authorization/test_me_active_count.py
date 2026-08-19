"""
/api/v1/me's visible_employee_count (UAT remediation round 2, item 1): the
only two employee-count sites left in the backend that weren't already
active-status-filtered. Confirms the fix for both the Portal Admin branch
(raw Employee count) and the non-admin branch (scope.visible_employee_ids,
which is assignment-relationship-derived and can include a BambooHR-
inactive employee whose EmployeeClientAssignment row is still CURRENT).
"""


def test_portal_admin_count_excludes_inactive_employees(seeded, client_factory):
    seeded["employees"]["a2"].status = "Inactive"
    seeded["db"].commit()

    admin = client_factory("admin")
    body = admin.get("/api/v1/me").json()

    assert body["visible_employee_count"] == len(seeded["employees"]) - 1


def test_non_admin_scoped_count_excludes_inactive_employees(seeded, client_factory):
    # a1 and a2 are both Client A employees, visible to client_user_a.
    seeded["employees"]["a2"].status = "Inactive"
    seeded["db"].commit()

    client = client_factory("client_user_a")
    body = client.get("/api/v1/me").json()

    assert body["visible_employee_count"] == 1


def test_unknown_status_employee_is_not_counted_as_active(seeded, client_factory):
    seeded["employees"]["a2"].status = "SomeGarbageValue"
    seeded["db"].commit()

    admin = client_factory("admin")
    body = admin.get("/api/v1/me").json()

    assert body["visible_employee_count"] == len(seeded["employees"]) - 1
