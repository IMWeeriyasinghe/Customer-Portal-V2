"""
org_wide_viewer role: manager-equivalent read across every EXTERNAL client,
excluding internal-bench/needs-review, minus date_of_birth (architecture plan
§4/§6). Layered on the shared seeded/client_factory fixtures
(tests/authorization/conftest.py) - additionally seeds the RBAC catalogue and
grants the role via a direct DB row (the grant API endpoint doesn't exist
until a later PR).
"""
from datetime import UTC, date, datetime

import pytest

from app.models import Client, Employee, EmployeeClientAssignment
from app.models.rbac import ROLE_ORG_WIDE_VIEWER, ROLE_PORTAL_ADMINISTRATOR, UserRole
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue
from app.services.permissions import compute_permissions
from app.services.scope import compute_scope


@pytest.fixture()
def viewer_seeded(seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)

    # A bench client + employee, absent from the base fixture, to prove the
    # internal-bench exclusion holds for org_wide_viewer specifically.
    bench_client = Client(
        name="Internal Bench", name_normalized="internalbench", source_key="bench",
        classification="internal_bench", is_internal_bench=True,
    )
    db.add(bench_client)
    db.flush()
    bench_employee = Employee(
        bamboo_employee_id="99", first_name="Bench", last_name="Person", display_name="Bench Person",
        job_title="Unassigned", mobile_phone="+94 70 000 0000", date_of_birth=date(1990, 1, 1),
    )
    db.add(bench_employee)
    db.flush()
    db.add(
        EmployeeClientAssignment(
            employee_id=bench_employee.id, client_id=bench_client.id, source_key="bench-1",
            status="CURRENT", start_date=date(2024, 1, 1),
        )
    )
    # date_of_birth + a manager_email on the external emp_a1, so the DOB
    # redaction test has real data to redact/retain around.
    seeded["employees"]["a1"].date_of_birth = date(1985, 5, 20)
    seeded["employees"]["a1"].manager_email = "bp.manager@example.com"
    db.commit()

    def _grant(user_key, role_key):
        role = get_role_by_key(db, role_key)
        user = seeded["users"][user_key]
        db.add(UserRole(user_id=user.id, role_id=role.id, granted_at=datetime.now(UTC)))
        db.commit()

    seeded["bench_client"] = bench_client
    seeded["bench_employee"] = bench_employee
    seeded["grant_role"] = _grant
    return seeded


def test_scope_sees_every_external_client_and_employee_but_not_bench(viewer_seeded):
    db = viewer_seeded["db"]
    user = viewer_seeded["users"]["no_relationship"]
    viewer_seeded["grant_role"]("no_relationship", ROLE_ORG_WIDE_VIEWER)

    scope = compute_scope(db, user)

    assert scope.all_clients_read is True
    assert scope.unrestricted is False
    assert scope.hr_detail_visible is False

    external_client_ids = {c.id for c in viewer_seeded["clients"].values()}
    external_employee_ids = {e.id for e in viewer_seeded["employees"].values()}
    for cid in external_client_ids:
        assert scope.can_see_client(cid)
    for eid in external_employee_ids:
        assert scope.can_see_employee(eid)

    bench_id = viewer_seeded["bench_client"].id
    bench_employee_id = viewer_seeded["bench_employee"].id
    assert not scope.can_see_client(bench_id)
    assert not scope.can_see_employee(bench_employee_id)
    assert bench_id not in scope.visible_client_ids
    assert bench_employee_id not in scope.visible_employee_ids


def test_portal_administrator_role_alone_is_unrestricted_and_sees_bench(viewer_seeded):
    """A user holding the role WITHOUT the legacy is_portal_admin boolean set."""
    db = viewer_seeded["db"]
    user = viewer_seeded["users"]["no_relationship"]
    assert user.is_portal_admin is False
    viewer_seeded["grant_role"]("no_relationship", ROLE_PORTAL_ADMINISTRATOR)

    scope = compute_scope(db, user)

    assert scope.unrestricted is True
    assert scope.all_clients_read is True
    assert scope.is_portal_admin is False  # raw column mirror, untouched
    assert scope.can_see_client(viewer_seeded["bench_client"].id)
    assert scope.can_see_employee(viewer_seeded["bench_employee"].id)


def test_org_wide_viewer_permissions_are_baseline_only(viewer_seeded):
    db = viewer_seeded["db"]
    user = viewer_seeded["users"]["no_relationship"]
    viewer_seeded["grant_role"]("no_relationship", ROLE_ORG_WIDE_VIEWER)

    result = compute_permissions(db, user)

    assert result.roles == {ROLE_ORG_WIDE_VIEWER}
    assert not result.has("access.manage")
    assert not result.has("dashboard_content.manage")
    assert not result.has("sync.run")


def test_staff_list_and_detail_redact_date_of_birth_only(viewer_seeded, client_factory):
    viewer_seeded["grant_role"]("no_relationship", ROLE_ORG_WIDE_VIEWER)
    client = client_factory("no_relationship")

    list_resp = client.get("/api/v1/staff")
    assert list_resp.status_code == 200
    rows = list_resp.json()
    assert len(rows) >= 5  # every external employee-client assignment row
    a1_row = next(r for r in rows if r["employee_id"] == str(viewer_seeded["employees"]["a1"].id))
    assert a1_row["date_of_birth"] is None  # redacted
    assert a1_row["mobile_phone"] == viewer_seeded["employees"]["a1"].mobile_phone  # retained
    assert a1_row["hire_date"] is None or "hire_date" in a1_row  # field still present, no crash

    detail_resp = client.get(f"/api/v1/staff/{viewer_seeded['employees']['a1'].id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["date_of_birth"] is None  # redacted
    # Manager-equivalent read: everything else a manager already sees is
    # retained, per the confirmed privacy decision (no coarse leave buckets,
    # no additional redaction beyond date_of_birth).
    assert detail["manager_email"] == "bp.manager@example.com"
    assert detail["work_email"] == viewer_seeded["employees"]["a1"].work_email
    assert detail["employee_number"] == viewer_seeded["employees"]["a1"].employee_number


def test_bench_employee_never_appears_for_org_wide_viewer(viewer_seeded, client_factory):
    viewer_seeded["grant_role"]("no_relationship", ROLE_ORG_WIDE_VIEWER)
    client = client_factory("no_relationship")

    resp = client.get(f"/api/v1/staff/{viewer_seeded['bench_employee'].id}")
    assert resp.status_code == 404  # same "not found" treatment as any out-of-scope employee

    list_resp = client.get("/api/v1/staff")
    ids = {row["employee_id"] for row in list_resp.json()}
    assert str(viewer_seeded["bench_employee"].id) not in ids


def test_org_wide_viewer_cannot_reach_any_admin_route(viewer_seeded, client_factory):
    viewer_seeded["grant_role"]("no_relationship", ROLE_ORG_WIDE_VIEWER)
    client = client_factory("no_relationship")

    assert client.get("/api/v1/admin/users").status_code == 403
    assert client.get("/api/v1/admin/data-explorer/tables").status_code == 403


def test_relationship_derived_manager_keeps_hr_detail_visible(viewer_seeded, client_factory):
    """A non-org-wide-viewer persona is unaffected: hr_detail_visible stays True."""
    db = viewer_seeded["db"]
    manager = viewer_seeded["users"]["manager_wide_a"]
    scope = compute_scope(db, manager)
    assert scope.hr_detail_visible is True
    assert scope.all_clients_read is False
