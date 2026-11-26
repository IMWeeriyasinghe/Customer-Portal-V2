"""
Central invitation-delivery policy (app/services/invitation_policy.py) and the
portal-managed Mail Allowlist admin API.

Everything runs against MAIL_TRANSPORT=null - no email is ever sent. These
tests prove: fail-closed on a missing / invalid policy; Dev allows an
explicitly-approved non-corporate address but blocks everything else; UAT is
corporate-domain-only; disabled entries block; the environment + DB allowlists
union; look-alike domains and plus-addressing are rejected; and allowlist
administration (add / enable / disable / delete) never generates an invitation.
"""
from types import SimpleNamespace

import pytest

from app.core import config as config_mod
from app.models.audit import AuditEvent
from app.models.mail_allowlist import MailRecipientAllowlist
from app.services.invitation_policy import evaluate_recipient


def _settings(*, environment="dev", policy="internal_allowlist", allowlist="corp@dijitalteam.com"):
    """A lightweight stand-in - avoids Settings.validate_for_environment, which
    rejects a sqlite DB URL for a real 'uat'/'azure-dev' environment."""
    return SimpleNamespace(
        environment=environment,
        mail_invitation_policy=policy,
        mail_allowlist_list=[e.strip().lower() for e in allowlist.split(",") if e.strip()],
    )


@pytest.fixture
def db(seeded):
    return seeded["db"]


def _add_entry(db, email, *, enabled=True):
    row = MailRecipientAllowlist(normalized_email=email.lower(), enabled=enabled, note="")
    db.add(row)
    db.commit()
    return row


# --------------------------------------------------------------------------- #
# Pure policy evaluation                                                      #
# --------------------------------------------------------------------------- #
def test_missing_policy_fails_closed(db):
    d = evaluate_recipient(db, recipient_email="corp@dijitalteam.com", settings=_settings(policy=""))
    assert d.allowed is False and d.rejection_code == "INVITATION_POLICY_NOT_CONFIGURED"


def test_unknown_policy_fails_closed(db):
    d = evaluate_recipient(db, recipient_email="corp@dijitalteam.com", settings=_settings(policy="wide_open"))
    assert d.allowed is False and d.rejection_code == "INVITATION_POLICY_INVALID"


def test_dev_allows_env_allowlisted_corporate_address(db):
    d = evaluate_recipient(db, recipient_email="  Corp@Dijitalteam.com ", settings=_settings())
    assert d.allowed is True
    assert d.normalized_recipient == "corp@dijitalteam.com" and d.recipient_scope == "internal"


def test_dev_allows_explicitly_approved_gmail_but_not_a_random_one(db):
    _add_entry(db, "madusankaweeriyasinghe20@gmail.com")
    ok = evaluate_recipient(db, recipient_email="madusankaweeriyasinghe20@gmail.com", settings=_settings())
    assert ok.allowed is True and ok.recipient_scope == "external"
    blocked = evaluate_recipient(db, recipient_email="someone.else@gmail.com", settings=_settings())
    assert blocked.allowed is False and blocked.rejection_code == "RECIPIENT_NOT_APPROVED"


def test_disabled_entry_blocks(db):
    _add_entry(db, "paused@dijitalteam.com", enabled=False)
    d = evaluate_recipient(db, recipient_email="paused@dijitalteam.com", settings=_settings())
    assert d.allowed is False and d.rejection_code == "RECIPIENT_DISABLED"


def test_env_and_db_allowlists_union(db):
    _add_entry(db, "db.person@dijitalteam.com")
    assert evaluate_recipient(db, recipient_email="corp@dijitalteam.com", settings=_settings()).allowed
    assert evaluate_recipient(db, recipient_email="db.person@dijitalteam.com", settings=_settings()).allowed


def test_uat_is_corporate_domain_only_even_if_db_approved(db):
    _add_entry(db, "tester@gmail.com")
    uat = _settings(environment="uat")
    d = evaluate_recipient(db, recipient_email="tester@gmail.com", settings=uat)
    assert d.allowed is False and d.rejection_code == "EXTERNAL_RECIPIENT_BLOCKED"
    assert evaluate_recipient(db, recipient_email="corp@dijitalteam.com", settings=uat).allowed is True


def test_lookalike_domain_is_blocked(db):
    for bad in ("attacker@dijitalteam.com.evil.com", "x@notdijitalteam.com", "y@dijitalteam-com.co"):
        d = evaluate_recipient(db, recipient_email=bad, settings=_settings(environment="uat"))
        assert d.allowed is False, bad


def test_plus_addressing_is_rejected(db):
    _add_entry(db, "corp+tag@dijitalteam.com")
    d = evaluate_recipient(db, recipient_email="corp+tag@dijitalteam.com", settings=_settings())
    assert d.allowed is False and d.rejection_code == "RECIPIENT_NOT_APPROVED"


def test_malformed_address_is_rejected(db):
    for bad in ("not-an-email", "no@domain", "spa ce@dijitalteam.com", "a@@b.com"):
        d = evaluate_recipient(db, recipient_email=bad, settings=_settings())
        assert d.allowed is False and d.rejection_code == "RECIPIENT_ADDRESS_INVALID", bad


def test_impersonation_is_blocked(db):
    d = evaluate_recipient(db, recipient_email="corp@dijitalteam.com", settings=_settings(), is_impersonating=True)
    assert d.allowed is False and d.rejection_code == "IMPERSONATION_NOT_ALLOWED"


def test_production_policy_allows_external_eligible_recipient(db):
    d = evaluate_recipient(
        db, recipient_email="client@bigco.example", settings=_settings(environment="prod", policy="production")
    )
    assert d.allowed is True and d.recipient_scope == "external"


def test_production_still_rejects_ineligible_invitation(db):
    d = evaluate_recipient(
        db,
        recipient_email="client@bigco.example",
        settings=_settings(environment="prod", policy="production"),
        invitation_is_eligible=False,
    )
    assert d.allowed is False and d.rejection_code == "INVITATION_NOT_ELIGIBLE"


# --------------------------------------------------------------------------- #
# Mail Allowlist admin API                                                    #
# --------------------------------------------------------------------------- #
@pytest.fixture(autouse=True)
def _policy_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_TRANSPORT", "null")
    monkeypatch.setenv("MAIL_DEV_OUTBOX_DIR", str(tmp_path))
    monkeypatch.setenv("MAIL_ALLOWLIST", "corp@dijitalteam.com")
    monkeypatch.setenv("MAIL_INVITATION_POLICY", "internal_allowlist")
    monkeypatch.setenv("PORTAL_PUBLIC_URL", "https://customerportal-dev.dijitalteam.com")
    config_mod.get_settings.cache_clear()
    yield
    config_mod.get_settings.cache_clear()


def _outbox_empty(tmp_path):
    return not (tmp_path / "dev_outbox.jsonl").exists()


def test_delivery_controls_requires_permission(client_factory):
    assert client_factory("client_user_a").get("/api/v1/admin/invitation-delivery-controls").status_code == 403
    assert client_factory(None).get("/api/v1/admin/invitation-delivery-controls").status_code == 401
    r = client_factory("admin").get("/api/v1/admin/invitation-delivery-controls")
    assert r.status_code == 200
    body = r.json()
    assert body["policy"] == "internal_allowlist"
    assert body["is_non_production"] is True and body["is_production"] is False
    env_rows = [e for e in body["entries"] if e["source"] == "environment"]
    assert any(e["normalized_email"] == "corp@dijitalteam.com" for e in env_rows)


def test_add_enable_disable_delete_allowlist_entry_sends_no_email(client_factory, seeded, tmp_path):
    db = seeded["db"]
    c = client_factory("admin")
    created = c.post(
        "/api/v1/admin/mail-allowlist",
        json={"email": " Madusankaweeriyasinghe20@Gmail.com ", "note": "gmail test recipient"},
    )
    assert created.status_code == 201
    entry = created.json()
    assert entry["normalized_email"] == "madusankaweeriyasinghe20@gmail.com"
    assert entry["enabled"] is True and entry["source"] == "portal_managed"

    assert c.post(
        "/api/v1/admin/mail-allowlist", json={"email": "MADUSANKAWEERIYASINGHE20@gmail.com"}
    ).status_code == 409

    dis = c.patch(f"/api/v1/admin/mail-allowlist/{entry['id']}", json={"enabled": False})
    assert dis.status_code == 200 and dis.json()["enabled"] is False
    ena = c.patch(f"/api/v1/admin/mail-allowlist/{entry['id']}", json={"enabled": True})
    assert ena.status_code == 200 and ena.json()["enabled"] is True

    assert c.request("DELETE", f"/api/v1/admin/mail-allowlist/{entry['id']}").status_code == 200

    actions = {
        a.action for a in db.query(AuditEvent).filter(AuditEvent.action.like("mail_allowlist.%")).all()
    }
    assert {
        "mail_allowlist.added", "mail_allowlist.disabled", "mail_allowlist.enabled", "mail_allowlist.removed",
    } <= actions
    assert _outbox_empty(tmp_path)
    assert (
        db.query(AuditEvent).filter(AuditEvent.action.in_(["invitation.sent", "invitation.resent"])).count() == 0
    )


def test_allowlist_add_normalises_and_rejects_bad_input(client_factory):
    c = client_factory("admin")
    ep = "/api/v1/admin/mail-allowlist"
    assert c.post(ep, json={"email": "not-an-email"}).status_code == 422
    assert c.post(ep, json={"email": "a+b@dijitalteam.com"}).status_code == 422


def test_allowlist_management_is_full_admin_only(client_factory):
    # a non-admin (even one who could hold portal_invitations.manage) is refused
    assert (
        client_factory("diji_cs_ab").post(
            "/api/v1/admin/mail-allowlist", json={"email": "x@dijitalteam.com"}
        ).status_code
        in (401, 403)
    )


def test_creating_an_invitation_still_sends_no_email_under_policy(client_factory, seeded, tmp_path):
    c = client_factory("admin")
    r = c.post("/api/v1/admin/invitations", json={"email": "corp@dijitalteam.com"})
    assert r.status_code == 201
    assert r.json()["send_attempts"] == 0
    assert _outbox_empty(tmp_path)
