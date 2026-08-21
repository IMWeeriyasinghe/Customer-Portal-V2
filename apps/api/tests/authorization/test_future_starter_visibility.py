"""
Future starter authorization/visibility (Task 4): Portal Admin sees every
eligible future starter; a client-scoped user sees one only if they have
an authorized relationship to their client (never - since no Client
Details assignment exists yet for an unstarted hire - which is itself
the correct, conservative behavior: never expose an unassigned future
starter to an unrelated client).
"""
from app.models.employee import Employee


def _make_future_starter(seeded, *, bamboo_id: str = "future-1") -> Employee:
    employee = Employee(
        bamboo_employee_id=bamboo_id, first_name="Future", last_name="Starter",
        display_name="Future Starter", job_title="", status="Inactive",
        employment_lifecycle_state="FUTURE_STARTER",
    )
    seeded["db"].add(employee)
    seeded["db"].commit()
    return employee


def test_portal_admin_sees_future_starter_in_staff_list(client_factory, seeded):
    _make_future_starter(seeded)
    client = client_factory("admin")

    body = client.get("/api/v1/staff?limit=500").json()
    rows = [r for r in body if r["display_name"] == "Future Starter"]
    assert len(rows) == 1
    assert rows[0]["employment_lifecycle_state"] == "FUTURE_STARTER"


def test_portal_admin_can_open_future_starter_detail(client_factory, seeded):
    employee = _make_future_starter(seeded)
    client = client_factory("admin")

    resp = client.get(f"/api/v1/staff/{employee.id}")
    assert resp.status_code == 200
    assert resp.json()["employment_lifecycle_state"] == "FUTURE_STARTER"


def test_client_scoped_user_never_sees_an_unassigned_future_starter(client_factory, seeded):
    """No Client Details assignment exists yet for a future starter, so a
    client-scoped user (who is only ever granted visibility via a client
    relationship) correctly never sees them - the conservative, safe
    default the requirement explicitly calls for."""
    _make_future_starter(seeded)
    client = client_factory("client_user_a")

    body = client.get("/api/v1/staff?limit=500").json()
    assert all(r["display_name"] != "Future Starter" for r in body)


def test_client_scoped_user_gets_404_for_a_future_starter_detail(client_factory, seeded):
    employee = _make_future_starter(seeded)
    client = client_factory("client_user_a")

    resp = client.get(f"/api/v1/staff/{employee.id}")
    assert resp.status_code == 404


def test_ordinary_inactive_employee_never_appears_for_anyone(client_factory, seeded):
    employee = Employee(
        bamboo_employee_id="inactive-1", first_name="Ordinary", last_name="Inactive",
        display_name="Ordinary Inactive", job_title="", status="Inactive",
        employment_lifecycle_state="INACTIVE",
    )
    seeded["db"].add(employee)
    seeded["db"].commit()

    admin = client_factory("admin")
    body = admin.get("/api/v1/staff?limit=500").json()
    assert all(r["display_name"] != "Ordinary Inactive" for r in body)
