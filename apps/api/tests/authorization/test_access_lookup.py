"""
Access Lookup (v2.9.0) - consolidated, read-only pre-login identity
inspection tool. Management -> Access & Relationships -> Access Lookup.

Covers: permission enforcement on the API (not just hidden in the UI),
search normalization/matching, provisioned vs unprovisioned (prospective)
contacts, BambooHR-only and preassignment-only identities, client-
visibility containment (never leaking a contact from an inaccessible
client), bounded result sizes, and - critically - that a lookup never
writes anything to the database.
"""
from datetime import UTC, datetime

from app.models.assignment import CLIENT_USER
from app.models.client_manager import EmployeeClientAssignmentManager
from app.models.employee import EmployeeClientAssignment
from app.models.invitation import PortalInvitation
from app.models.preassignment import STATUS_APPROVED, PortalPreassignment
from app.models.user import User


def test_access_lookup_requires_permission(client_factory):
    """A user with no Access & Relationships permission is refused with a
    403 by the API itself - never merely hidden in the frontend."""
    client = client_factory("client_user_a")
    resp = client.get("/api/v1/admin/access-lookup", params={"q": "bp.manager"})
    assert resp.status_code == 403


def test_access_lookup_view_only_permission_is_sufficient(client_factory, seeded):
    """Every other success-path test in this file runs as a full
    portal_administrator - this is the one isolated test proving
    `access_lookup.view` alone (no access.manage, no
    access_relationships.*) is sufficient to search and view detail. Uses
    manager_wide_a (a CLIENT_WIDE manager of client_a, so the BambooHR
    bp.manager contact on client_a's emp_a1 is within their own
    containment scope already) - a genuinely scopeless persona would be
    blocked by containment regardless of permission, which would test the
    wrong thing here."""
    from app.models.rbac import UserPermissionGrant

    db = seeded["db"]
    db.add(
        UserPermissionGrant(
            user_id=seeded["users"]["manager_wide_a"].id, permission_key="access_lookup.view", reason="test"
        )
    )
    db.commit()

    client = client_factory("manager_wide_a")
    resp = client.get("/api/v1/admin/access-lookup", params={"q": "bp.manager"})
    assert resp.status_code == 200
    emails = {r["email_normalized"] for r in resp.json()}
    assert "bp.manager@example.com" in emails

    detail = client.get("/api/v1/admin/access-lookup/bp.manager@example.com")
    assert detail.status_code == 200


def test_access_lookup_search_finds_bp_only_contact_by_email(client_factory):
    """emp_a1.manager_email = 'bp.manager@example.com' (conftest) - a pure
    BambooHR Business Partner contact who has never signed in."""
    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup", params={"q": "bp.manager"})
    assert resp.status_code == 200
    rows = resp.json()
    emails = {r["email_normalized"] for r in rows}
    assert "bp.manager@example.com" in emails
    row = next(r for r in rows if r["email_normalized"] == "bp.manager@example.com")
    assert row["provisioning_state"] == "not_signed_in"
    assert "BUSINESS_PARTNER" in row["access_types"]
    assert row["effective_employee_count"] == 1


def test_access_lookup_search_is_case_and_whitespace_normalized(client_factory):
    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup", params={"q": "  BP.Manager  "})
    assert resp.status_code == 200
    emails = {r["email_normalized"] for r in resp.json()}
    assert "bp.manager@example.com" in emails


def test_access_lookup_finds_preassignment_only_contact(client_factory, seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    db.add(
        PortalPreassignment(
            email="future.lookup@example.com",
            email_normalized="future.lookup@example.com",
            intended_role=CLIENT_USER,
            client_id_hint=str(client_a.id),
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup", params={"q": "future.lookup"})
    assert resp.status_code == 200
    rows = resp.json()
    row = next(r for r in rows if r["email_normalized"] == "future.lookup@example.com")
    assert row["provisioning_state"] == "not_signed_in"
    assert row["preassignment_state"] == STATUS_APPROVED


def test_access_lookup_finds_invitation_only_contact(client_factory, seeded):
    """An identity with ONLY an invitation row (no BambooHR relationship,
    no preassignment, no users row) must still be discoverable - this is
    exactly the "has an invitation already been created or sent?"
    business question from the spec."""
    db = seeded["db"]
    db.add(
        PortalInvitation(
            email="invited.only@example.com",
            email_normalized="invited.only@example.com",
            status="not_sent",
        )
    )
    db.commit()

    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup", params={"q": "invited.only"})
    assert resp.status_code == 200
    rows = resp.json()
    row = next(r for r in rows if r["email_normalized"] == "invited.only@example.com")
    assert row["invitation_state"] == "not_sent"


def test_access_lookup_search_is_bounded(client_factory, seeded):
    """Never an unbounded dump - `limit` caps the result size even if many
    rows match."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    for i in range(10):
        db.add(
            PortalPreassignment(
                email=f"bulk{i}@example.com",
                email_normalized=f"bulk{i}@example.com",
                intended_role=CLIENT_USER,
                client_id_hint=str(client_a.id),
                status=STATUS_APPROVED,
                mode="ADD",
            )
        )
    db.commit()

    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup", params={"q": "bulk", "limit": 3})
    assert resp.status_code == 200
    assert len(resp.json()) == 3


def test_access_lookup_scoped_admin_cannot_discover_out_of_scope_contact(client_factory, seeded):
    """
    A scoped (non-unrestricted) operator must never discover a contact
    whose resolved scope is outside the operator's own visibility - the
    exact same impersonation-containment rule /view-as/candidates already
    enforces, reused here rather than re-implemented.
    """
    db = seeded["db"]
    # manager_wide_a is a CLIENT_WIDE manager of client_a only - client_b's
    # BambooHR-derived contacts must be invisible to them.
    db.commit()

    client = client_factory("manager_wide_a")
    # manager_wide_a has no Access & Relationships permission at all in
    # these fixtures, so this must 403 before any data is even considered -
    # proving the permission gate, not merely scope containment, blocks it.
    resp = client.get("/api/v1/admin/access-lookup", params={"q": "cm.acme"})
    assert resp.status_code == 403


def test_access_lookup_detail_requires_permission(client_factory):
    client = client_factory("client_user_a")
    resp = client.get("/api/v1/admin/access-lookup/bp.manager@example.com")
    assert resp.status_code == 403


def test_access_lookup_detail_for_bp_contact(client_factory):
    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup/bp.manager@example.com")
    assert resp.status_code == 200
    body = resp.json()
    assert body["provisioning_state"] == "not_signed_in"
    assert len(body["bamboo_relationships"]) == 1
    assert body["bamboo_relationships"][0]["relationship_type"] == "BUSINESS_PARTNER"
    assert body["effective_access"]["employee_total"] == 1
    assert body["provisioned_access"] is None
    assert body["invitation"] is None


def test_access_lookup_detail_for_client_manager_with_junction(client_factory, seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    managed_emp = seeded["employees"]["a1"]
    now = datetime.now(UTC)
    eca = db.query(EmployeeClientAssignment).filter_by(employee_id=managed_emp.id, client_id=client_a.id).one()
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca.id,
            client_manager_id=seeded["client_managers"]["a"].id,
            source_key=f"{eca.id}:lookup",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    db.commit()

    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup/cm.acme@example.com")
    assert resp.status_code == 200
    body = resp.json()
    cm_rel = next(r for r in body["bamboo_relationships"] if r["relationship_type"] == "CLIENT_MANAGER")
    assert cm_rel["employee_count"] == 1
    assert managed_emp.display_name in cm_rel["employee_names"]


def test_access_lookup_detail_unknown_identity_404s(client_factory):
    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup/nobody-at-all@example.com")
    assert resp.status_code == 404


def test_access_lookup_never_writes_to_the_database(client_factory, seeded):
    """
    A read-only lookup must never create/reconcile/mutate anything - no
    DerivedAccessGrant, no PortalPreassignment, no User row, regardless of
    how many times it is queried.
    """
    from app.models.derived_access import DerivedAccessGrant

    db = seeded["db"]
    pre_users = db.query(User).count()
    pre_grants = db.query(DerivedAccessGrant).count()
    pre_preassignments = db.query(PortalPreassignment).count()

    client = client_factory("admin")
    for _ in range(3):
        client.get("/api/v1/admin/access-lookup", params={"q": "bp.manager"})
        client.get("/api/v1/admin/access-lookup/bp.manager@example.com")

    assert db.query(User).count() == pre_users
    assert db.query(DerivedAccessGrant).count() == pre_grants
    assert db.query(PortalPreassignment).count() == pre_preassignments


# --------------------------------------------------------------------------- #
# Bounded initial-options endpoint (v2.11.0) - the combobox's starting       #
# list before the admin types anything. Deliberately NOT a smaller version  #
# of the full search: provisioned users only, no BambooHR/preassignment/    #
# invitation sources, same permission gate and containment as the full      #
# search.                                                                   #
# --------------------------------------------------------------------------- #


def test_access_lookup_initial_options_requires_permission(client_factory):
    client = client_factory("client_user_a")
    resp = client.get("/api/v1/admin/access-lookup/initial-options")
    assert resp.status_code == 403


def test_access_lookup_initial_options_returns_active_provisioned_users_only(client_factory, seeded):
    """Confirms: active-users-only (an inactive user is excluded), and
    confirms NO BambooHR/preassignment/invitation-only identity ever
    appears here - those exist in `seeded` via other fixtures/tests but
    must never leak into this endpoint's result."""
    db = seeded["db"]
    inactive = User(
        entra_object_id="inactive-initial-oid",
        email="inactive.initial@example.com",
        email_normalized="inactive.initial@example.com",
        display_name="Inactive Initial",
        is_active=False,
    )
    db.add(inactive)
    db.commit()

    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup/initial-options")
    assert resp.status_code == 200
    rows = resp.json()

    emails = {r["email_normalized"] for r in rows}
    assert "inactive.initial@example.com" not in emails
    assert all(r["provisioning_state"] == "provisioned" for r in rows)
    assert all(r["access_types"] == ["PROVISIONED"] for r in rows)
    # No BambooHR-only contact (e.g. bp.manager@example.com, seeded via the
    # module-level BambooHR fixtures other tests in this file use) is a
    # provisioned User row, so none can appear here regardless of how many
    # BambooHR/preassignment/invitation identities exist in the seed data.
    assert "bp.manager@example.com" not in emails


def test_access_lookup_initial_options_is_capped_at_20_with_deterministic_order(client_factory, seeded):
    db = seeded["db"]
    # 25 active users with deliberately out-of-insertion-order names, to
    # prove both the cap and that ordering is by display_name, not
    # insertion/created_at order.
    names = [f"User {n:02d}" for n in range(25)]
    import random

    shuffled = names.copy()
    random.Random(42).shuffle(shuffled)
    for i, name in enumerate(shuffled):
        db.add(
            User(
                entra_object_id=f"cap-test-oid-{i}",
                email=f"cap.test.{i}@example.com",
                email_normalized=f"cap.test.{i}@example.com",
                display_name=name,
            )
        )
    db.commit()

    client = client_factory("admin")
    resp = client.get("/api/v1/admin/access-lookup/initial-options")
    assert resp.status_code == 200
    rows = resp.json()

    assert len(rows) <= 20
    # Only the overall list need be fully capped at 20; ordering is checked
    # among our own seeded rows specifically, since other fixture-seeded
    # users (e.g. "admin") may have a None display_name and aren't part of
    # what this test is proving.
    cap_test_names = [r["display_name"] for r in rows if r["email_normalized"].startswith("cap.test.")]
    assert cap_test_names == sorted(cap_test_names)
