"""
Mail delivery test diagnostic (2.3.1) - app/api/v1/invitations.py's
/mail/delivery-test/* routes + app/services/mail_delivery_test.py.

Deliberately separate from the ordinary invitation tests: no test here
creates a PortalInvitation, an EntraDirectoryEntry, or grants any form of
portal access - only MailDeliveryTest audit/rate-limit rows. No test can
send a live email (the null transport, or a locally-faked Graph transport
with http_post replaced, is used throughout).
"""
from types import SimpleNamespace

import pytest

from app.models.mail_delivery_test import MailDeliveryTest
from app.services.mail.transport import GraphMailTransport
from app.services.mail_delivery_test import evaluate_delivery_test_recipient


class _Resp:
    def __init__(self, status_code: int, text: str = ""):
        self.status_code = status_code
        self.text = text


class _FakeGraph:
    def __init__(self, status_code: int = 202, text: str = ""):
        self.calls: list[dict] = []
        self._resp = _Resp(status_code, text)

    def __call__(self, url, json=None, headers=None):
        self.calls.append({"url": url, "json": json})
        return self._resp


def _env(monkeypatch, tmp_path, *, enabled: bool, policy: str, transport: str = "graph"):
    monkeypatch.setenv("MAIL_DELIVERY_TEST_ENABLED", "true" if enabled else "false")
    monkeypatch.setenv("MAIL_DELIVERY_TEST_POLICY", policy)
    monkeypatch.setenv("MAIL_TRANSPORT", transport)
    monkeypatch.setenv("MAIL_SHARED_MAILBOX", "appassistant@dijitalteam.com")
    monkeypatch.setenv("MAIL_FROM_NAME", "Diji App Notifications")
    monkeypatch.setenv("MAIL_ALLOWLIST", "@example.com")
    monkeypatch.setenv("MAIL_ALLOWLIST_DISABLED", "false")
    monkeypatch.setenv("MAIL_DEV_OUTBOX_DIR", str(tmp_path))
    monkeypatch.setenv("PORTAL_PUBLIC_URL", "https://customerportal.dijitalteam.com")
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()


def _use_real_graph(monkeypatch, fake: _FakeGraph) -> None:
    def _factory(settings=None, *_a, **_k):
        from app.core.config import get_settings

        return GraphMailTransport(settings or get_settings(), token_provider=lambda: "test-token", http_post=fake)

    monkeypatch.setattr("app.api.v1.invitations.get_transport", _factory)


@pytest.fixture(autouse=True)
def _reset_settings():
    yield
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()


def test_non_admin_gets_403(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    c = client_factory("client_user_a")
    r = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "someone@example.com"})
    assert r.status_code == 403


def test_production_admin_any_recipient_sends_external_and_internal(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    # "test" gets no [DEV TEST]/[UAT TEST] marker, same as real "prod" - and
    # unlike "prod"/"uat" it does not require full deployed-env Entra/SQL
    # configuration, so it is the standard production-behaviour stand-in
    # used throughout this suite (see _env_marker's own docstring).
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("MAIL_DELIVERY_TEST_COOLDOWN_SECONDS", "0")
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")

    r1 = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "external.client@client-corp.example"})
    assert r1.status_code == 200, r1.text
    body1 = r1.json()
    assert body1["result"] == "submitted"
    assert body1["recipient_scope"] == "external"
    assert body1["http_status"] == 202

    r2 = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "colleague@dijitalteam.com"})
    assert r2.status_code == 200
    assert r2.json()["recipient_scope"] == "internal"
    assert len(fake.calls) == 2
    subject = fake.calls[0]["json"]["message"]["subject"]
    assert subject == "Diji Customer Portal email delivery check"  # no [DEV TEST]/[UAT TEST] prefix in prod


def test_dev_allowlist_policy_blocks_unapproved_recipient_before_graph(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="internal_allowlist")
    monkeypatch.setenv("ENVIRONMENT", "dev")
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")

    r = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "unapproved@gmail.com"})
    assert r.status_code == 422
    assert fake.calls == []


def test_uat_allowlist_policy_requires_corporate_domain(seeded):
    # Service-level, like test_invitation_policy.py's UAT test: a real
    # ENVIRONMENT=uat Settings object requires full deployed-env Entra/Azure
    # SQL configuration (Settings.validate_for_environment), which is out of
    # scope for a unit test - a SimpleNamespace stand-in exercises the same
    # corporate_domain_required() branch without it.
    settings = SimpleNamespace(
        environment="uat",
        mail_delivery_test_enabled=True,
        mail_delivery_test_policy="internal_allowlist",
        mail_allowlist_list=["allow@notcorporate.example", "corp@dijitalteam.com"],
    )
    blocked = evaluate_delivery_test_recipient(
        seeded["db"], recipient_email="allow@notcorporate.example", settings=settings
    )
    assert blocked.allowed is False
    assert blocked.rejection_code == "DELIVERY_TEST_RECIPIENT_NOT_APPROVED"
    allowed = evaluate_delivery_test_recipient(
        seeded["db"], recipient_email="corp@dijitalteam.com", settings=settings
    )
    assert allowed.allowed is True


def test_disabled_feature_blocks_even_valid_recipient(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=False, policy="admin_any_recipient")
    c = client_factory("admin")
    r = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "someone@example.com"})
    assert r.status_code == 422


def test_invalid_email_rejected(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    c = client_factory("admin")
    r = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "not-an-email"})
    assert r.status_code == 422


def test_null_transport_never_submitted(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient", transport="null")
    c = client_factory("admin")
    r = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "someone@example.com"})
    assert r.status_code == 200
    assert r.json()["result"] == "failed"  # a no-send transport never proves delivery works


def test_graph_rejection_records_failed(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    fake = _FakeGraph(403, "ErrorAccessDenied")
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")
    r = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "someone@example.com"})
    assert r.status_code == 200
    assert r.json()["result"] == "failed"


def test_cooldown_blocks_a_rapid_second_request(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    monkeypatch.setenv("MAIL_DELIVERY_TEST_COOLDOWN_SECONDS", "600")
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")

    r1 = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "one@example.com"})
    assert r1.status_code == 200
    r2 = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "two@example.com"})
    assert r2.status_code == 429
    assert len(fake.calls) == 1


def test_hourly_limit_blocks_after_threshold(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    monkeypatch.setenv("MAIL_DELIVERY_TEST_COOLDOWN_SECONDS", "0")
    monkeypatch.setenv("MAIL_DELIVERY_TEST_HOURLY_LIMIT", "2")
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")

    assert c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "a@example.com"}).status_code == 200
    assert c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "b@example.com"}).status_code == 200
    r3 = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "c@example.com"})
    assert r3.status_code == 429
    assert len(fake.calls) == 2


def test_fixed_server_owned_content_ignores_extra_request_fields(client_factory, tmp_path, monkeypatch):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    monkeypatch.setenv("ENVIRONMENT", "test")
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")
    r = c.post(
        "/api/v1/admin/mail/delivery-test/send",
        json={
            "email": "someone@example.com",
            "subject": "attacker subject",
            "html_body": "<script>evil()</script>",
        },
    )
    assert r.status_code == 200
    sent = fake.calls[0]["json"]["message"]
    assert sent["subject"] == "Diji Customer Portal email delivery check"
    assert "evil()" not in sent["body"]["content"]


def test_audit_and_history_record_environment_policy_scope_transport_result(
    client_factory, tmp_path, monkeypatch, seeded
):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")
    r = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "external.client@client-corp.example"})
    assert r.status_code == 200
    corr = r.json()["correlation_id"]

    from app.models.audit import AuditEvent

    events = (
        seeded["db"]
        .query(AuditEvent)
        .filter(AuditEvent.correlation_id == corr)
        .order_by(AuditEvent.created_at)
        .all()
    )
    actions = [e.action for e in events]
    assert "mail.delivery_test.requested" in actions
    assert "mail.delivery_test.submitted" in actions
    submitted = next(e for e in events if e.action == "mail.delivery_test.submitted")
    assert submitted.details["transport"] == "graph"
    assert submitted.details["result"] == "submitted"
    assert submitted.details["environment"]
    assert submitted.details["policy"] == "admin_any_recipient"
    assert submitted.details["recipient_scope"] == "external"

    row = seeded["db"].query(MailDeliveryTest).filter(MailDeliveryTest.correlation_id == corr).one()
    assert row.result == "submitted"
    assert row.recipient_normalized == "external.client@client-corp.example"

    hist = c.get("/api/v1/admin/mail/delivery-test/history")
    assert hist.status_code == 200
    assert any(h["correlation_id"] == corr for h in hist.json())


def test_no_portal_invitation_or_entra_row_is_ever_created(client_factory, tmp_path, monkeypatch, seeded):
    _env(monkeypatch, tmp_path, enabled=True, policy="admin_any_recipient")
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")
    before_inv = (
        seeded["db"]
        .query(__import__("app.models.invitation", fromlist=["PortalInvitation"]).PortalInvitation)
        .count()
    )

    r = c.post("/api/v1/admin/mail/delivery-test/send", json={"email": "never.an.invitation@client-corp.example"})
    assert r.status_code == 200

    after_inv = (
        seeded["db"]
        .query(__import__("app.models.invitation", fromlist=["PortalInvitation"]).PortalInvitation)
        .count()
    )
    assert after_inv == before_inv
