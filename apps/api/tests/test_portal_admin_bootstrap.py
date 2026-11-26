"""
Tests for the two Portal Admin bootstrap paths (task: "connect my
authenticated Entra oid/email to the seeded Portal Admin record after
first login"):
  1. An admin-approved PORTAL_ADMIN preassignment activates automatically
     on the target's first login (app/services/provisioning.py).
  2. The local-only promote_portal_admin.py CLI script promotes an
     already-signed-in user and never fabricates one.
"""
import sys
from pathlib import Path

from app.models.assignment import CLIENT_USER
from app.models.client import Client
from app.models.preassignment import STATUS_APPROVED, STATUS_CONVERTED, STATUS_PENDING, PortalPreassignment
from app.models.user import User
from app.services.provisioning import PORTAL_ADMIN_ROLE, get_or_provision_user

_SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(_SCRIPTS_DIR))


def test_portal_admin_preassignment_activates_on_first_login(db_session):
    db_session.add(
        PortalPreassignment(
            email="future.admin@dijitalteam.example",
            email_normalized="future.admin@dijitalteam.example",
            intended_role=PORTAL_ADMIN_ROLE,
            status=STATUS_PENDING,
        )
    )
    db_session.commit()

    user = get_or_provision_user(
        db_session,
        entra_object_id="future-admin-oid",
        email="future.admin@dijitalteam.example",
        display_name="Future Admin",
    )

    assert user.is_portal_admin is True

    preassignment = (
        db_session.query(PortalPreassignment)
        .filter(PortalPreassignment.email_normalized == "future.admin@dijitalteam.example")
        .first()
    )
    assert preassignment.status == STATUS_CONVERTED


def test_no_preassignment_never_grants_admin(db_session):
    """Explicit requirement: do not automatically make every account a Portal Admin."""
    user = get_or_provision_user(
        db_session,
        entra_object_id="regular-user-oid",
        email="regular.user@dijitalteam.example",
        display_name="Regular User",
    )
    assert user.is_portal_admin is False


def test_approved_client_preassignment_activates_on_first_login(db_session):
    """
    Regression test: an admin-reviewed preassignment (PENDING -> APPROVED
    via PATCH /admin/preassignments/{id}) must still activate on first
    login. Before this fix, activation only ever matched STATUS_PENDING,
    so "Approve" silently made the grant permanently unreachable.
    """
    client = Client(name="Acme Corp", name_normalized="acmecorp", source_key="acme-approved-test")
    db_session.add(client)
    db_session.flush()
    db_session.add(
        PortalPreassignment(
            email="approved.user@acme.example",
            email_normalized="approved.user@acme.example",
            intended_role=CLIENT_USER,
            client_id_hint=str(client.id),
            status=STATUS_APPROVED,
        )
    )
    db_session.commit()

    user = get_or_provision_user(
        db_session,
        entra_object_id="approved-user-oid",
        email="approved.user@acme.example",
        display_name="Approved User",
    )

    from app.models.assignment import UserClientAssignment

    assignment = (
        db_session.query(UserClientAssignment)
        .filter(UserClientAssignment.user_id == user.id, UserClientAssignment.client_id == client.id)
        .first()
    )
    assert assignment is not None
    assert assignment.assignment_type == CLIENT_USER
    assert assignment.source == "PORTAL"

    preassignment = (
        db_session.query(PortalPreassignment)
        .filter(PortalPreassignment.email_normalized == "approved.user@acme.example")
        .first()
    )
    assert preassignment.status == STATUS_CONVERTED


def test_legacy_client_role_preassignment_without_a_client_never_silently_converts(db_session):
    """
    Regression test for "never silently convert a client-role preassignment
    without creating its client assignment": a legacy CLIENT_USER row with
    no client_id_hint (built directly via ORM, the way a pre-fix create
    could have left one - the endpoint now blocks this at creation, but an
    old row can still exist) must NOT be marked CONVERTED on first login.
    It stays APPROVED, visible in the Preassignment register, and a
    preassignment.convert_blocked audit event records why.
    """
    from app.models.assignment import UserClientAssignment
    from app.models.audit import AuditEvent

    db_session.add(
        PortalPreassignment(
            email="legacy.nohint@acme.example",
            email_normalized="legacy.nohint@acme.example",
            intended_role=CLIENT_USER,
            client_id_hint=None,
            status=STATUS_APPROVED,
        )
    )
    db_session.commit()

    user = get_or_provision_user(
        db_session,
        entra_object_id="legacy-nohint-oid",
        email="legacy.nohint@acme.example",
        display_name="Legacy NoHint",
    )

    preassignment = (
        db_session.query(PortalPreassignment)
        .filter(PortalPreassignment.email_normalized == "legacy.nohint@acme.example")
        .first()
    )
    # Not silently marked CONVERTED - stays visible/actionable.
    assert preassignment.status == STATUS_APPROVED
    assert preassignment.converted_at is None

    assignment = (
        db_session.query(UserClientAssignment)
        .filter(UserClientAssignment.user_id == user.id)
        .first()
    )
    assert assignment is None

    blocked_event = (
        db_session.query(AuditEvent)
        .filter(
            AuditEvent.action == "preassignment.convert_blocked",
            AuditEvent.target_id == str(preassignment.id),
        )
        .first()
    )
    assert blocked_event is not None


def test_duplicate_normalized_email_across_two_identities_is_audited_not_blocked(db_session):
    """
    A second Entra object id with the same normalized email must still be
    able to sign in (entra_object_id, not email, is the trusted identity) -
    but the collision must be recorded for admin review, not silently
    ignored.
    """
    from app.models.audit import AuditEvent

    first = get_or_provision_user(
        db_session, entra_object_id="first-oid", email="shared@example.com", display_name="First"
    )
    second = get_or_provision_user(
        db_session, entra_object_id="second-oid", email="Shared@Example.com  ", display_name="Second"
    )

    assert first.id != second.id
    assert second.is_active is True  # never blocked

    events = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "identity.duplicate_email_detected")
        .all()
    )
    assert len(events) == 1
    assert events[0].actor_user_id == second.id
    assert events[0].target_id == str(first.id)


def test_promote_script_refuses_to_fabricate_a_user(db_session, monkeypatch, capsys):
    import promote_portal_admin

    monkeypatch.setattr(promote_portal_admin, "SessionLocal", lambda: db_session)
    # keep the fixture's session usable after the script "closes" it
    monkeypatch.setattr(db_session, "close", lambda: None)
    monkeypatch.setattr(sys, "argv", ["promote_portal_admin.py", "--email", "nobody@example.com", "--yes"])

    try:
        promote_portal_admin.main()
    except SystemExit as exc:
        assert exc.code == 1
    else:
        raise AssertionError("expected SystemExit(1)")

    out = capsys.readouterr().out
    assert "must sign in" in out
    assert db_session.query(User).filter(User.email_normalized == "nobody@example.com").first() is None


def test_promote_script_promotes_an_existing_signed_in_user(db_session, monkeypatch, capsys):
    import promote_portal_admin

    user = User(
        entra_object_id="already-signed-in-oid",
        email="promote.me@dijitalteam.example",
        email_normalized="promote.me@dijitalteam.example",
        display_name="Promote Me",
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()

    monkeypatch.setattr(promote_portal_admin, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    monkeypatch.setattr(
        sys, "argv", ["promote_portal_admin.py", "--email", "promote.me@dijitalteam.example", "--yes"]
    )

    promote_portal_admin.main()

    db_session.refresh(user)
    assert user.is_portal_admin is True

    out = capsys.readouterr().out
    assert "is now a Portal Admin" in out
