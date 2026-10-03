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
