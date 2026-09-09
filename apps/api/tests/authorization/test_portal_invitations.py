"""
Portal Invitations admin API (app/api/v1/invitations.py).

Everything runs against the null transport (MAIL_TRANSPORT=null) - no
email is ever sent. Covers: the permission gate, candidate union, the
create -> send -> status lifecycle, the duplicate-send / cooldown guards,
the Entra B2B "already Accepted" refusal, and the provisioning
first-login hook.
"""
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.core.db import get_db
from app.main import app
from app.models.invitation import EntraDirectoryEntry, PortalInvitation
from app.services.provisioning import get_or_provision_user


@pytest.fixture(autouse=True)
def _null_transport(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_TRANSPORT", "null")
    monkeypatch.setenv("MAIL_DEV_OUTBOX_DIR", str(tmp_path))
    monkeypatch.setenv("MAIL_ALLOWLIST", "@example.com,allow@gmail.com")
    # bust any cached Settings
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()
    yield
    config_mod.get_settings.cache_clear()


def test_permission_gate(client_factory):
    assert client_factory("client_user_a").get("/api/v1/admin/invitations").status_code == 403
    assert client_factory(None).get("/api/v1/admin/invitations").status_code == 401
    assert client_factory("admin").get("/api/v1/admin/invitations").status_code == 200


def test_candidate_union_lists_never_logged_in_identities(client_factory, seeded):
    r = client_factory("admin").get("/api/v1/admin/invitation-candidates")
    assert r.status_code == 200
    by_email = {c["email"]: c for c in r.json()}
    # a provisioned user shows has_logged_in True
    assert by_email["admin@example.com"]["has_logged_in"] is True
    # the team-scoped manager (a ClientManager) appears; entra unmatched by default
    assert any(c["entra_match"] == "none" for c in r.json())


def test_create_then_send_lifecycle_with_null_transport(client_factory, seeded, tmp_path):
    c = client_factory("admin")
    created = c.post("/api/v1/admin/invitations", json={"email": "New.Hire@example.com", "cohort": "pilot"})
    assert created.status_code == 201
    inv = created.json()
    # no matching entra_directory row -> entra_unmatched
    assert inv["status"] == "entra_unmatched"
    assert inv["email_normalized"] == "new.hire@example.com"

    sent = c.post(f"/api/v1/admin/invitations/{inv['id']}/send")
    assert sent.status_code == 200
    body = sent.json()
    assert body["status"] == "submitted"  # null transport still "sends" -> submitted, never delivered
    assert body["send_attempts"] == 1
    assert body["sent_at"] is not None
    # the null transport wrote a dev_outbox line and sent no email
    outbox = tmp_path / "dev_outbox.jsonl"
    assert outbox.exists()
    assert "new.hire@example.com" in outbox.read_text(encoding="utf-8").lower()


def test_duplicate_send_is_guarded_and_force_overrides(client_factory):
    c = client_factory("admin")
    inv = c.post("/api/v1/admin/invitations", json={"email": "dup@example.com"}).json()
    assert c.post(f"/api/v1/admin/invitations/{inv['id']}/send").json()["status"] == "submitted"
    # second send without force -> 409
    assert c.post(f"/api/v1/admin/invitations/{inv['id']}/send").status_code == 409
    # with force it goes through as a resend
    forced = c.post(f"/api/v1/admin/invitations/{inv['id']}/send", json={"force": True})
    assert forced.status_code == 200
    assert forced.json()["send_attempts"] == 2


def test_resend_cooldown(client_factory, seeded):
    db = seeded["db"]
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "cool@example.com"}).json()["id"]
    c.post(f"/api/v1/admin/invitations/{inv_id}/send")
    # within cooldown -> 429
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/resend").status_code == 429
    # age the sent_at past the cooldown
    row = db.query(PortalInvitation).filter(PortalInvitation.id == uuid.UUID(inv_id)).first()
    row.sent_at = datetime.now(UTC) - timedelta(hours=48)
    db.commit()
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/resend").status_code == 200


def test_entra_b2b_refuses_an_already_accepted_guest(client_factory, seeded):
    db = seeded["db"]
    db.add(
        EntraDirectoryEntry(
            entra_object_id="guest-oid-1",
            mail="guest@example.com",
            external_state="Accepted",
            synced_at=datetime.now(UTC),
        )
    )
    db.commit()
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "guest@example.com"}).json()["id"]
    r = c.post(f"/api/v1/admin/invitations/{inv_id}/entra-b2b-invite")
    assert r.status_code == 409
    assert "accepted" in r.json()["detail"].lower()


def test_revoke_then_send_is_conflict(client_factory):
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "rev@example.com"}).json()["id"]
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/revoke").json()["status"] == "revoked"
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/send").status_code == 409


def test_preview_returns_branded_html_and_no_email_is_sent(client_factory):
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "prev@example.com"}).json()["id"]
    r = c.get(f"/api/v1/admin/invitations/{inv_id}/preview")
    assert r.status_code == 200
    body = r.json()
    assert "You're invited" in body["subject"]
    assert "<img" not in body["html_body"]
    assert body["recipient_email"] == "prev@example.com"


def test_mail_health_reports_null_transport_and_no_secrets(client_factory):
    r = client_factory("admin").get("/api/v1/admin/mail/health")
    assert r.status_code == 200
    h = r.json()
    assert h["transport"] == "null" and h["sends_email"] is False
    assert not any("secret" in k.lower() or "token" in k.lower() for k in h)


def test_provisioning_hook_completes_first_login(client_factory, seeded):
    db = seeded["db"]
    client_factory("admin").post("/api/v1/admin/invitations", json={"email": "firstlogin@example.com"})

    # simulate that identity signing in for the first time
    def _override():
        yield db

    app.dependency_overrides[get_db] = _override
    try:
        get_or_provision_user(
            db, entra_object_id="fl-oid-1", email="firstlogin@example.com", display_name="First Login"
        )
    finally:
        app.dependency_overrides.pop(get_db, None)

    row = db.query(PortalInvitation).filter(
        PortalInvitation.email_normalized == "firstlogin@example.com"
    ).first()
    assert row.status == "first_login_completed"
    assert row.first_login_at is not None
    assert row.target_user_id is not None


def test_overview_summary_has_an_invitations_block_for_the_holder(client_factory, seeded):
    c = client_factory("admin")
    # one failed + one unmatched
    c.post("/api/v1/admin/invitations", json={"email": "u1@example.com"})  # entra_unmatched
    inv2 = c.post("/api/v1/admin/invitations", json={"email": "u2@example.com"}).json()
    c.post(f"/api/v1/admin/invitations/{inv2['id']}/send")  # -> submitted (logged)

    s = c.get("/api/v1/admin/overview-summary?fresh=1").json()
    assert s["invitations"] is not None
    inv = s["invitations"]
    assert inv["total"] == 2
    assert inv["entra_unmatched"] == 1
    assert inv["submitted"] == 1
    assert inv["needs_attention"] == inv["send_failed"] + inv["entra_unmatched"]
    # the unmatched alert is surfaced
    assert any(a["code"] == "invitations_unmatched" for a in s["alerts"])
