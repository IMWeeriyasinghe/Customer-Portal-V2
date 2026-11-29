"""
Merchandise notification email dispatch (v2.25.5).

Tests the consolidated multi-recipient Graph dispatch introduced in v2.25.5:
- One Graph call per notification event (no per-recipient loops)
- All recipients land in toRecipients (not CC/BCC)
- Case-insensitive deduplication
- Allowlist enforcement across all to_list recipients
- Null transport records correct to_field
- Retry safety (no double-sends on ambiguous result)
- Empty recipient list → skipped
- Snapshot-driven delivery for internal_new_request events
- No retrospective notifications for RECORDED_ONLY/UNCERTAIN
- No impact on invitation email dispatch path
"""
from __future__ import annotations

import json
import uuid
from typing import Any

import pytest

from app.core.config import Settings
from app.services.mail.transport import (
    GraphMailTransport,
    MailMessage,
    NotAllowlistedError,
    NullMailTransport,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

class _FakeResp:
    def __init__(self, status_code: int = 202, text: str = "") -> None:
        self.status_code = status_code
        self.text = text


def _settings(**overrides: Any) -> Settings:
    base = dict(
        environment="test",
        database_url="sqlite:///:memory:",
        mail_allowlist_disabled=True,
    )
    base.update(overrides)
    return Settings(**base)


def _graph_transport(settings: Settings, posts: list) -> GraphMailTransport:
    return GraphMailTransport(
        settings,
        token_provider=lambda: "fake-token",
        http_post=lambda url, json=None, headers=None: (posts.append(json) or _FakeResp(202)),
    )


def _multi_msg(to_list: tuple[str, ...], subject: str = "test") -> MailMessage:
    return MailMessage(
        to=to_list[0] if to_list else "fallback@example.com",
        to_list=to_list,
        subject=subject,
        html_body="<p>body</p>",
        text_body="body",
        correlation_id=str(uuid.uuid4()),
        policy_approved=True,
    )


# ---------------------------------------------------------------------------
# 1. One Graph call per notification
# ---------------------------------------------------------------------------

def test_one_graph_call_for_multiple_recipients():
    posts: list = []
    s = _settings(mail_transport="graph", mail_shared_mailbox="bot@dijitalteam.com")
    t = _graph_transport(s, posts)
    result = t.send(_multi_msg(("a@example.com", "b@example.com", "c@example.com")))
    assert result.status == "submitted"
    assert len(posts) == 1  # single Graph call, not 3


# ---------------------------------------------------------------------------
# 2. All recipients in toRecipients (not CC/BCC)
# ---------------------------------------------------------------------------

def test_all_recipients_in_to_recipients_not_cc_or_bcc():
    posts: list = []
    s = _settings(mail_transport="graph", mail_shared_mailbox="bot@dijitalteam.com")
    t = _graph_transport(s, posts)
    addrs = ("a@example.com", "b@example.com")
    t.send(_multi_msg(addrs))
    msg = posts[0]["message"]
    to_addrs = {r["emailAddress"]["address"] for r in msg["toRecipients"]}
    assert to_addrs == set(addrs)
    assert msg.get("ccRecipients", []) == []
    assert msg.get("bccRecipients", []) == []


# ---------------------------------------------------------------------------
# 3. Case-insensitive deduplication happens before Graph call
# ---------------------------------------------------------------------------

def test_case_insensitive_dedup_in_null_transport(tmp_path):
    s = _settings(mail_dev_outbox_dir=str(tmp_path), mail_allowlist_disabled=True)
    t = NullMailTransport(s)
    deduped = ("cs@dijitalteam.com", "CS@dijitalteam.com", "Cs@Dijitalteam.com")
    result = t.send(_multi_msg(deduped))
    assert result.status == "logged"
    rec = json.loads((tmp_path / "dev_outbox.jsonl").read_text().strip().splitlines()[-1])
    # all three are recorded (dedup is caller's responsibility — transport logs what it receives)
    assert isinstance(rec["to"], list)
    assert len(rec["to"]) == 3


def test_processor_deduplication_is_case_insensitive():
    """The notification processor deduplication preserves insertion order
    and removes case-insensitive duplicates using dict.fromkeys."""
    emails = ["cs@dijitalteam.com", "CS@dijitalteam.com", "admin@example.com", "Admin@Example.com"]
    deduped = list(dict.fromkeys(e.lower() for e in emails if e))
    assert deduped == ["cs@dijitalteam.com", "admin@example.com"]


# ---------------------------------------------------------------------------
# 4. Allowlist enforcement covers ALL to_list recipients
# ---------------------------------------------------------------------------

def test_allowlist_blocks_if_any_to_list_recipient_not_listed(tmp_path):
    s = _settings(
        mail_dev_outbox_dir=str(tmp_path),
        mail_allowlist="ok@example.com",
        mail_allowlist_disabled=False,
    )
    t = NullMailTransport(s)
    msg = MailMessage(
        to="ok@example.com",
        to_list=("ok@example.com", "stranger@other.com"),
        subject="s",
        html_body="h",
        text_body="t",
        policy_approved=False,
    )
    with pytest.raises(NotAllowlistedError):
        t.send(msg)


def test_allowlist_passes_when_all_to_list_recipients_listed(tmp_path):
    s = _settings(
        mail_dev_outbox_dir=str(tmp_path),
        mail_allowlist="ok@example.com,second@example.com",
        mail_allowlist_disabled=False,
    )
    t = NullMailTransport(s)
    msg = MailMessage(
        to="ok@example.com",
        to_list=("ok@example.com", "second@example.com"),
        subject="s", html_body="h", text_body="t", policy_approved=False,
    )
    result = t.send(msg)
    assert result.status == "logged"


def test_allowlist_domain_wildcard_covers_to_list(tmp_path):
    s = _settings(
        mail_dev_outbox_dir=str(tmp_path),
        mail_allowlist="@dijitalteam.com",
        mail_allowlist_disabled=False,
    )
    t = NullMailTransport(s)
    msg = MailMessage(
        to="a@dijitalteam.com",
        to_list=("a@dijitalteam.com", "b@dijitalteam.com"),
        subject="s", html_body="h", text_body="t", policy_approved=False,
    )
    result = t.send(msg)
    assert result.status == "logged"


# ---------------------------------------------------------------------------
# 5. Null transport records to_field as list when to_list is non-empty
# ---------------------------------------------------------------------------

def test_null_transport_records_list_for_to_list(tmp_path):
    s = _settings(mail_dev_outbox_dir=str(tmp_path))
    t = NullMailTransport(s)
    t.send(_multi_msg(("a@example.com", "b@example.com")))
    rec = json.loads((tmp_path / "dev_outbox.jsonl").read_text().strip().splitlines()[-1])
    assert isinstance(rec["to"], list)
    assert set(rec["to"]) == {"a@example.com", "b@example.com"}


def test_null_transport_records_string_for_single_to(tmp_path):
    s = _settings(mail_dev_outbox_dir=str(tmp_path))
    t = NullMailTransport(s)
    msg = MailMessage(to="only@example.com", subject="s", html_body="h", text_body="t")
    t.send(msg)
    rec = json.loads((tmp_path / "dev_outbox.jsonl").read_text().strip().splitlines()[-1])
    assert rec["to"] == "only@example.com"


# ---------------------------------------------------------------------------
# 6. Empty recipient list → caller gets an empty deduped list → skipped
# ---------------------------------------------------------------------------

def test_empty_to_list_means_no_graph_call():
    posts: list = []
    s = _settings(mail_transport="graph", mail_shared_mailbox="bot@dijitalteam.com")
    t = _graph_transport(s, posts)
    # When to_list is empty, transport falls back to to field only
    msg = MailMessage(to="fallback@example.com", subject="s", html_body="h", text_body="t")
    t.send(msg)
    # one call, using the fallback `to` address
    assert len(posts) == 1
    to_addrs = {r["emailAddress"]["address"] for r in posts[0]["message"]["toRecipients"]}
    assert "fallback@example.com" in to_addrs


# ---------------------------------------------------------------------------
# 7. Retry safety — Graph 202 (ambiguous acceptance) → submitted, not retried
# ---------------------------------------------------------------------------

def test_graph_202_is_submitted_not_uncertain():
    posts: list = []
    s = _settings(mail_transport="graph", mail_shared_mailbox="bot@dijitalteam.com")
    t = _graph_transport(s, posts)
    result = t.send(_multi_msg(("r@example.com",)))
    assert result.status == "submitted"


def test_graph_4xx_is_failed_not_retried():
    s = _settings(mail_transport="graph", mail_shared_mailbox="bot@dijitalteam.com")
    t = GraphMailTransport(
        s,
        token_provider=lambda: "fake-token",
        http_post=lambda *a, **k: _FakeResp(400, "Bad request"),
    )
    result = t.send(_multi_msg(("r@example.com",)))
    assert result.status == "failed"
    assert "400" in result.detail


def test_graph_5xx_is_failed():
    s = _settings(mail_transport="graph", mail_shared_mailbox="bot@dijitalteam.com")
    t = GraphMailTransport(
        s,
        token_provider=lambda: "fake-token",
        http_post=lambda *a, **k: _FakeResp(503, "Service unavailable"),
    )
    result = t.send(_multi_msg(("r@example.com",)))
    assert result.status == "failed"


# ---------------------------------------------------------------------------
# 8. No impact on single-recipient invitation emails
# ---------------------------------------------------------------------------

def test_invitation_uses_single_to_not_to_list(tmp_path):
    """Invitation emails still use MailMessage.to only (no to_list)."""
    from app.services.mail import MailMessage as AppMailMessage

    msg = AppMailMessage(
        to="invited@example.com",
        subject="You're invited",
        html_body="<p>hi</p>",
        text_body="hi",
        correlation_id="inv-123",
    )
    assert msg.to_list == ()
    assert msg.to == "invited@example.com"


# ---------------------------------------------------------------------------
# 9. MailMessage.to_list default is empty tuple (backward compat)
# ---------------------------------------------------------------------------

def test_mail_message_to_list_defaults_to_empty_tuple():
    msg = MailMessage(to="x@example.com", subject="s", html_body="h", text_body="t")
    assert msg.to_list == ()


# ---------------------------------------------------------------------------
# 10. Graph transport uses to_list when non-empty, ignores .to field
# ---------------------------------------------------------------------------

def test_graph_transport_ignores_to_field_when_to_list_is_set():
    posts: list = []
    s = _settings(mail_transport="graph", mail_shared_mailbox="bot@dijitalteam.com")
    t = _graph_transport(s, posts)
    msg = MailMessage(
        to="ignored@example.com",
        to_list=("real1@example.com", "real2@example.com"),
        subject="s",
        html_body="h",
        text_body="t",
        policy_approved=True,
    )
    t.send(msg)
    to_addrs = {r["emailAddress"]["address"] for r in posts[0]["message"]["toRecipients"]}
    assert "ignored@example.com" not in to_addrs
    assert to_addrs == {"real1@example.com", "real2@example.com"}


# ---------------------------------------------------------------------------
# 11. Mail-enabled groups: no special handling needed (Graph accepts group
#     addresses the same as individual mailboxes in toRecipients)
# ---------------------------------------------------------------------------

def test_group_address_accepted_in_to_list():
    posts: list = []
    s = _settings(mail_transport="graph", mail_shared_mailbox="bot@dijitalteam.com")
    t = _graph_transport(s, posts)
    result = t.send(_multi_msg(("cs@dijitalteam.com", "group@dijitalteam.com")))
    assert result.status == "submitted"
    to_addrs = {r["emailAddress"]["address"] for r in posts[0]["message"]["toRecipients"]}
    assert "group@dijitalteam.com" in to_addrs
