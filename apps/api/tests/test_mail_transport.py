"""
Portal Invitations mail transport (app/services/mail/transport.py).

The whole invitation feature is testable through the null transport: it
sends nothing, writes a dev_outbox line, and still enforces the allowlist.
The graph transport calls Microsoft Graph ``sendMail`` from a shared mailbox
with an app-only managed-identity token (no secret); its network + token
seams are injected here so no real Graph call is made.
"""
import json
import pathlib

import pytest

from app.core.config import Settings
from app.services.mail import (
    MailMessage,
    NotAllowlistedError,
    build_transport,
    render_invitation_email,
)
from app.services.mail.transport import GraphMailTransport


class _FakeResp:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text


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


def test_graph_transport_needs_a_shared_mailbox(tmp_path):
    s = Settings(mail_transport="graph", mail_allowlist="ok@gmail.com")  # no MAIL_SHARED_MAILBOX
    t = build_transport(s)
    assert t.name == "graph"
    res = t.send(_msg("ok@gmail.com"))
    assert res.status == "failed"
    assert "mail_shared_mailbox" in res.detail.lower()
    assert t.health()["sends_email"] is True and t.health()["configured"] is False


def test_graph_transport_still_enforces_the_allowlist(tmp_path):
    s = Settings(mail_transport="graph", mail_allowlist="ok@gmail.com",
                 mail_shared_mailbox="appassistant@dijitalteam.com")
    posted = []
    t = GraphMailTransport(s, token_provider=lambda: "fake-token",
                           http_post=lambda *a, **k: (posted.append((a, k)) or _FakeResp(202)))
    # a non-allowlisted recipient is refused before any Graph call
    with pytest.raises(NotAllowlistedError):
        t.send(_msg("stranger@example.com"))
    assert posted == []


def test_graph_transport_submits_on_202_and_never_says_delivered(tmp_path):
    s = Settings(mail_transport="graph", mail_allowlist="ok@gmail.com",
                 mail_shared_mailbox="appassistant@dijitalteam.com", mail_from_name="Dijital Team Portal")
    captured = {}

    def _post(url, *, json, headers):
        captured["url"] = url
        captured["json"] = json
        captured["auth"] = headers["Authorization"]
        return _FakeResp(202)

    t = GraphMailTransport(s, token_provider=lambda: "fake-token", http_post=_post)
    res = t.send(_msg("ok@gmail.com"))
    assert res.status == "submitted"
    assert res.status != "delivered"
    assert "202" in res.detail and "delivery" in res.detail.lower()
    # right mailbox + payload shape, bearer token attached
    assert captured["url"].endswith("/users/appassistant@dijitalteam.com/sendMail")
    assert captured["json"]["message"]["toRecipients"][0]["emailAddress"]["address"] == "ok@gmail.com"
    assert captured["json"]["saveToSentItems"] is True
    assert captured["auth"] == "Bearer fake-token"


def test_graph_transport_reports_failed_on_non_2xx(tmp_path):
    s = Settings(mail_transport="graph", mail_allowlist="ok@gmail.com",
                 mail_shared_mailbox="appassistant@dijitalteam.com")
    t = GraphMailTransport(s, token_provider=lambda: "fake-token",
                           http_post=lambda *a, **k: _FakeResp(403, '{"error":{"code":"ErrorAccessDenied"}}'))
    res = t.send(_msg("ok@gmail.com"))
    assert res.status == "failed"
    assert "403" in res.detail


def test_graph_transport_token_failure_does_not_raise(tmp_path):
    s = Settings(mail_transport="graph", mail_allowlist="ok@gmail.com",
                 mail_shared_mailbox="appassistant@dijitalteam.com")

    def _boom() -> str:
        raise RuntimeError("no managed identity available")

    res = GraphMailTransport(s, token_provider=_boom, http_post=lambda *a, **k: _FakeResp(202)).send(
        _msg("ok@gmail.com")
    )
    assert res.status == "failed"
    assert "token" in res.detail.lower()


def test_graph_health_reports_sender_and_no_secret_keys(tmp_path):
    s = Settings(mail_transport="graph", mail_allowlist="ok@gmail.com",
                 mail_shared_mailbox="appassistant@dijitalteam.com")
    h = build_transport(s).health()
    assert h["transport"] == "graph"
    assert h["sends_email"] is True and h["configured"] is True
    assert h["sender"] == "appassistant@dijitalteam.com"
    assert h["shared_mailbox"] == "appassistant@dijitalteam.com"
    assert h["allowlist_enforced"] is True and h["allowlist"] == ["ok@gmail.com"]
    keys = {k.lower() for k in h}
    for banned in ("password", "secret", "token", "client_secret", "credential"):
        assert not any(banned in k for k in keys)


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
    )
    # no environment -> production wording (no [DEV TEST] / [UAT TEST] prefix)
    assert subject == "You're invited to the Dijital Team Customer Portal"
    assert "https://portal.example.com" in html_body and "https://portal.example.com" in text_body
    assert "Ada Lovelace" in text_body
    # the delivered email references the logo as an inline cid: attachment -
    # no externally hosted image / tracking pixel
    assert 'src="cid:dijital-team-logo"' in html_body
    assert 'src="http' not in html_body
    assert "http://" not in html_body
    # the preview path can swap in a data: URI instead
    _s, preview_html, _t = render_invitation_email(
        recipient_name="Ada Lovelace",
        portal_url="https://portal.example.com",
        logo_src="data:image/png;base64,AAAA",
    )
    assert 'src="data:image/png;base64,AAAA"' in preview_html
    assert "cid:dijital-team-logo" not in preview_html


def test_render_invitation_email_brand_wording_and_cta():
    subject, html_body, text_body = render_invitation_email(
        recipient_name="Ada",
        portal_url="https://customerportal-dev.dijitalteam.com",
    )
    # new brand name everywhere; the old "Dijital Team Portal" wording is gone
    assert "Dijital Team Customer Portal" in subject
    assert "Dijital Team Customer Portal" in html_body
    assert "Dijital Team Customer Portal" in text_body
    assert "Dijital Team Portal" not in subject
    assert "Dijital Team Portal" not in html_body
    assert "Dijital Team Portal" not in text_body
    # heading + CTA label; the old CTA is gone
    assert "Welcome to the Dijital Team Customer Portal" in html_body
    assert "Access the Customer Portal" in html_body
    assert "Open the portal" not in html_body
    # sign-in explanation
    assert "no separate portal password to create" in html_body
    assert "no separate portal password to create" in text_body


def test_render_invitation_email_environment_markers():
    dev_subject, dev_html, dev_text = render_invitation_email(
        recipient_name="Ada", portal_url="https://customerportal-dev.dijitalteam.com", environment="azure-dev"
    )
    assert dev_subject == "[DEV TEST] You're invited to the Dijital Team Customer Portal"
    assert "non-production test invitation" in dev_html
    assert "Do not forward this email outside Dijital Team" in dev_text

    uat_subject, uat_html, _ = render_invitation_email(
        recipient_name="Ada", portal_url="https://customerportal-uat.dijitalteam.com", environment="uat"
    )
    assert uat_subject == "[UAT TEST] You're invited to the Dijital Team Customer Portal"
    assert "non-production test invitation" in uat_html

    prod_subject, prod_html, _ = render_invitation_email(
        recipient_name="Ada", portal_url="https://customerportal.dijitalteam.com", environment="prod"
    )
    assert prod_subject == "You're invited to the Dijital Team Customer Portal"
    assert "non-production test invitation" not in prod_html


def test_render_invitation_email_cta_and_fallback_share_one_url():
    url = "https://customerportal-dev.dijitalteam.com"
    _subject, html_body, _text = render_invitation_email(recipient_name="Ada", portal_url=url)
    # exactly one environment URL, used for BOTH the button and the fallback,
    # and the fallback is a real clickable <a>, not plain text
    assert html_body.count(f'href="{url}"') == 2
    assert f'>{url}</a>' in html_body
    assert "azurewebsites.net" not in html_body


def test_render_invitation_email_escapes_the_url():
    _s, html_body, _t = render_invitation_email(
        recipient_name="Ada", portal_url="https://x.example.com/?a=1&b=2"
    )
    # the & in the query string is HTML-escaped in the href
    assert "https://x.example.com/?a=1&amp;b=2" in html_body
    assert "?a=1&b=2" not in html_body


def test_only_the_invitations_api_reaches_the_mail_transport():
    """CRITICAL no-auto-email guard: the sending code (app.services.mail) must
    be importable from exactly one place - the invitations admin API. No
    scheduler, background worker, startup hook, provisioning path, migration
    or sync module may import it, so none of them can send an invitation."""
    import app

    root = pathlib.Path(app.__file__).parent
    allowed = {
        root / "api" / "v1" / "invitations.py",
        root / "services" / "mail" / "__init__.py",
        root / "services" / "mail" / "transport.py",
    }
    offenders = []
    for path in root.rglob("*.py"):
        if path in allowed:
            continue
        text = path.read_text(encoding="utf-8")
        if "app.services.mail" in text or "services.mail import" in text:
            offenders.append(str(path.relative_to(root)))
    assert offenders == [], (
        f"unexpected importer(s) of the mail transport: {offenders} - "
        "an invitation email could now be sent from outside the admin API"
    )
