"""
UAT Round 3 §4 - /me's client_scope_kind must be derived from role/
assignment type, never from relationship cardinality (the explicit
correction: a Client Manager with two client relationships is still
"client", not "assigned").
"""
from app.models.assignment import CLIENT_MANAGER, CLIENT_WIDE, DIJI_CS


def test_portal_admin_is_all(client_factory):
    me = client_factory("admin").get("/api/v1/me").json()
    assert me["client_scope_kind"] == "all"


def test_diji_cs_with_two_clients_is_assigned(client_factory):
    me = client_factory("diji_cs_ab").get("/api/v1/me").json()
    assert me["client_scope_kind"] == "assigned"


def test_client_wide_manager_with_one_client_is_client(client_factory):
    me = client_factory("manager_wide_a").get("/api/v1/me").json()
    assert me["client_scope_kind"] == "client"


def test_diji_bp_user_with_no_relationship_is_client_kind_with_zero_count(client_factory):
    """employee_bp_assignments was removed entirely - a user seeded as
    "diji_bp" now has no relationship mechanism at all and behaves
    identically to any other unrelated user (see test_no_relationship_user_
    is_client_kind_with_zero_count below)."""
    me = client_factory("diji_bp").get("/api/v1/me").json()
    assert me["client_scope_kind"] == "client"
    assert me["visible_client_count"] == 0


def test_no_relationship_user_is_client_kind_with_zero_count(client_factory):
    me = client_factory("no_relationship").get("/api/v1/me").json()
    assert me["client_scope_kind"] == "client"
    assert me["visible_client_count"] == 0


def test_client_manager_with_two_clients_is_client_not_assigned(seeded, client_factory):
    """
    The explicit regression case: a Client Manager legitimately covering
    two clients must never be labeled "assigned" (Diji CS wording) - role
    determines the bucket, not how many clients the relationship grants.
    """
    from app.models import UserClientAssignment

    db = seeded["db"]
    manager = seeded["users"]["manager_wide_a"]
    client_b = seeded["clients"]["b"]
    db.add(
        UserClientAssignment(
            user_id=manager.id, client_id=client_b.id, assignment_type=CLIENT_MANAGER, manager_scope=CLIENT_WIDE
        )
    )
    db.commit()

    me = client_factory("manager_wide_a").get("/api/v1/me").json()
    assert me["client_scope_kind"] == "client"
    assert me["visible_client_count"] == 2
    assignment_types = {r["assignment_type"] for r in me["client_relationships"]}
    assert assignment_types == {CLIENT_MANAGER}
    assert DIJI_CS not in assignment_types
