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
from app.models.audit import AuditEvent
from app.models.invitation import STATUS_REVOKED, EntraDirectoryEntry, PortalInvitation
from app.services.provisioning import get_or_provision_user


def _make_entra_match(db, email_normalized: str, *, state: str = "PendingAcceptance") -> None:
    """Add an entra_directory row so _match_confidence_for returns an email match
    (-> a reopened invitation reaches ready_to_send and can actually send)."""
    db.add(
        EntraDirectoryEntry(
            entra_object_id=f"oid-{uuid.uuid4()}",
            mail=email_normalized,
            external_state=state,
            synced_at=datetime.now(UTC),
        )
    )
    db.commit()


def _audit_count(db, action: str, target_id: str) -> int:
    return (
        db.query(AuditEvent)
        .filter(AuditEvent.action == action, AuditEvent.target_id == target_id)
        .count()
    )


@pytest.fixture(autouse=True)
def _null_transport(tmp_path, monkeypatch):
    monkeypatch.setenv("MAIL_TRANSPORT", "null")
    monkeypatch.setenv("MAIL_DEV_OUTBOX_DIR", str(tmp_path))
    monkeypatch.setenv("MAIL_ALLOWLIST", "@example.com,allow@gmail.com")
    # Dev/test invitation-delivery policy: only send to allowlisted recipients.
    monkeypatch.setenv("MAIL_INVITATION_POLICY", "internal_allowlist")
    # The one configured public portal URL (Dev value) - exercises the real
    # PORTAL_PUBLIC_URL setting rather than the local fallback.
    monkeypatch.setenv("PORTAL_PUBLIC_URL", "https://customerportal-dev.dijitalteam.com")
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
    # the team-scoped manager (a ClientManager) appears; unmatched by default.
    # "not_synced", not "none" (2.13.0) - this fresh test DB has never run an
    # Entra directory sync, so a genuine "none" would be a false claim; see
    # app/services/entra_directory.py's module docstring.
    assert any(c["entra_match"] == "not_synced" for c in r.json())


def test_candidate_display_name_prefers_graph_display_name_over_raw_upn(client_factory, seeded):
    """v2.13.1 - for someone who hasn't signed in yet, the Name column must
    show Graph's clean displayName ("Aaron Hore"), never the raw
    userPrincipalName, which for a B2B guest is a synthesized
    "user_domain.com#EXT#@tenant.onmicrosoft.com" string - confirmed live
    in Dev to be exactly what admins were seeing before this fix."""
    from app.models.employee import Employee

    db = seeded["db"]
    db.add(Employee(bamboo_employee_id="bp-display-name-test", manager_email="aaron.hore@harc.co"))
    db.add(
        EntraDirectoryEntry(
            entra_object_id="oid-aaron",
            mail="aaron.hore@harc.co",
            upn="aaron.hore_harc.co#EXT#@dijitalteam.onmicrosoft.com",
            display_name="Aaron Hore",
            synced_at=datetime.now(UTC),
        )
    )
    db.commit()

    r = client_factory("admin").get("/api/v1/admin/invitation-candidates")
    assert r.status_code == 200
    by_email = {c["email"]: c for c in r.json()}
    assert by_email["aaron.hore@harc.co"]["has_logged_in"] is False
    assert by_email["aaron.hore@harc.co"]["display_name"] == "Aaron Hore"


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
    assert body["status"] == "submitted"  # null transport still "records" the attempt
    assert body["send_attempts"] == 1
    assert body["sent_at"] is not None
    # ...but the delivery lifecycle - the authoritative "was an email actually
    # sent?" field - must never read "sent" for the null (no-send) transport.
    assert body["delivery_status"] == "disabled"
    assert body["delivery_reason"]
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
    # resend is also still a conflict on a revoked row (unchanged behaviour)
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/resend", json={"force": True}).status_code == 409


# --- Reopen a revoked invitation (Issue 2 fix) ------------------------------


def test_reopen_revoked_matched_recipient_resends_via_null_transport(client_factory, seeded, tmp_path):
    db = seeded["db"]
    c = client_factory("admin")
    _make_entra_match(db, "reopen.match@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "reopen.match@example.com"}).json()["id"]
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/send").json()["status"] == "submitted"
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/revoke").json()["status"] == "revoked"
    outbox = tmp_path / "dev_outbox.jsonl"
    lines_before = len(outbox.read_text(encoding="utf-8").splitlines()) if outbox.exists() else 0

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/reopen")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "retried"  # sent via null transport, never "delivered"
    # exactly one new dev_outbox line, no real email
    assert len(outbox.read_text(encoding="utf-8").splitlines()) == lines_before + 1
    # the reopen audit is recorded and the earlier revoke history is preserved
    assert _audit_count(db, "invitation.reopened", inv_id) == 1
    assert _audit_count(db, "invitation.revoked", inv_id) == 1
    assert _audit_count(db, "invitation.resent", inv_id) == 1


def test_reopen_with_send_false_only_reopens(client_factory, seeded, tmp_path):
    db = seeded["db"]
    c = client_factory("admin")
    _make_entra_match(db, "reopen.nosend@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "reopen.nosend@example.com"}).json()["id"]
    c.post(f"/api/v1/admin/invitations/{inv_id}/revoke")

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/reopen", json={"send": False})
    assert r.status_code == 200
    assert r.json()["status"] == "ready_to_send"
    assert _audit_count(db, "invitation.reopened", inv_id) == 1
    assert _audit_count(db, "invitation.resent", inv_id) == 0
    outbox = tmp_path / "dev_outbox.jsonl"
    assert not outbox.exists() or "reopen.nosend@example.com" not in outbox.read_text(encoding="utf-8").lower()


def test_reopen_entra_unmatched_recipient_is_not_reported_as_resent(client_factory, seeded, tmp_path):
    db = seeded["db"]
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "reopen.unmatched@example.com"}).json()["id"]
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/revoke").json()["status"] == "revoked"

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/reopen", json={"send": True})
    assert r.status_code == 200
    assert r.json()["status"] == "entra_unmatched"  # honest state, never "retried"
    assert _audit_count(db, "invitation.reopened", inv_id) == 1
    assert _audit_count(db, "invitation.resent", inv_id) == 0
    outbox = tmp_path / "dev_outbox.jsonl"
    assert not outbox.exists() or "reopen.unmatched@example.com" not in outbox.read_text(encoding="utf-8").lower()


def test_reopen_send_failure_not_allowlisted_keeps_reopen_durable(client_factory, seeded):
    """Case (a): the recipient is blocked by the invitation-delivery policy.
    The invitation ends send_failed and BOTH invitation.reopened and
    invitation.blocked_by_policy are persisted (the reopen is not rolled back)."""
    db = seeded["db"]
    c = client_factory("admin")
    _make_entra_match(db, "blocked@notallowed.test")  # not on the allowlist
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "blocked@notallowed.test"}).json()["id"]
    # move it to revoked directly (create leaves it ready_to_send once matched)
    c.post(f"/api/v1/admin/invitations/{inv_id}/revoke")

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/reopen")
    assert r.status_code == 422
    row = db.query(PortalInvitation).filter(PortalInvitation.id == uuid.UUID(inv_id)).first()
    db.refresh(row)
    assert row.status == "send_failed"
    assert _audit_count(db, "invitation.reopened", inv_id) == 1
    assert _audit_count(db, "invitation.blocked_by_policy", inv_id) == 1


def test_reopen_send_failure_transport_result_keeps_reopen_durable(client_factory, seeded, monkeypatch):
    """Case (b): transport returns MailResult(status='failed')."""
    db = seeded["db"]
    from app.services.mail import transport as transport_mod

    class _FailingTransport:
        name = "test-fail"

        def send(self, _message):
            return transport_mod.MailResult(status="failed", detail="simulated transport failure")

        def health(self):
            return {"transport": "test-fail", "sends_email": False}

    monkeypatch.setattr(transport_mod, "get_transport", lambda *_a, **_k: _FailingTransport())
    monkeypatch.setattr("app.api.v1.invitations.get_transport", lambda *_a, **_k: _FailingTransport())

    c = client_factory("admin")
    _make_entra_match(db, "reopen.txfail@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "reopen.txfail@example.com"}).json()["id"]
    c.post(f"/api/v1/admin/invitations/{inv_id}/revoke")

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/reopen")
    assert r.status_code == 200
    assert r.json()["status"] == "send_failed"
    assert _audit_count(db, "invitation.reopened", inv_id) == 1
    assert _audit_count(db, "invitation.send_failed", inv_id) == 1


def test_reopen_send_failure_transport_exception_keeps_reopen_durable(client_factory, seeded, monkeypatch):
    """Case (c): transport.send raises an unexpected exception - the new
    wrapper must still persist send_failed + invitation.send_failed, and the
    already-committed invitation.reopened must survive."""
    db = seeded["db"]

    class _RaisingTransport:
        name = "test-raise"

        def send(self, _message):
            raise RuntimeError("kaboom in transport")

        def health(self):
            return {"transport": "test-raise", "sends_email": False}

    monkeypatch.setattr("app.api.v1.invitations.get_transport", lambda *_a, **_k: _RaisingTransport())

    c = client_factory("admin")
    _make_entra_match(db, "reopen.raise@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "reopen.raise@example.com"}).json()["id"]
    c.post(f"/api/v1/admin/invitations/{inv_id}/revoke")

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/reopen")
    assert r.status_code == 502
    row = db.query(PortalInvitation).filter(PortalInvitation.id == uuid.UUID(inv_id)).first()
    db.refresh(row)
    assert row.status == "send_failed"
    assert _audit_count(db, "invitation.reopened", inv_id) == 1
    assert _audit_count(db, "invitation.send_failed", inv_id) == 1


def test_reopen_non_revoked_is_409(client_factory, seeded):
    db = seeded["db"]
    c = client_factory("admin")
    _make_entra_match(db, "reopen.notrevoked@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "reopen.notrevoked@example.com"}).json()["id"]
    r = c.post(f"/api/v1/admin/invitations/{inv_id}/reopen")
    assert r.status_code == 409
    assert "not revoked" in r.json()["detail"].lower()


def test_second_reopen_is_409_and_exactly_one_reopen_audit(client_factory, seeded):
    db = seeded["db"]
    c = client_factory("admin")
    _make_entra_match(db, "reopen.twice@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "reopen.twice@example.com"}).json()["id"]
    c.post(f"/api/v1/admin/invitations/{inv_id}/revoke")

    assert c.post(f"/api/v1/admin/invitations/{inv_id}/reopen", json={"send": False}).status_code == 200
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/reopen", json={"send": False}).status_code == 409
    assert _audit_count(db, "invitation.reopened", inv_id) == 1


def test_reopen_cas_is_atomic_compare_and_set(seeded):
    """Drive the guarded UPDATE directly: WHERE status='revoked' matches once,
    then never again - so two concurrent reopens can never both proceed."""
    db = seeded["db"]
    inv = PortalInvitation(
        email="cas@example.com", email_normalized="cas@example.com",
        status=STATUS_REVOKED, correlation_id=uuid.uuid4().hex,
    )
    db.add(inv)
    db.commit()

    def _cas() -> int:
        return (
            db.query(PortalInvitation)
            .filter(PortalInvitation.id == inv.id, PortalInvitation.status == STATUS_REVOKED)
            .update({"status": "ready_to_send"}, synchronize_session=False)
        )

    assert _cas() == 1
    assert _cas() == 0


def test_reopen_requires_permission_and_blocks_view_as(client_factory, seeded):
    db = seeded["db"]
    c = client_factory("admin")
    _make_entra_match(db, "reopen.perm@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "reopen.perm@example.com"}).json()["id"]
    c.post(f"/api/v1/admin/invitations/{inv_id}/revoke")
    assert client_factory("client_user_a").post(
        f"/api/v1/admin/invitations/{inv_id}/reopen"
    ).status_code == 403
    assert client_factory(None).post(f"/api/v1/admin/invitations/{inv_id}/reopen").status_code == 401


def test_get_single_invitation(client_factory, seeded):
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "single@example.com"}).json()["id"]
    got = c.get(f"/api/v1/admin/invitations/{inv_id}")
    assert got.status_code == 200 and got.json()["id"] == inv_id
    assert c.get(f"/api/v1/admin/invitations/{uuid.uuid4()}").status_code == 404
    assert client_factory("client_user_a").get(f"/api/v1/admin/invitations/{inv_id}").status_code == 403


def test_preview_returns_branded_html_and_no_email_is_sent(client_factory, tmp_path):
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "prev@example.com"}).json()["id"]
    r = c.get(f"/api/v1/admin/invitations/{inv_id}/preview")
    assert r.status_code == 200
    body = r.json()
    html_body = body["html_body"]
    # new subject + brand name + Dev non-production marker; old wording absent
    assert body["subject"] == "[DEV TEST] You're invited to the Dijital Team Customer Portal"
    assert body["environment"] == "dev" and body["is_non_production"] is True
    assert "Dijital Team Customer Portal" in html_body
    assert "Dijital Team Portal" not in html_body
    assert "Welcome to the Dijital Team Customer Portal" in html_body
    # Dev non-production banner in the body
    assert "non-production test invitation" in html_body
    # new CTA; old CTA absent
    assert "Access the Customer Portal" in html_body
    assert "Open the portal" not in html_body
    # the friendly Dev URL is present; the raw App Service URL is not
    assert "customerportal-dev.dijitalteam.com" in html_body
    assert "azurewebsites.net" not in html_body
    # exactly one environment URL, shared by the CTA button and the clickable
    # fallback link (2 hrefs, no other portal URLs)
    assert html_body.count('href="https://customerportal-dev.dijitalteam.com"') == 2
    assert "customerportal-uat.dijitalteam.com" not in html_body
    assert "customerportal.dijitalteam.com" not in html_body.replace(
        "customerportal-dev.dijitalteam.com", ""
    )
    # the preview renders the logo inline as a data: URI (a cid: reference
    # only resolves in a real mail client); never an externally hosted image
    assert 'src="data:image/png;base64,' in html_body
    assert "cid:dijital-team-logo" not in html_body
    assert "http://" not in html_body and "https://customerportal" in html_body
    assert 'src="http' not in html_body
    assert body["recipient_email"] == "prev@example.com"
    # nothing was sent
    outbox = tmp_path / "dev_outbox.jsonl"
    assert not outbox.exists()


def test_preview_fails_closed_when_portal_url_missing(client_factory, monkeypatch):
    from app.core import config as config_mod

    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "prev2@example.com"}).json()["id"]
    monkeypatch.setenv("PORTAL_PUBLIC_URL", "portal.dijitalteam.com")  # no scheme -> invalid
    config_mod.get_settings.cache_clear()
    r = c.get(f"/api/v1/admin/invitations/{inv_id}/preview")
    assert r.status_code == 500
    assert "portal public url" in r.json()["detail"].lower()


# --- No automatic email is ever sent (CRITICAL no-auto-email requirement) ----


def test_creating_an_invitation_sends_no_email(client_factory, tmp_path):
    c = client_factory("admin")
    r = c.post("/api/v1/admin/invitations", json={"email": "create.nosend@example.com"})
    assert r.status_code == 201
    assert r.json()["status"] in ("entra_unmatched", "ready_to_send")
    assert r.json()["send_attempts"] == 0
    assert r.json()["sent_at"] is None
    outbox = tmp_path / "dev_outbox.jsonl"
    assert not outbox.exists()


def test_listing_eligible_recipients_sends_no_email(client_factory, seeded, tmp_path):
    c = client_factory("admin")
    assert c.get("/api/v1/admin/invitation-candidates").status_code == 200
    assert c.get("/api/v1/admin/invitations").status_code == 200
    outbox = tmp_path / "dev_outbox.jsonl"
    assert not outbox.exists()


def test_send_fails_closed_when_portal_url_is_invalid(client_factory, seeded, tmp_path, monkeypatch):
    from app.core import config as config_mod

    db = seeded["db"]
    c = client_factory("admin")
    _make_entra_match(db, "closed@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "closed@example.com"}).json()["id"]

    monkeypatch.setenv("PORTAL_PUBLIC_URL", "not-a-valid-url")
    config_mod.get_settings.cache_clear()
    r = c.post(f"/api/v1/admin/invitations/{inv_id}/send")
    assert r.status_code == 500

    row = db.query(PortalInvitation).filter(PortalInvitation.id == uuid.UUID(inv_id)).first()
    db.refresh(row)
    assert row.status == "send_failed"
    assert _audit_count(db, "invitation.send_failed", inv_id) == 1
    assert _audit_count(db, "invitation.sent", inv_id) == 0
    # the transport was never reached - no outbox line
    outbox = tmp_path / "dev_outbox.jsonl"
    assert not outbox.exists()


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


# --------------------------------------------------------------------------- #
# Delivery-status semantics (separate from the invitation-record `status`) -  #
# final release-closing brief §2/§9.                                          #
# --------------------------------------------------------------------------- #
def test_graph_transport_success_records_sent(client_factory, seeded, monkeypatch):
    db = seeded["db"]
    from app.services.mail import transport as transport_mod

    class _OkTransport:
        name = "graph"

        def send(self, _message):
            return transport_mod.MailResult(status="submitted", detail="graph sendMail accepted (HTTP 202)")

        def health(self):
            return {"transport": "graph", "sends_email": True}

    monkeypatch.setattr("app.api.v1.invitations.get_transport", lambda *_a, **_k: _OkTransport())

    c = client_factory("admin")
    _make_entra_match(db, "graph.ok@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "graph.ok@example.com"}).json()["id"]
    r = c.post(f"/api/v1/admin/invitations/{inv_id}/send")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "submitted"
    assert body["delivery_status"] == "sent"
    assert body["delivery_reason"] == ""
    assert body["sent_at"] is not None


def test_graph_transport_failure_records_failed_never_sent(client_factory, seeded, monkeypatch):
    db = seeded["db"]
    from app.services.mail import transport as transport_mod

    class _DeniedTransport:
        name = "graph"

        def send(self, _message):
            return transport_mod.MailResult(status="failed", detail="graph sendMail returned HTTP 403: Forbidden")

        def health(self):
            return {"transport": "graph", "sends_email": True}

    monkeypatch.setattr("app.api.v1.invitations.get_transport", lambda *_a, **_k: _DeniedTransport())

    c = client_factory("admin")
    _make_entra_match(db, "graph.denied@example.com")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "graph.denied@example.com"}).json()["id"]
    r = c.post(f"/api/v1/admin/invitations/{inv_id}/send")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "send_failed"
    assert body["delivery_status"] == "failed"
    assert body["delivery_reason"]


def test_policy_block_records_blocked_delivery_status(client_factory, seeded):
    c = client_factory("admin")
    # not on the allowlist, no + tag needed - a plain external address under
    # internal_allowlist policy is refused before the transport is reached.
    inv_id = c.post(
        "/api/v1/admin/invitations", json={"email": "outsider@not-allowed.example"}
    ).json()["id"]
    r = c.post(f"/api/v1/admin/invitations/{inv_id}/send")
    assert r.status_code == 422
    row = seeded["db"].query(PortalInvitation).filter(PortalInvitation.id == uuid.UUID(inv_id)).first()
    seeded["db"].refresh(row)
    assert row.delivery_status == "blocked"
    assert row.delivery_reason
    assert row.sent_at is None


def test_never_configured_invitation_has_not_attempted_delivery_status(client_factory, seeded):
    c = client_factory("admin")
    inv = c.post("/api/v1/admin/invitations", json={"email": "never.sent@example.com"}).json()
    assert inv["delivery_status"] == "not_attempted"
    assert inv["sent_at"] is None


def test_delivery_state_label_is_derived_from_transport_and_policy_together(client_factory, monkeypatch):
    """§4 of the brief: the Production banner must never say 'enabled' from
    policy alone - it has to agree with the transport actually in use."""
    from app.api.v1 import invitations as inv_mod

    # graph + production -> enabled
    assert inv_mod.delivery_state_label(
        environment="prod", transport_name="graph", policy="production"
    ) == (True, "Production — Live client delivery enabled")
    # null + production -> explicitly NOT enabled, never the "enabled" wording
    assert inv_mod.delivery_state_label(
        environment="prod", transport_name="null", policy="production"
    ) == (False, "Production configured, but email delivery disabled")
    # graph + internal_allowlist -> internal test delivery enabled
    assert inv_mod.delivery_state_label(
        environment="uat", transport_name="graph", policy="internal_allowlist"
    ) == (True, "UAT — Internal test delivery enabled")
    # null + internal_allowlist -> internal test delivery disabled
    assert inv_mod.delivery_state_label(
        environment="uat", transport_name="null", policy="internal_allowlist"
    ) == (False, "UAT — Internal test delivery disabled")


def test_mail_health_endpoint_exposes_delivery_enabled_and_label(client_factory):
    r = client_factory("admin").get("/api/v1/admin/mail/health")
    assert r.status_code == 200
    body = r.json()
    assert body["transport"] == "null"
    assert body["delivery_enabled"] is False
    assert "disabled" in body["delivery_label"].lower()


def test_invitation_greeting_is_consistent_across_send_resend_batch_and_preview(
    client_factory, seeded, monkeypatch
):
    """CP-04 (v2.30.0): initial send, forced resend, bulk send and the preview
    all render the same "Dear <First>," salutation in both HTML and text."""
    from app.services.mail import transport as transport_mod

    sent: list = []

    class _Capture:
        name = "capture"

        def send(self, message):
            sent.append(message)
            return transport_mod.MailResult(status="disabled", detail="captured")

        def health(self):
            return {"transport": "capture", "sends_email": False}

    monkeypatch.setattr("app.api.v1.invitations.get_transport", lambda *_a, **_k: _Capture())
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "yasiru.desilva@example.com"}).json()["id"]
    generic_id = c.post("/api/v1/admin/invitations", json={"email": "info@example.com"}).json()["id"]

    assert c.post(f"/api/v1/admin/invitations/{inv_id}/send").status_code == 200
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/resend", json={"force": True}).status_code == 200
    assert c.post(
        "/api/v1/admin/invitations/send-batch", json={"ids": [inv_id, generic_id], "force": True}
    ).status_code == 200
    preview = c.get(f"/api/v1/admin/invitations/{inv_id}/preview").json()

    personal = [m for m in sent if m.to.lower().startswith("yasiru")]
    assert len(personal) == 3
    for html_body, text_body in [(m.html_body, m.text_body) for m in personal] + [
        (preview["html_body"], preview["text_body"])
    ]:
        assert ">Dear Yasiru,</p>" in html_body
        assert text_body.count("Dear Yasiru,") == 1
        assert "Hi yasiru" not in html_body + text_body
    generic = [m for m in sent if m.to.lower() == "info@example.com"]
    assert generic and ">Hello,</p>" in generic[0].html_body and "Hello,\n" in generic[0].text_body


def test_invitation_greeting_uses_locally_synced_employee_first_name(client_factory, seeded):
    from app.models.employee import Employee

    db = seeded["db"]
    db.add(
        Employee(
            bamboo_employee_id="greet-1", first_name="Yasiru", preferred_name="Yas",
            last_name="De Silva", work_email="ywds@example.com",
        )
    )
    db.commit()
    c = client_factory("admin")
    inv_id = c.post("/api/v1/admin/invitations", json={"email": "YWDS@example.com"}).json()["id"]
    preview = c.get(f"/api/v1/admin/invitations/{inv_id}/preview").json()
    assert ">Dear Yas,</p>" in preview["html_body"] and "Dear Yas," in preview["text_body"]
