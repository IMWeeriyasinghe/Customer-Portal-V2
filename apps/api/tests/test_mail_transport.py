"""
Portal Invitations mail transport (app/services/mail/transport.py).

The whole invitation feature must be testable through the null transport:
it sends nothing, writes a dev_outbox line, and still enforces the
allowlist. The graph transport stays inert (IT prerequisites pending).
"""
import json

import pytest

from app.core.config import Settings
from app.services.mail import (
    MailMessage,
    NotAllowlistedError,
    build_transport,
    render_invitation_email,
)


def _msg(to: str) -> MailMessage:
    return MailMessage(to=to, subject="Invite", html_body="<p>hi</p>", text_body="hi", correlation_id="inv-1")


def test_null_transport_is_the_default_and_sends_nothing(tmp_path):
    s = Settings(mail_dev_outbox_dir=str(tmp_path), mail_allowlist="ok@gmail.com")
    t = build_transport(s)
    assert t.name == "null"
    res = t.send(_msg("ok@gmail.com"))
    assert res.status == "logged"
    outbox = tmp_path / "dev_outbox.jsonl"
    assert outbox.exists()
    rec = json.loads(outbox.read_text(encoding="utf-8").splitlines()[-1])
    assert rec["to"] == "ok@gmail.com" and rec["transport"] == "null"
    assert rec["correlation_id"] == "inv-1"


def test_allowlist_refuses_a_non_listed_recipient(tmp_path):
    s = Settings(mail_dev_outbox_dir=str(tmp_path), mail_allowlist="ok@gmail.com,@dijitalteam.com")
    t = build_transport(s)
    with pytest.raises(NotAllowlistedError):
        t.send(_msg("stranger@example.com"))
    # a domain entry matches
    assert t.send(_msg("anyone@dijitalteam.com")).status == "logged"


def test_allowlist_can_be_explicitly_disabled(tmp_path):
    s = Settings(mail_dev_outbox_dir=str(tmp_path), mail_allowlist="", mail_allowlist_disabled=True)
    assert build_transport(s).send(_msg("anyone@example.com")).status == "logged"


def test_graph_transport_is_inert_until_prerequisites(tmp_path):
    s = Settings(mail_transport="graph", mail_allowlist="ok@gmail.com")
    t = build_transport(s)
    assert t.name == "graph"
    res = t.send(_msg("ok@gmail.com"))
    assert res.status == "failed"
    assert "prerequisite" in res.detail.lower() or "not enabled" in res.detail.lower()
    assert t.health()["sends_email"] is True and t.health()["configured"] is False


def test_health_never_leaks_secrets(tmp_path):
    s = Settings(mail_dev_outbox_dir=str(tmp_path), mail_allowlist="ok@gmail.com")
    h = build_transport(s).health()
    keys = {k.lower() for k in h}
    for banned in ("password", "secret", "token", "client_secret", "credential"):
        assert not any(banned in k for k in keys)


def test_render_invitation_email_is_self_contained():
    subject, html_body, text_body = render_invitation_email(
        recipient_name="Ada Lovelace",
        portal_url="https://portal.example.com",
        from_name="Dijital Team Portal",
    )
    assert "Dijital Team Portal" in subject
    assert "https://portal.example.com" in html_body and "https://portal.example.com" in text_body
    assert "Ada Lovelace" in text_body
    # no external asset / remote image
    assert "http://" not in html_body.replace("http://www.w3.org", "")
    assert "<img" not in html_body
