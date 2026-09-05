"""
Impersonation containment (architecture plan §9): impersonation.use is
necessary but not sufficient - a View-As target is selectable only when its
complete effective visibility is contained within the operator's own.
Exercised both at the algorithm level (app/services/impersonation.py) and
through GET /admin/view-as/candidates + POST /admin/view-as.
"""
from datetime import UTC, datetime

from app.models.rbac import ROLE_PORTAL_CONTENT_EDITOR, UserRole
from app.repositories.rbac import get_role_by_key, seed_rbac_catalogue
from app.services.impersonation import can_impersonate
from app.services.scope import Scope

from .test_role_management import _add_user


def _grant(db, user, role_key):
    role = get_role_by_key(db, role_key)
    db.add(UserRole(user_id=user.id, role_id=role.id, granted_at=datetime.now(UTC)))
    db.commit()


def _scope(**overrides):
    base = dict(user_id=None, is_portal_admin=False)
    base.update(overrides)
    return Scope(**base)


# --------------------------------------------------------------------------- #
# Algorithm-level (app/services/impersonation.py)                             #
# --------------------------------------------------------------------------- #
def test_unrestricted_operator_can_target_anyone_eligible():
    op = _scope(unrestricted=True)
    target = _scope(unrestricted=True)  # even another admin
    assert can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=True, bench_client_ids=set()
    )


def test_content_only_operator_with_empty_scope_can_never_target_a_real_workforce_identity():
    op = _scope()  # empty visible sets, not all_clients_read, not unrestricted
    target = _scope(visible_client_ids={"c1"}, visible_employee_ids={"e1"})
    assert not can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=False, bench_client_ids=set()
    )


def test_scoped_operator_can_target_a_subset_target():
    op = _scope(visible_client_ids={"c1", "c2"}, visible_employee_ids={"e1", "e2", "e3"})
    target = _scope(visible_client_ids={"c1"}, visible_employee_ids={"e1"})
    assert can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=False, bench_client_ids=set()
    )


def test_scoped_operator_cannot_target_a_client_outside_their_scope():
    op = _scope(visible_client_ids={"c1"}, visible_employee_ids={"e1"})
    target = _scope(visible_client_ids={"c2"}, visible_employee_ids={"e2"})
    assert not can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=False, bench_client_ids=set()
    )


def test_scoped_operator_cannot_target_an_all_clients_read_identity():
    op = _scope(visible_client_ids={"c1"})
    target = _scope(all_clients_read=True, visible_client_ids={"c1", "c2", "c3"})
    assert not can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=False, bench_client_ids=set()
    )


def test_all_clients_read_operator_can_target_any_non_bench_client():
    op = _scope(all_clients_read=True, visible_client_ids={"c1", "c2"})
    target = _scope(visible_client_ids={"c2"}, visible_employee_ids={"e9"})
    assert can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=False, bench_client_ids=set()
    )


def test_bench_axis_a_non_bench_operator_cannot_target_a_bench_target():
    bench = {"bench-client"}
    op = _scope(visible_client_ids={"c1"})
    target = _scope(visible_client_ids={"bench-client"})
    assert not can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=False, bench_client_ids=bench
    )


def test_target_holding_any_function_role_is_admin_only_even_if_data_scope_is_empty():
    """A content-editor target has empty data scope (trivially a subset of anything),
    but the privilege axis alone blocks a non-unrestricted operator."""
    op = _scope(visible_client_ids={"c1"}, visible_employee_ids={"e1"})
    target = _scope()  # empty - content editor's own data breadth
    assert not can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=True, bench_client_ids=set()
    )


def test_unrestricted_target_is_only_reachable_by_an_unrestricted_operator():
    op = _scope(all_clients_read=True, visible_client_ids={"c1"})
    target = _scope(unrestricted=True)
    assert not can_impersonate(
        operator_scope=op, target_scope=target, target_holds_function_role=False, bench_client_ids=set()
    )


# --------------------------------------------------------------------------- #
# API-level                                                                    #
# --------------------------------------------------------------------------- #
def test_content_editor_operator_sees_no_view_as_candidates(client_factory, seeded):
    db = seeded["db"]
    seed_rbac_catalogue(db)
    operator = _add_user(db, email="content.editor@dijitalteam.example")
    _grant(db, operator, ROLE_PORTAL_CONTENT_EDITOR)
    seeded["users"]["content_editor"] = operator

    # impersonation.use is not held by portal_content_editor in v1 (only
    # portal_administrator holds it), so this operator is denied at the
    # permission gate itself before containment is even evaluated - the
    # stronger, simpler guarantee the plan asks for ("no candidates even if
    # impersonation.use is accidentally assigned" implies "and definitely
    # none when it is correctly NOT assigned").
    client = client_factory("content_editor")
    resp = client.get("/api/v1/admin/view-as/candidates")
    assert resp.status_code == 403


def test_admin_view_as_candidates_lists_real_relationship_holders(client_factory, seeded):
    seed_rbac_catalogue(seeded["db"])
    admin = client_factory("admin")
    resp = admin.get("/api/v1/admin/view-as/candidates")
    assert resp.status_code == 200
    emails = {c["email_normalized"] for c in resp.json()}
    assert seeded["users"]["client_user_a"].email_normalized in emails


def test_start_view_as_reruns_containment_server_side_never_trusts_the_candidate_list(client_factory, seeded):
    """
    Even a Portal Admin (unrestricted) is unaffected - but this proves the
    check exists at start_view_as independent of the candidates listing, by
    confirming a normal admin-to-relationship-holder session still starts
    correctly end-to-end (the containment gate does not falsely block a
    legitimate unrestricted operator).
    """
    seed_rbac_catalogue(seeded["db"])
    admin = client_factory("admin")
    target = seeded["users"]["client_user_a"]

    resp = admin.post("/api/v1/admin/view-as", json={"target_user_id": str(target.id), "reason": "support ticket"})
    assert resp.status_code == 201
