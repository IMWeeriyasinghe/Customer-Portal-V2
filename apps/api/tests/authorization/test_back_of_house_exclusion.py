"""
v2.28.0 CP-02 - Back of House visibility exclusion.

Back of House = BambooHR Department "Dijital Team". While
BACK_OF_HOUSE_EXCLUSION_ENABLED is on, only employees.back_of_house.view
(Portal Super Administrator) sees those employees - and never-synced (NULL
department) employees, fail-closed. With the flag off nothing changes.

Seeded departments (synthetic data):
  a1 "Dijital Team" (Back of House)   a2 "Operations"
  b1 NULL (never synced)              b2 "Operations"   c1 ""
"""
import uuid
from datetime import UTC, datetime

import pytest

from app.core.config import get_settings
from app.models.assignment import UserClientAssignment
from app.models.employee import Employee
from app.models.rbac import (
    ADMINISTRATOR_PERMISSIONS,
    PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW,
    PERM_LEAVE_APPROVE,
    ROLE_PORTAL_ADMINISTRATOR,
    ROLE_PORTAL_SUPER_ADMINISTRATOR,
    UserRole,
)
from app.models.user import User
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue
from app.services.impersonation import can_impersonate
from app.services.permissions import compute_permissions
from app.services.scope import Scope, compute_scope
from app.services.sync.stages import sync_employees_stage


@pytest.fixture()
def boh(seeded, monkeypatch):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    emps = seeded["employees"]
    emps["a1"].department = "Dijital Team"
    emps["a2"].department = "Operations"
    emps["b1"].department = None
    emps["b2"].department = "Operations"
    emps["c1"].department = ""
    super_user = User(
        entra_object_id="super-oid", email="super@example.com", email_normalized="super@example.com"
    )
    role_admin = User(
        entra_object_id="role-admin-oid", email="role.admin@example.com", email_normalized="role.admin@example.com"
    )
    db.add_all([super_user, role_admin])
    db.flush()
    for user, key in ((super_user, ROLE_PORTAL_SUPER_ADMINISTRATOR), (role_admin, ROLE_PORTAL_ADMINISTRATOR)):
        db.add(UserRole(user_id=user.id, role_id=get_role_by_key(db, key).id, granted_at=datetime.now(UTC)))
    db.commit()
    seeded["users"]["super"] = super_user
    seeded["users"]["role_admin"] = role_admin
    _set_flag(monkeypatch, "true")
    yield seeded
    get_settings.cache_clear()


def _set_flag(monkeypatch, value: str) -> None:
    monkeypatch.setenv("BACK_OF_HOUSE_EXCLUSION_ENABLED", value)
    get_settings.cache_clear()  # get_settings is lru_cached


def _ids(resp) -> set[str]:
    assert resp.status_code == 200, resp.text
    return {str(row.get("employee_id") or row.get("id")) for row in resp.json()}


def _eid(seeded, key) -> str:
    return str(seeded["employees"][key].id)


# --------------------------------------------------------------------------- #
# Flag off: unchanged                                                         #
# --------------------------------------------------------------------------- #
def test_flag_off_changes_nothing(boh, client_factory, monkeypatch):
    _set_flag(monkeypatch, "false")
    cu = client_factory("client_user_a")
    assert _eid(boh, "a1") in _ids(cu.get("/api/v1/staff"))
    assert cu.get(f"/api/v1/staff/{_eid(boh, 'a1')}").status_code == 200
    admin = client_factory("admin")
    listed = _ids(admin.get("/api/v1/admin/employees"))
    assert {_eid(boh, "a1"), _eid(boh, "b1")} <= listed


# --------------------------------------------------------------------------- #
# Client-side roles                                                           #
# --------------------------------------------------------------------------- #
def test_client_user_does_not_see_back_of_house(boh, client_factory):
    cu = client_factory("client_user_a")
    listed = _ids(cu.get("/api/v1/staff"))
    assert _eid(boh, "a1") not in listed
    assert _eid(boh, "a2") in listed


@pytest.mark.parametrize("suffix", ["", "/photo", "/leave-balances", "/leave-requests"])
def test_direct_id_requests_for_a_hidden_employee_404(boh, client_factory, suffix):
    cu = client_factory("client_user_a")
    resp = cu.get(f"/api/v1/staff/{_eid(boh, 'a1')}{suffix}")
    assert resp.status_code == 404
    # identical to a nonexistent id
    assert cu.get(f"/api/v1/staff/{uuid.uuid4()}{suffix}").status_code == 404


def test_scope_carries_the_exclusion_and_can_see_employee_refuses(boh):
    db = boh["db"]
    scope = compute_scope(db, boh["users"]["client_user_a"])
    a1 = boh["employees"]["a1"].id
    assert a1 in scope.excluded_employee_ids
    assert a1 not in scope.visible_employee_ids
    assert not scope.can_see_employee(a1)
    assert boh["employees"]["b1"].id in scope.excluded_employee_ids  # NULL -> hidden


# --------------------------------------------------------------------------- #
# Administrators                                                              #
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("user_key", ["admin", "role_admin"])
def test_ordinary_administrator_does_not_see_back_of_house_or_null(boh, client_factory, user_key):
    c = client_factory(user_key)
    listed = _ids(c.get("/api/v1/admin/employees"))
    assert _eid(boh, "a1") not in listed
    assert _eid(boh, "b1") not in listed  # NULL department, fail-closed
    assert {_eid(boh, "a2"), _eid(boh, "b2"), _eid(boh, "c1")} <= listed  # "" counts as Front of House


def test_shim_admin_staff_list_and_detail_exclude_back_of_house(boh, client_factory):
    admin = client_factory("admin")
    assert _eid(boh, "a1") not in _ids(admin.get("/api/v1/staff"))
    assert admin.get(f"/api/v1/staff/{_eid(boh, 'a1')}").status_code == 404


def test_super_administrator_sees_everyone(boh, client_factory):
    sup = client_factory("super")
    listed = _ids(sup.get("/api/v1/admin/employees"))
    assert {_eid(boh, k) for k in ("a1", "a2", "b1", "b2", "c1")} <= listed
    assert sup.get(f"/api/v1/staff/{_eid(boh, 'a1')}").status_code == 200


def test_data_explorer_hides_back_of_house_rows_from_an_ordinary_admin(boh, client_factory):
    admin = client_factory("admin")
    resp = admin.get("/api/v1/admin/data-explorer/employees", params={"page_size": 200})
    assert resp.status_code == 200, resp.text
    ids = {str(r["id"]) for r in resp.json()["rows"]}
    assert _eid(boh, "a1") not in ids and _eid(boh, "b1") not in ids
    sup = client_factory("super")
    resp = sup.get("/api/v1/admin/data-explorer/employees", params={"page_size": 200})
    ids = {str(r["id"]) for r in resp.json()["rows"]}
    assert _eid(boh, "a1") in ids


# --------------------------------------------------------------------------- #
# Permissions                                                                 #
# --------------------------------------------------------------------------- #
def test_shim_admin_gets_administrator_permissions_not_super_keys(boh):
    perms = compute_permissions(boh["db"], boh["users"]["admin"]).permissions
    assert set(ADMINISTRATOR_PERMISSIONS) <= perms
    assert PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW not in perms


def test_super_role_holds_back_of_house_view(boh):
    assert PERM_EMPLOYEES_BACK_OF_HOUSE_VIEW in compute_permissions(boh["db"], boh["users"]["super"]).permissions


def test_leave_approve_derives_from_an_active_client_relationship(boh):
    db = boh["db"]
    assert PERM_LEAVE_APPROVE in compute_permissions(db, boh["users"]["client_user_a"]).permissions
    assert PERM_LEAVE_APPROVE not in compute_permissions(db, boh["users"]["no_relationship"]).permissions
    assert PERM_LEAVE_APPROVE not in compute_permissions(db, boh["users"]["revoked_client_user_a"]).permissions


def test_leave_approve_drops_when_the_relationship_is_revoked(boh):
    db = boh["db"]
    user = boh["users"]["client_user_a"]
    for row in db.query(UserClientAssignment).filter(UserClientAssignment.user_id == user.id):
        row.status = "REVOKED"
    db.commit()
    assert PERM_LEAVE_APPROVE not in compute_permissions(db, user).permissions


# --------------------------------------------------------------------------- #
# View-As                                                                     #
# --------------------------------------------------------------------------- #
def test_view_as_cannot_widen_into_back_of_house(boh):
    hidden = {boh["employees"]["a1"].id}
    operator = Scope(user_id=uuid.uuid4(), is_portal_admin=True, unrestricted=True)
    operator.excluded_employee_ids = set(hidden)
    target = Scope(user_id=uuid.uuid4(), is_portal_admin=True, unrestricted=True)  # e.g. a Super Administrator
    assert not can_impersonate(
        operator_scope=operator, target_scope=target, target_holds_function_role=True, bench_client_ids=set()
    )
    target.excluded_employee_ids = set(hidden)
    assert can_impersonate(
        operator_scope=operator, target_scope=target, target_holds_function_role=True, bench_client_ids=set()
    )


def test_view_as_target_scope_hides_back_of_house(boh):
    # Scope under View-As is the target's own - its exclusion applies.
    scope = compute_scope(boh["db"], boh["users"]["client_user_a"])
    assert boh["employees"]["a1"].id not in scope.visible_employee_ids


# --------------------------------------------------------------------------- #
# Department changes via sync; nothing is ever deleted                        #
# --------------------------------------------------------------------------- #
def _row(emp: Employee, department):
    return {
        "bamboo_employee_id": emp.bamboo_employee_id,
        "status": "Active",
        "first_name": emp.first_name,
        "last_name": emp.last_name,
        "department": department,
    }


def test_department_flip_on_sync_moves_employee_in_and_out(boh, client_factory):
    db = boh["db"]
    a1, a2 = boh["employees"]["a1"], boh["employees"]["a2"]
    sync_employees_stage(db, [_row(a1, "Operations"), _row(a2, "Dijital Team")])
    db.commit()
    cu = client_factory("client_user_a")
    listed = _ids(cu.get("/api/v1/staff"))
    assert _eid(boh, "a1") in listed and _eid(boh, "a2") not in listed
    # Hidden employees are never deleted.
    assert db.get(Employee, a2.id) is not None


def test_sync_row_without_department_keeps_the_stored_value(boh):
    db = boh["db"]
    a1 = boh["employees"]["a1"]
    sync_employees_stage(db, [_row(a1, None)])
    db.commit()
    assert db.get(Employee, a1.id).department == "Dijital Team"


# --------------------------------------------------------------------------- #
# Super Administrator role management                                         #
# --------------------------------------------------------------------------- #
def test_ordinary_admin_cannot_grant_the_super_role(boh, client_factory):
    admin = client_factory("admin")
    target = boh["users"]["no_relationship"]
    resp = admin.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_SUPER_ADMINISTRATOR})
    assert resp.status_code == 403


def test_super_admin_can_grant_the_super_role(boh, client_factory):
    sup = client_factory("super")
    target = boh["users"]["no_relationship"]
    resp = sup.post(f"/api/v1/admin/users/{target.id}/roles", json={"role_key": ROLE_PORTAL_SUPER_ADMINISTRATOR})
    assert resp.status_code in (200, 201), resp.text

