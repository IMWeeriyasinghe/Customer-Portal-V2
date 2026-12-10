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
    ensure_protected_owner_role,
    is_protected_identity,
)
from app.models.audit import AuditEvent
from app.models.rbac import ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR, UserRole
from app.models.user import User
from app.repositories.rbac import active_role_keys_for_user, get_role_by_key, seed_rbac_catalogue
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


def test_owner_gets_the_portal_administrator_role_on_first_login(db_session):
    seed_rbac_catalogue(db_session)

    user = get_or_provision_user(
        db_session,
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        display_name="Madushanka Weeriyasinghe",
    )

    assert active_role_keys_for_user(db_session, user.id) == {
        ROLE_PORTAL_ADMINISTRATOR,
        ROLE_PORTAL_SUPER_ADMINISTRATOR,  # v2.28.0
    }
    # Still exactly one owner_protection_enforced audit event - the role
    # grant rides along in the same event's details, not a second event.
    events = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.target_id == str(user.id), AuditEvent.action == "user.owner_protection_enforced")
        .all()
    )
    assert len(events) == 1
    assert events[0].details == {"role_granted": True}


def test_owner_role_grant_is_idempotent_across_logins(db_session):
    seed_rbac_catalogue(db_session)

    get_or_provision_user(
        db_session,
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        display_name="Madushanka Weeriyasinghe",
    )
    user = get_or_provision_user(
        db_session,
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        display_name="Madushanka Weeriyasinghe",
    )

    role = get_role_by_key(db_session, ROLE_PORTAL_ADMINISTRATOR)
    rows = db_session.query(UserRole).filter(UserRole.user_id == user.id, UserRole.role_id == role.id).all()
    assert len(rows) == 1  # never a second row - reactivated in place if ever revoked

    # Second login's owner_protection_enforced audit fires only if the boolean
    # flags OR the role grant actually changed something - neither did here.
    events = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.target_id == str(user.id), AuditEvent.action == "user.owner_protection_enforced")
        .count()
    )
    assert events == 1


def test_owner_role_reactivated_not_duplicated_if_ever_revoked(db_session):
    seed_rbac_catalogue(db_session)
    row = User(
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        email_normalized=PROTECTED_OWNER_EMAIL_NORMALIZED,
        display_name="Madushanka Weeriyasinghe",
        is_portal_admin=True,
        is_active=True,
        is_protected=True,
    )
    db_session.add(row)
    db_session.commit()
    role = get_role_by_key(db_session, ROLE_PORTAL_ADMINISTRATOR)
    grant = UserRole(user_id=row.id, role_id=role.id, granted_at=row.created_at)
    db_session.add(grant)
    db_session.commit()
    grant.revoked_at = row.created_at  # simulate an errant revoke
    db_session.commit()
    grant_id = grant.id

    assert active_role_keys_for_user(db_session, row.id) == set()

    changed = ensure_protected_owner_role(db_session, row)
    db_session.commit()

    assert changed is True
    owner_roles = {ROLE_PORTAL_ADMINISTRATOR, ROLE_PORTAL_SUPER_ADMINISTRATOR}
    assert active_role_keys_for_user(db_session, row.id) == owner_roles
    rows = db_session.query(UserRole).filter(UserRole.user_id == row.id, UserRole.role_id == role.id).all()
    assert len(rows) == 1
    assert rows[0].id == grant_id  # same row reactivated, never a second insert


def test_ensure_protected_owner_role_is_a_noop_for_everyone_else(db_session):
    seed_rbac_catalogue(db_session)
    other = User(
        entra_object_id="someone-else-oid",
        email="someone@acme.example",
        email_normalized="someone@acme.example",
        display_name="Someone",
    )
    db_session.add(other)
    db_session.commit()

    assert ensure_protected_owner_role(db_session, other) is False
    assert active_role_keys_for_user(db_session, other.id) == set()


def test_ensure_protected_owner_role_never_blocks_login_when_catalogue_unseeded(db_session):
    # No seed_rbac_catalogue() call - roles table is empty, matching an
    # environment/schema where the RBAC migration hasn't been applied yet.
    user = get_or_provision_user(
        db_session,
        entra_object_id=PROTECTED_OWNER_ENTRA_OID,
        email="Madushanka.Weeriyasinghe@dijitalteam.com",
        display_name="Madushanka Weeriyasinghe",
    )
    assert user.is_portal_admin is True  # the legacy flag path still works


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
