"""
Portal Invitations mail transport (architecture plan §8).

Two implementations behind one Protocol:

* ``NullMailTransport`` (``MAIL_TRANSPORT=null``) - the **Dev default**.
  Logs and appends the message to a ``dev_outbox_*.json`` file. Sends
  nothing. The whole feature is testable through this.
* ``GraphMailTransport`` (``MAIL_TRANSPORT=graph``) - draft-then-send in a
  dedicated shared mailbox via Microsoft Graph, app-only token from
  ``DefaultAzureCredential``. Stays inert until IT completes the
  prerequisites (mailbox + ``Mail.Send`` application permission + admin
  consent) and the setting is flipped. A Graph ``202`` is a ``submitted``
  result - **never** ``delivered``.

Both go through the allowlist: a recipient not on ``MAIL_ALLOWLIST`` (email
or ``@domain``) is refused with ``NotAllowlistedError`` unless
``MAIL_ALLOWLIST_DISABLED=true`` - so no environment can accidentally email
the guest population, and the one permitted live recipient is explicit.
"""
from __future__ import annotations

import html
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class NotAllowlistedError(RuntimeError):
    """A recipient is not on MAIL_ALLOWLIST and the allowlist is enforced."""


@dataclass(frozen=True)
class MailMessage:
    to: str
    subject: str
    html_body: str
    text_body: str
    # Opaque correlation id echoed back on the result (invitation id).
    correlation_id: str = ""


@dataclass(frozen=True)
class MailResult:
    # "submitted" (accepted by the transport) | "logged" (null transport) |
    # "failed". Never "delivered" - delivery is not observable here.
    status: str
    provider_message_id: str = ""
    detail: str = ""
    extra: dict = field(default_factory=dict)


class MailTransport(Protocol):
    name: str

    def send(self, message: MailMessage) -> MailResult: ...

    def health(self) -> dict: ...


def _allowlisted(recipient: str, settings: Settings) -> bool:
    if settings.mail_allowlist_disabled:
        return True
    r = recipient.strip().lower()
    for entry in settings.mail_allowlist_list:
        if entry.startswith("@"):
            if r.endswith(entry):
                return True
        elif r == entry:
            return True
    return False


def _guard_allowlist(message: MailMessage, settings: Settings) -> None:
    if not _allowlisted(message.to, settings):
        raise NotAllowlistedError(
            f"{message.to!r} is not on MAIL_ALLOWLIST - refusing to send. "
            "Add it to MAIL_ALLOWLIST or set MAIL_ALLOWLIST_DISABLED=true."
        )


class NullMailTransport:
    """Dev default: writes to a dev_outbox file, sends nothing."""

    name = "null"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def _outbox_path(self) -> Path:
        base = self._settings.mail_dev_outbox_dir or "."
        d = Path(base)
        d.mkdir(parents=True, exist_ok=True)
        return d / "dev_outbox.jsonl"

    def send(self, message: MailMessage) -> MailResult:
        _guard_allowlist(message, self._settings)
        record = {
            "at": datetime.now(UTC).isoformat(),
            "transport": "null",
            "to": message.to,
            "subject": message.subject,
            "correlation_id": message.correlation_id,
            "text_body": message.text_body,
        }
        try:
            with self._outbox_path().open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        except OSError:  # pragma: no cover - never fail a send on a log write
            logger.warning("dev_outbox write failed", exc_info=True)
        logger.info("NullMailTransport 'sent' to %s (subject=%r)", message.to, message.subject)
        return MailResult(status="logged", provider_message_id="", detail="null transport - nothing sent")

    def health(self) -> dict:
        return {
            "transport": "null",
            "sends_email": False,
            "allowlist_enforced": not self._settings.mail_allowlist_disabled,
            "allowlist": self._settings.mail_allowlist_list,
            "shared_mailbox": self._settings.mail_shared_mailbox or None,
            "dev_outbox": str(self._outbox_path()),
        }


class GraphMailTransport:
    """
    Microsoft Graph draft-then-send. Constructed only when
    ``MAIL_TRANSPORT=graph``; ``send`` raises a clear error until the Graph
    client + credentials are wired (an explicit IT prerequisite). The
    allowlist still applies.
    """

    name = "graph"

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def send(self, message: MailMessage) -> MailResult:
        _guard_allowlist(message, self._settings)
        if not self._settings.mail_shared_mailbox:
            return MailResult(
                status="failed",
                detail=(
                    "graph transport selected but MAIL_SHARED_MAILBOX is unset - IT prerequisite "
                    "(shared mailbox + Graph Mail.Send app permission + admin consent) not yet met."
                ),
            )
        # The live Graph call (DefaultAzureCredential -> POST /users/{mbx}/
        # messages -> POST /messages/{id}/send) is deliberately not wired in
        # this change: enabling it is gated on the IT prerequisites and one
        # supervised send to the allowlisted address. Until then this path
        # reports a not-configured failure rather than pretending to send.
        return MailResult(
            status="failed",
            detail="graph transport is not enabled in this build (IT prerequisites pending)",
        )

    def health(self) -> dict:
        return {
            "transport": "graph",
            "sends_email": True,
            "configured": bool(self._settings.mail_shared_mailbox),
            "allowlist_enforced": not self._settings.mail_allowlist_disabled,
            "allowlist": self._settings.mail_allowlist_list,
            "shared_mailbox": self._settings.mail_shared_mailbox or None,
            "note": "Graph send stays inert until the IT prerequisites are confirmed.",
        }


def build_transport(settings: Settings | None = None) -> MailTransport:
    settings = settings or get_settings()
    if settings.mail_transport == "graph":
        return GraphMailTransport(settings)
    return NullMailTransport(settings)


_CACHED: dict[int, MailTransport] = {}


def get_transport(settings: Settings | None = None) -> MailTransport:
    settings = settings or get_settings()
    key = id(settings)
    if key not in _CACHED:
        _CACHED[key] = build_transport(settings)
    return _CACHED[key]


# --------------------------------------------------------------------------- #
# Branded invitation email - inline CSS only, no external asset, plain-text   #
# alternative part, one recipient per message (never CC/BCC).                 #
# --------------------------------------------------------------------------- #
def render_invitation_email(
    *,
    recipient_name: str,
    portal_url: str,
    from_name: str,
) -> tuple[str, str, str]:
    """Returns (subject, html_body, text_body)."""
    safe_name = html.escape(recipient_name or "there")
    safe_url = html.escape(portal_url)
    subject = f"You're invited to the {from_name}"
    html_body = f"""\
<div style="font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;background:#f7f7f5;padding:24px">
  <div style="max-width:520px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden">
    <div style="background:linear-gradient(135deg,#bf1e2e,#f1592a,#fcb040);height:6px"></div>
    <div style="padding:28px 28px 8px">
      <h1 style="margin:0 0 8px;font-size:20px;color:#1f2937">Hi {safe_name},</h1>
      <p style="margin:0 0 14px;font-size:14px;color:#374151;line-height:1.55">
        You've been invited to the {html.escape(from_name)}. Sign in with your Microsoft account
        (or your Google account as a guest) to get started - there's no separate password to set up.
      </p>
      <p style="margin:0 0 20px">
        <a href="{safe_url}" style="display:inline-block;background:#f1592a;color:#fff;text-decoration:none;
          padding:10px 18px;border-radius:8px;font-size:14px;font-weight:600">Open the portal</a>
      </p>
      <p style="margin:0 0 4px;font-size:12px;color:#6b7280">If the button doesn't work, paste this link:</p>
      <p style="margin:0 0 18px;font-size:12px;color:#6b7280;word-break:break-all">{safe_url}</p>
    </div>
    <div style="padding:14px 28px;border-top:1px solid #f0f0f0;font-size:11px;color:#9ca3af">
      This invitation was sent by a portal administrator. If you weren't expecting it, you can ignore this email.
    </div>
  </div>
</div>"""
    text_body = (
        f"Hi {recipient_name or 'there'},\n\n"
        f"You've been invited to the {from_name}. Sign in with your Microsoft account "
        f"(or your Google account as a guest) here:\n\n{portal_url}\n\n"
        "There's no separate password to set up. If you weren't expecting this, you can ignore it.\n"
    )
    return subject, html_body, text_body
