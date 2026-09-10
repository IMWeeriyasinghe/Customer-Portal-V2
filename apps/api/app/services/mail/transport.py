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
from collections.abc import Callable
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
        # User-facing: no internal configuration names / env-var instructions.
        raise NotAllowlistedError(
            "Invitation not sent. This email address is not currently approved for "
            "portal invitations. Add it to the Mail Allowlist and try again."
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
            "portal_url": self._settings.portal_public_url or None,
            "dev_outbox": str(self._outbox_path()),
        }


class GraphMailTransport:
    """
    Microsoft Graph ``sendMail`` from a shared mailbox.

    Auth is an **app-only** token from ``DefaultAzureCredential`` - on Azure
    App Service that resolves to the API's *system-assigned managed identity*
    (no mailbox password, client secret or stored bearer token anywhere).
    The identity needs the Graph ``Mail.Send`` application permission, and an
    Exchange Online **Application Access Policy** must restrict that identity
    to the one shared mailbox (``MAIL_SHARED_MAILBOX``) so it cannot send as
    any other user.

    A Graph ``202 Accepted`` is recorded as ``submitted`` - never
    ``delivered`` (delivery is not observable from ``sendMail``). The
    allowlist still applies, so even here only ``MAIL_ALLOWLIST`` recipients
    are ever contacted.

    ``token_provider`` / ``http_post`` are injection seams for tests only;
    in production both are ``None`` and the real credential + ``httpx`` are
    used.
    """

    name = "graph"
    _GRAPH_BASE = "https://graph.microsoft.com/v1.0"
    _GRAPH_SCOPE = "https://graph.microsoft.com/.default"
    _TIMEOUT_SECONDS = 20.0

    def __init__(
        self,
        settings: Settings,
        *,
        token_provider: Callable[[], str] | None = None,
        http_post: Callable[..., object] | None = None,
    ) -> None:
        self._settings = settings
        self._token_provider = token_provider
        self._http_post = http_post

    def _acquire_token(self) -> str:
        if self._token_provider is not None:
            return self._token_provider()
        from azure.identity import DefaultAzureCredential

        credential = DefaultAzureCredential(exclude_interactive_browser_credential=True)
        return credential.get_token(self._GRAPH_SCOPE).token

    def send(self, message: MailMessage) -> MailResult:
        _guard_allowlist(message, self._settings)
        mailbox = self._settings.mail_shared_mailbox
        if not mailbox:
            return MailResult(
                status="failed",
                detail=(
                    "graph transport selected but MAIL_SHARED_MAILBOX is unset - IT prerequisite "
                    "(shared mailbox + Graph Mail.Send app permission + admin consent) not yet met."
                ),
            )

        try:
            token = self._acquire_token()
        except Exception as exc:  # credential / MI failure - never raise out of the transport
            logger.warning("graph token acquisition failed", exc_info=True)
            return MailResult(
                status="failed",
                detail=f"managed-identity token acquisition failed: {type(exc).__name__}",
            )

        payload = {
            "message": {
                "subject": message.subject,
                "body": {"contentType": "HTML", "content": message.html_body},
                "toRecipients": [{"emailAddress": {"address": message.to}}],
            },
            "saveToSentItems": True,
        }
        url = f"{self._GRAPH_BASE}/users/{mailbox}/sendMail"
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        try:
            if self._http_post is not None:
                resp = self._http_post(url, json=payload, headers=headers)
            else:
                import httpx

                resp = httpx.post(url, json=payload, headers=headers, timeout=self._TIMEOUT_SECONDS)
        except Exception as exc:  # network / httpx error
            logger.warning("graph sendMail request failed", exc_info=True)
            return MailResult(
                status="failed",
                detail=f"graph sendMail transport error: {type(exc).__name__}",
            )

        status_code = getattr(resp, "status_code", 0)
        if status_code == 202:
            logger.info(
                "GraphMailTransport submitted invitation to %s from %s (HTTP 202)", message.to, mailbox
            )
            return MailResult(
                status="submitted",
                provider_message_id="",
                detail="graph sendMail accepted (HTTP 202) - submitted, not proof of delivery",
                extra={"http_status": 202},
            )
        body = (getattr(resp, "text", "") or "")[:512]
        logger.warning("graph sendMail non-2xx %s: %s", status_code, body)
        return MailResult(
            status="failed",
            detail=f"graph sendMail returned HTTP {status_code}: {body}",
            extra={"http_status": status_code},
        )

    def health(self) -> dict:
        return {
            "transport": "graph",
            "sends_email": True,
            "configured": bool(self._settings.mail_shared_mailbox),
            "sender": self._settings.mail_shared_mailbox or None,
            "from_name": self._settings.mail_from_name,
            "allowlist_enforced": not self._settings.mail_allowlist_disabled,
            "allowlist": self._settings.mail_allowlist_list,
            "shared_mailbox": self._settings.mail_shared_mailbox or None,
            "portal_url": self._settings.portal_public_url or None,
            "auth": "app-only via managed identity (DefaultAzureCredential); no secret stored",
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


# The product name shown in the invitation email (subject line + body copy).
# A fixed constant, deliberately NOT MAIL_FROM_NAME, so the wording cannot
# drift with an operator setting.
BRAND_NAME = "Dijital Team Customer Portal"


# --------------------------------------------------------------------------- #
# Branded invitation email - inline CSS only, no external asset, plain-text   #
# alternative part, one recipient per message (never CC/BCC).                 #
# --------------------------------------------------------------------------- #
def render_invitation_email(
    *,
    recipient_name: str,
    portal_url: str,
) -> tuple[str, str, str]:
    """Returns (subject, html_body, text_body).

    ``portal_url`` is the one configured public portal URL for this
    environment (``Settings.portal_public_url``); it is used verbatim for
    both the CTA button ``href`` and the visible fallback hyperlink. The
    caller validates it before sending; it is HTML-escaped here regardless.
    """
    safe_name = html.escape(recipient_name or "there")
    safe_url = html.escape(portal_url, quote=True)
    subject = f"You're invited to the {BRAND_NAME}"
    html_body = f"""\
<div style="font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;background:#f7f7f5;padding:24px">
  <div style="max-width:520px;margin:0 auto;background:#fff;border-radius:12px;overflow:hidden">
    <div style="background:linear-gradient(135deg,#bf1e2e,#f1592a,#fcb040);height:6px"></div>
    <div style="padding:28px 28px 8px">
      <h1 style="margin:0 0 8px;font-size:20px;color:#1f2937">Hi {safe_name},</h1>
      <p style="margin:0 0 12px;font-size:14px;color:#374151;line-height:1.55">
        You've been invited to the {BRAND_NAME}.
      </p>
      <p style="margin:0 0 20px;font-size:14px;color:#374151;line-height:1.55">
        Sign in with your Microsoft account&mdash;or your Google account as a guest&mdash;to access
        the portal. There is no separate password to create.
      </p>
      <p style="margin:0 0 20px">
        <a href="{safe_url}" style="display:inline-block;background:#f1592a;color:#fff;text-decoration:none;
          padding:10px 18px;border-radius:8px;font-size:14px;font-weight:600">Access the Customer Portal</a>
      </p>
      <p style="margin:0 0 4px;font-size:12px;color:#6b7280">If the button doesn't work, use this link:</p>
      <p style="margin:0 0 18px;font-size:12px;color:#6b7280;word-break:break-all">
        <a href="{safe_url}" style="color:#f1592a;text-decoration:underline">{safe_url}</a>
      </p>
    </div>
    <div style="padding:14px 28px;border-top:1px solid #f0f0f0;font-size:11px;color:#9ca3af">
      This invitation was sent by a portal administrator. If you weren't expecting it, you can ignore this email.
    </div>
  </div>
</div>"""
    text_body = (
        f"Hi {recipient_name or 'there'},\n\n"
        f"You've been invited to the {BRAND_NAME}.\n\n"
        "Sign in with your Microsoft account - or your Google account as a guest - "
        "to access the portal. There is no separate password to create.\n\n"
        f"{portal_url}\n"
    )
    return subject, html_body, text_body
