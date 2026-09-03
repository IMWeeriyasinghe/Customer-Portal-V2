"""
The permanently protected system owner
(Madushanka.Weeriyasinghe@dijitalteam.com) must always come out of
provisioning as an active, protected Portal Administrator - on first
login and on every subsequent login, self-healing if the DB row was
somehow left un-protected or demoted.
"""
from app.core.protected_admin import (
    PROTECTED_OWNER_EMAIL_NORMALIZED,
    PROTECTED_OWNER_ENTRA_OID,
    enforce_owner_protection,
    is_protected_identity,
)
from app.models.audit import AuditEvent
from app.models.user import User
from app.services.provisioning import get_or_provision_user


def test_owner_is_protected_admin_on_first_login(db_session):
    user = get_or_provision_user(
        db_session,
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        display_name="Madushanka Weeriyasinghe",
    )
    assert user.is_protected is True
    assert user.is_portal_admin is True
    assert user.is_active is True
    assert is_protected_identity(user) is True

    events = db_session.query(AuditEvent).filter(
        AuditEvent.target_id == str(user.id),
        AuditEvent.action == "user.owner_protection_enforced",
    ).count()
    assert events == 1


def test_owner_protection_self_heals_on_next_login(db_session):
    # Simulate a tampered/old row: exists, but not admin, not protected,
    # inactive.
    row = User(
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        email_normalized=PROTECTED_OWNER_EMAIL_NORMALIZED,
        display_name="Madushanka Weeriyasinghe",
        is_portal_admin=False,
        is_active=False,
        is_protected=False,
    )
    db_session.add(row)
    db_session.commit()

    user = get_or_provision_user(
        db_session,
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        display_name="Madushanka Weeriyasinghe",
    )
    assert user.id == row.id
    assert user.is_protected is True
    assert user.is_portal_admin is True
    assert user.is_active is True


def test_enforce_owner_protection_is_a_noop_for_everyone_else(db_session):
    other = User(
        entra_object_id="someone-else-oid",
        email="someone@acme.example",
        email_normalized="someone@acme.example",
        display_name="Someone",
        is_portal_admin=False,
        is_active=True,
        is_protected=False,
    )
    assert enforce_owner_protection(other) is False
    assert other.is_portal_admin is False
    assert other.is_protected is False


def test_identity_match_prefers_entra_oid_then_email(db_session):
    by_oid = User(
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="changed.address@dijitalteam.com",
        email_normalized="changed.address@dijitalteam.com",
        display_name="M W",
    )
    by_email = User(
        entra_object_id="a-different-oid",
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        email_normalized=PROTECTED_OWNER_EMAIL_NORMALIZED,
        display_name="M W",
    )
    assert is_protected_identity(by_oid) is True
    assert is_protected_identity(by_email) is True
