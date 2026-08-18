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

from app.models.preassignment import STATUS_CONVERTED, STATUS_PENDING, PortalPreassignment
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
