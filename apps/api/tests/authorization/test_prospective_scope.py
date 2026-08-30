"""
Dev derived-access UX/authorization corrections, Task 5: prospective
(pre-login) scope preview.

compute_prospective_scope() lets an Admin's View-As preview a legitimate
Business Partner / Client Manager / pre-assigned identity's eventual scope
before they have ever signed in - computed straight from the authoritative
source relationships (Employee.manager_email, client_managers +
employee_client_assignment_managers, portal_preassignments), never from a
`users` row or derived_access_grants (neither exists yet for a prospective
identity).

Uses the shared authorization fixtures (seeded / client_factory) - the same
BP/CM source data already seeded there (emp_a1.manager_email,
client_managers["a"]) rather than duplicating fixture setup.
"""
from datetime import UTC, datetime

import pytest

from app.models.assignment import CLIENT_MANAGER, CLIENT_USER
from app.models.client_manager import EmployeeClientAssignmentManager
from app.models.employee import EmployeeClientAssignment
from app.models.preassignment import STATUS_APPROVED, PortalPreassignment
from app.models.user import User
from app.services.derived_access import compute_prospective_scope
from app.services.provisioning import PORTAL_ADMIN_ROLE

# --------------------------------------------------------------------------
# Fail-closed input handling
# --------------------------------------------------------------------------


def test_blank_email_is_ineligible(seeded):
    r = compute_prospective_scope(seeded["db"], "")
    assert r.eligible is False
    assert r.ineligible_reason == "blank_or_malformed_email"


@pytest.mark.parametrize("bad", ["not-an-email", "a@b@c.com", "a, b@example.com", "a b@example.com"])
def test_malformed_email_is_ineligible(seeded, bad):
    r = compute_prospective_scope(seeded["db"], bad)
    assert r.eligible is False
    assert r.ineligible_reason == "blank_or_malformed_email"


def test_ambiguous_email_is_ineligible(seeded):
    db = seeded["db"]
    db.add_all(
        [
            User(entra_object_id="dup-oid-1", email="dup@example.com", email_normalized="dup@example.com"),
            User(entra_object_id="dup-oid-2", email="dup@example.com", email_normalized="dup@example.com"),
        ]
    )
    db.commit()

    r = compute_prospective_scope(db, "dup@example.com")
    assert r.eligible is False
    assert r.ineligible_reason == "ambiguous_identity"


def test_no_source_relationship_at_all_is_ineligible(seeded):
    r = compute_prospective_scope(seeded["db"], "totally-unrelated@example.com")
    assert r.eligible is False
    assert r.ineligible_reason == "no_effective_scope"


# --------------------------------------------------------------------------
# Business Partner
# --------------------------------------------------------------------------


def test_bp_source_relationship_previews_the_named_employee_only(seeded):
    """emp_a1.manager_email = 'bp.manager@example.com' (conftest)."""
    db = seeded["db"]
    r = compute_prospective_scope(db, "bp.manager@example.com")

    assert r.eligible is True
    assert r.is_business_partner is True
    assert r.is_client_manager is False
    assert r.scope.visible_employee_ids == {seeded["employees"]["a1"].id}
    assert r.scope.visible_client_ids == set()  # a BP never previews the client
    assert r.scope.derived_business_partner is True
    assert r.scope.bp_derived_employee_ids == {seeded["employees"]["a1"].id}


# --------------------------------------------------------------------------
# Client Manager
# --------------------------------------------------------------------------


def test_cm_source_relationship_previews_team_scoped_junction_linked_employees_only(seeded):
    """client_managers['a'] = cm.acme@example.com against client A (conftest)."""
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    managed_emp = seeded["employees"]["a1"]
    other_emp = seeded["employees"]["a2"]  # same client, not junction-linked
    now = datetime.now(UTC)

    eca = db.query(EmployeeClientAssignment).filter_by(employee_id=managed_emp.id, client_id=client_a.id).one()
    db.add(
        EmployeeClientAssignmentManager(
            employee_client_assignment_id=eca.id,
            client_manager_id=seeded["client_managers"]["a"].id,
            source_key=f"{eca.id}:preview",
            is_current=True,
            first_seen_at=now,
            last_seen_at=now,
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "cm.acme@example.com")

    assert r.eligible is True
    assert r.is_client_manager is True
    assert r.is_business_partner is False
    assert r.scope.visible_client_ids == {client_a.id}
    assert r.scope.visible_employee_ids == {managed_emp.id}
    assert other_emp.id not in r.scope.visible_employee_ids  # no whole-client fallback
    rels = r.scope.client_relationships
    assert len(rels) == 1
    assert rels[0].assignment_type == CLIENT_MANAGER
    assert rels[0].manager_scope == "TEAM_SCOPED"


def test_cm_with_no_current_junction_is_ineligible_same_as_real_reconcile(seeded):
    """
    The manager email exists on an active ClientManager row, but with zero
    current junction rows _desired_cm_client_ids (the same function the
    real reconciler uses) resolves no client at all - a CM grant is never
    created for this identity on real first login either (no client_id to
    hang it off), so the parity requirement means the preview must also
    be ineligible here, never a guessed/fabricated client.
    """
    r = compute_prospective_scope(seeded["db"], "cm.acme@example.com")
    assert r.eligible is False
    assert r.ineligible_reason == "no_effective_scope"


# --------------------------------------------------------------------------
# Pre-assignment (CLIENT_USER / CLIENT_MANAGER / DIJI_CS)
# --------------------------------------------------------------------------


def test_client_user_preassignment_previews_that_one_client(seeded):
    db = seeded["db"]
    client_a = seeded["clients"]["a"]
    db.add(
        PortalPreassignment(
            email="future.user@example.com",
            email_normalized="future.user@example.com",
            intended_role=CLIENT_USER,
            client_id_hint=str(client_a.id),
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "future.user@example.com")

    assert r.eligible is True
    assert r.scope.visible_client_ids == {client_a.id}
    assert r.scope.client_relationships[0].assignment_type == CLIENT_USER


def test_portal_admin_only_preassignment_is_explicitly_ineligible(seeded):
    """
    Approved review correction: prospective PORTAL_ADMIN preview is not
    supported in this version. Never resolved into is_portal_admin=True -
    excluded with a clear reason instead. This never touches the real,
    already-provisioned Portal Admin path (app/api/v1/admin.py routes an
    email that already resolves to a `users` row through the ordinary
    PROVISIONED session before compute_prospective_scope is ever called).
    """
    db = seeded["db"]
    db.add(
        PortalPreassignment(
            email="future.admin@example.com",
            email_normalized="future.admin@example.com",
            intended_role=PORTAL_ADMIN_ROLE,
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "future.admin@example.com")

    assert r.eligible is False
    assert r.ineligible_reason == "portal_admin_preview_unsupported"
    assert r.scope is None


def test_bp_relationship_still_previewed_even_when_a_portal_admin_preassignment_also_exists(seeded):
    """
    A person can simultaneously be a real BP (via manager_email) AND have a
    separate, unrelated PORTAL_ADMIN preassignment queued. Only the
    PORTAL_ADMIN grant itself is withheld - the BP relationship must still
    surface (never let the ineligible admin role blank out an otherwise
    real, previewable relationship).
    """
    db = seeded["db"]
    db.add(
        PortalPreassignment(
            email="bp.manager@example.com",
            email_normalized="bp.manager@example.com",
            intended_role=PORTAL_ADMIN_ROLE,
            status=STATUS_APPROVED,
            mode="ADD",
        )
    )
    db.commit()

    r = compute_prospective_scope(db, "bp.manager@example.com")

    assert r.eligible is True
    assert r.is_business_partner is True
    assert r.scope.visible_employee_ids == {seeded["employees"]["a1"].id}


# --------------------------------------------------------------------------
# Parity with the real reconciler / first login
# --------------------------------------------------------------------------


def test_bp_prospective_scope_matches_the_real_first_login_scope(seeded, monkeypatch, request):
    """
    Parity requirement: a prospective preview must equal the scope the
    same identity would get on a real first login/reconcile. Compares
    directly against compute_scope() for an equivalent materialized
    BUSINESS_PARTNER grant (the same shape reconcile_user would create).
    """
    from datetime import UTC
    from datetime import datetime as dt

    from app.core.config import get_settings
    from app.models.derived_access import (
        GRANT_ACTIVE,
        KIND_BUSINESS_PARTNER,
        SOURCE_REPORTS_TO,
        DerivedAccessGrant,
    )
    from app.services.scope import compute_scope

    monkeypatch.setenv("DERIVED_ACCESS_READ_ENABLED", "true")
    get_settings.cache_clear()
    request.addfinalizer(get_settings.cache_clear)

    db = seeded["db"]
    real_user = seeded["users"]["no_relationship"]
    report = seeded["employees"]["a1"]
    now = dt(2026, 8, 28, tzinfo=UTC)
    db.add(
        DerivedAccessGrant(
            user_id=real_user.id, entra_object_id=real_user.entra_object_id or "", kind=KIND_BUSINESS_PARTNER,
            employee_id=report.id, status=GRANT_ACTIVE, source=SOURCE_REPORTS_TO,
            source_key=f"derived:bp:{real_user.id}:{report.id}", first_derived_at=now, last_verified_at=now,
        )
    )
    db.commit()

    real_scope = compute_scope(db, real_user, settings=get_settings())
    prospective = compute_prospective_scope(db, "bp.manager@example.com")

    assert prospective.eligible is True
    assert prospective.scope.visible_employee_ids == real_scope.visible_employee_ids
    assert prospective.scope.visible_client_ids == real_scope.visible_client_ids
    assert prospective.scope.derived_business_partner == real_scope.derived_business_partner
