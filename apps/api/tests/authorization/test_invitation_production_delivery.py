"""
Regression coverage for the Production external-recipient delivery path.

Unlike the other invitation route tests (which replace the whole transport),
these drive the REAL ``GraphMailTransport`` - including its own allowlist
backstop - with only the network layer (token + HTTP POST) faked. That is the
layer a "Production external recipients are silently blocked" defect would
live in. No test here can send a live email: ``http_post`` is a local stub.
"""
import uuid

import pytest

from app.services.mail.transport import GraphMailTransport

pytestmark = pytest.mark.usefixtures("_graph_env")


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


@pytest.fixture
def _graph_env(monkeypatch, tmp_path):
    monkeypatch.setenv("MAIL_TRANSPORT", "graph")
    monkeypatch.setenv("MAIL_SHARED_MAILBOX", "appassistant@dijitalteam.com")
    monkeypatch.setenv("MAIL_FROM_NAME", "Diji App Notifications")
    monkeypatch.setenv("MAIL_ALLOWLIST", "")  # Production ships with an empty env allowlist
    monkeypatch.setenv("MAIL_ALLOWLIST_DISABLED", "false")
    monkeypatch.setenv("MAIL_DEV_OUTBOX_DIR", str(tmp_path))
    monkeypatch.setenv("PORTAL_PUBLIC_URL", "https://customerportal.dijitalteam.com")
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()
    yield
    config_mod.get_settings.cache_clear()


def _use_real_graph(monkeypatch, fake: _FakeGraph) -> None:
    def _factory(settings=None, *_a, **_k):
        from app.core.config import get_settings

        return GraphMailTransport(
            settings or get_settings(), token_provider=lambda: "test-token", http_post=fake
        )

    monkeypatch.setattr("app.api.v1.invitations.get_transport", _factory)


def _policy(monkeypatch, value: str) -> None:
    monkeypatch.setenv("MAIL_INVITATION_POLICY", value)
    from app.core import config as config_mod

    config_mod.get_settings.cache_clear()


def _create(client, db, email: str) -> str:
    from tests.authorization.test_portal_invitations import _make_entra_match

    _make_entra_match(db, email)
    return client.post("/api/v1/admin/invitations", json={"email": email}).json()["id"]


@pytest.mark.parametrize(
    "email,scope",
    [
        ("external.client@client-corp.example", "external"),
        ("colleague@dijitalteam.com", "internal"),
    ],
)
def test_production_policy_sends_external_and_internal_without_env_allowlist(
    client_factory, seeded, monkeypatch, email, scope
):
    _policy(monkeypatch, "production")
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")
    inv_id = _create(c, seeded["db"], email)

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/send")

    assert r.status_code == 200, r.text
    assert r.json()["delivery_status"] == "sent"
    assert len(fake.calls) == 1
    sent = fake.calls[0]
    assert sent["url"].endswith("/users/appassistant@dijitalteam.com/sendMail")
    assert sent["json"]["message"]["toRecipients"][0]["emailAddress"]["address"] == email
    assert sent["json"]["message"]["from"]["emailAddress"]["address"] == "appassistant@dijitalteam.com"

    from app.models.audit import AuditEvent

    ev = (
        seeded["db"]
        .query(AuditEvent)
        .filter(AuditEvent.action == "invitation.sent", AuditEvent.target_id == inv_id)
        .one()
    )
    assert ev.details["transport"] == "graph"
    assert ev.details["result"] == "submitted"
    assert ev.details["policy"] == "production"
    assert ev.details["recipient_scope"] == scope


def test_production_policy_resend_follows_the_same_external_path(client_factory, seeded, monkeypatch):
    _policy(monkeypatch, "production")
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")
    inv_id = _create(c, seeded["db"], "external.resend@client-corp.example")
    assert c.post(f"/api/v1/admin/invitations/{inv_id}/send").status_code == 200

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/resend", json={"force": True})

    assert r.status_code == 200, r.text
    assert r.json()["delivery_status"] == "sent"
    assert len(fake.calls) == 2


def test_internal_allowlist_policy_still_blocks_external_recipient_before_graph(
    client_factory, seeded, monkeypatch
):
    _policy(monkeypatch, "internal_allowlist")
    fake = _FakeGraph(202)
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")
    inv_id = _create(c, seeded["db"], "external.client@client-corp.example")

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/send")

    assert r.status_code == 422
    assert fake.calls == []  # Graph never reached (Dev/UAT protection intact)


def test_production_graph_rejection_records_failed_not_sent(client_factory, seeded, monkeypatch):
    _policy(monkeypatch, "production")
    fake = _FakeGraph(403, "ErrorAccessDenied")
    _use_real_graph(monkeypatch, fake)
    c = client_factory("admin")
    inv_id = _create(c, seeded["db"], "external.denied@client-corp.example")

    r = c.post(f"/api/v1/admin/invitations/{inv_id}/send")

    assert r.status_code == 200
    body = r.json()
    assert body["delivery_status"] == "failed"
    assert body["status"] == "send_failed"
    assert body["sent_at"] is None
    assert uuid.UUID(inv_id)
