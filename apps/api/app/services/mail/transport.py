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

import base64
import html
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import Settings, get_settings
from app.services.mail.greeting import resolve_invitation_greeting

logger = logging.getLogger(__name__)


class NotAllowlistedError(RuntimeError):
    """A recipient is not on MAIL_ALLOWLIST and the allowlist is enforced."""


@dataclass(frozen=True)
class InlineImage:
    content_id: str
    filename: str
    mime: str
    data: bytes


@dataclass(frozen=True)
class MailMessage:
    to: str
    subject: str
    html_body: str
    text_body: str
    # Opaque correlation id echoed back on the result (invitation id).
    correlation_id: str = ""
    # Sender display name to request (Graph "from"). Exchange Online may still
    # override it with the shared mailbox's directory display name.
    from_name: str = ""
    # Set by the caller when the central invitation-policy service has already
    # authoritatively approved this recipient (env + DB allowlist, or the
    # production policy). The transport's own allowlist guard is then a no-op
    # backstop - the allowlist is still enforced, just one layer up.
    policy_approved: bool = False
    cc: tuple[str, ...] = ()
    # Inline (cid:) images referenced by the HTML body.
    inline_images: tuple[InlineImage, ...] = ()
    # When set, overrides `to` and sends a single email to all listed addresses
    # in one Graph toRecipients array. `to` must still be supplied for compat
    # but is ignored by the transport when to_list is non-empty.
    to_list: tuple[str, ...] = ()


# The invitation email's brand logo, embedded as an inline cid: attachment so
# no external asset is fetched by the recipient's mail client.
LOGO_CID = "dijital-team-logo"
_LOGO_PATH = Path(__file__).with_name("assets") / "dijital-team-logo.png"


@lru_cache(maxsize=1)
def load_logo_bytes() -> bytes:
    return _LOGO_PATH.read_bytes()


def invitation_logo_image() -> InlineImage:
    return InlineImage(
        content_id=LOGO_CID,
        filename="dijital-team-logo.png",
        mime="image/png",
        data=load_logo_bytes(),
    )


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


def sanitize_sender_display_name(raw: str, *, fallback: str = "Dijital Team Customer Portal") -> str:
    """
    The sender display name (``MAIL_FROM_NAME``) is a server-controlled
    setting - never a request/recipient-supplied value - but it still ends
    up in an outbound message header equivalent (the Graph ``from.name``
    field), so it gets the same defensive treatment any header value would:
    strip CR/LF/NUL and other control characters (a header-injection vector
    if this were ever a raw SMTP header, and simply invalid either way),
    collapse the rest to single spaces, and fall back to a safe default if
    what's left is empty. This never widens who mail can be addressed
    from - ``MAIL_FROM_ADDRESS``/the shared mailbox stay fixed.
    """
    if not raw:
        return fallback
    # Drop ASCII control characters (0x00-0x1F, 0x7F) outright - this is
    # where a literal CR/LF would live - then collapse any run of
    # whitespace left behind into a single space.
    cleaned = "".join(ch for ch in raw if ch >= " " and ch != "\x7f")
    cleaned = " ".join(cleaned.split()).strip()
    return cleaned or fallback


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
    # The central invitation-policy service is the authority; when it has
    # approved the recipient this backstop must not second-guess it (e.g. a
    # portal-managed DB allowlist entry, or an external recipient under the
    # production policy - neither is in the env MAIL_ALLOWLIST).
    if message.policy_approved:
        return
    recipients = list(message.to_list) if message.to_list else [message.to]
    for addr in recipients:
        if not _allowlisted(addr, settings):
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
        to_field = list(message.to_list) if message.to_list else message.to
        record = {
            "at": datetime.now(UTC).isoformat(),
            "transport": "null",
            "to": to_field,
            "cc": list(message.cc),
            "subject": message.subject,
            "correlation_id": message.correlation_id,
            "text_body": message.text_body,
        }
        try:
            with self._outbox_path().open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")
        except OSError:  # pragma: no cover - never fail a send on a log write
            logger.warning("dev_outbox write failed", exc_info=True)
        log_to = ", ".join(message.to_list) if message.to_list else message.to
        logger.info("NullMailTransport 'sent' to %s (subject=%r)", log_to, message.subject)
        return MailResult(status="logged", provider_message_id="", detail="null transport - nothing sent")

    def health(self) -> dict:
        return {
            "transport": "null",
            "sends_email": False,
            "allowlist_enforced": not self._settings.mail_allowlist_disabled,
            "allowlist": self._settings.mail_allowlist_list,
            "shared_mailbox": self._settings.mail_shared_mailbox or None,
            "portal_url": self._settings.portal_public_url or None,
            "environment": self._settings.environment,
            "invitation_policy": (self._settings.mail_invitation_policy or "").strip().lower() or "(unset)",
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

        to_addresses = list(message.to_list) if message.to_list else [message.to]
        graph_message: dict = {
            "subject": message.subject,
            "body": {"contentType": "HTML", "content": message.html_body},
            "toRecipients": [{"emailAddress": {"address": addr}} for addr in to_addresses],
        }
        # MAIL_FROM_NAME is a server-side Settings value - a caller/request
        # can never supply or override it. Sanitized defensively (strips
        # CR/LF/control characters) even though it never carries untrusted
        # input, since it lands in an outbound message header equivalent.
        # The sender ADDRESS is not set here at all - Exchange Online always
        # uses the shared mailbox's own address (MAIL_SHARED_MAILBOX); only
        # the display name is ever configurable.
        from_name = sanitize_sender_display_name(message.from_name or self._settings.mail_from_name)
        # Exchange Online may still substitute the mailbox's directory
        # display name at delivery - see the sender-name test + docs.
        graph_message["from"] = {"emailAddress": {"address": mailbox, "name": from_name}}
        if message.cc:
            graph_message["ccRecipients"] = [{"emailAddress": {"address": addr}} for addr in message.cc]
        if message.inline_images:
            graph_message["attachments"] = [
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": img.filename,
                    "contentType": img.mime,
                    "isInline": True,
                    "contentId": img.content_id,
                    "contentBytes": base64.b64encode(img.data).decode("ascii"),
                }
                for img in message.inline_images
            ]
        payload = {"message": graph_message, "saveToSentItems": True}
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
            log_to = ", ".join(to_addresses)
            logger.info(
                "GraphMailTransport submitted message to %s from %s (HTTP 202)", log_to, mailbox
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
            "environment": self._settings.environment,
            "invitation_policy": (self._settings.mail_invitation_policy or "").strip().lower() or "(unset)",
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


def _env_marker(environment: str) -> tuple[str, str]:
    """Returns (subject_prefix, non_production_banner_text) for the environment.
    Production (and the unit-test env) get no marker; Dev / UAT get an
    unmistakable non-production marker so a test invitation can never be
    mistaken for the real thing."""
    env = (environment or "").strip().lower()
    if env in ("dev", "azure-dev"):
        return (
            "[DEV TEST] ",
            "This is a non-production test invitation. Do not forward this email outside Dijital Team.",
        )
    if env == "uat":
        return (
            "[UAT TEST] ",
            "This is a non-production test invitation. Do not forward this email outside Dijital Team.",
        )
    return ("", "")


# --------------------------------------------------------------------------- #
# Branded invitation email - email-safe HTML, inline styles, one inline cid:  #
# logo (no externally hosted image / tracking pixel), plain-text alternative, #
# one recipient per message (never CC/BCC).                                   #
# --------------------------------------------------------------------------- #
def logo_data_uri() -> str:
    """The brand logo as a base64 ``data:`` URI - for the in-browser preview
    (``cid:`` references only resolve inside a real mail client)."""
    return "data:image/png;base64," + base64.b64encode(load_logo_bytes()).decode("ascii")


def render_invitation_email(
    *,
    recipient_email: str,
    first_name: str | None = None,
    portal_url: str,
    environment: str = "",
    logo_src: str | None = None,
) -> tuple[str, str, str]:
    """Returns (subject, html_body, text_body).

    ``portal_url`` is the one configured public portal URL for this
    environment (``Settings.portal_public_url``) - used verbatim for both the
    CTA button ``href`` and the visible fallback hyperlink, and never any
    other environment's URL. ``environment`` drives the Dev / UAT
    non-production subject prefix + body banner. ``logo_src`` defaults to the
    inline ``cid:`` attachment used in the delivered email; the preview
    endpoint passes a ``data:`` URI so the logo renders in the browser. All
    recipient-derived values are HTML-escaped.

    The salutation comes from the one shared resolver
    (``app.services.mail.greeting``): ``"Dear <First>,"`` from a known local
    ``first_name`` or the email local part, else ``"Hello,"``.
    """
    greeting = resolve_invitation_greeting(email=recipient_email, first_name=first_name)
    safe_greeting = html.escape(greeting)
    safe_url = html.escape(portal_url, quote=True)
    safe_logo_src = html.escape(logo_src or f"cid:{LOGO_CID}", quote=True)
    prefix, banner = _env_marker(environment)
    subject = f"{prefix}You're invited to the {BRAND_NAME}"

    banner_html = (
        f"""
      <tr><td style="padding:0 34px 18px;">
        <div style="border:1px solid #f3c9c6;background:#fdeceb;border-radius:10px;padding:11px 14px;
          font-size:12px;line-height:18px;color:#a5271f;">{html.escape(banner)}</div>
      </td></tr>"""
        if banner
        else ""
    )
    banner_text = f"{banner}\n\n" if banner else ""

    html_body = f"""\
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>Your {BRAND_NAME} invitation</title>
</head>
<body style="margin:0;padding:0;background-color:#eef1f5;color:#0f0b0a;
  font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;">Your secure customer workspace is ready.</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
  style="width:100%;background:#eef1f5;">
<tr><td align="center" style="padding:34px 14px;">
<table role="presentation" width="600" cellspacing="0" cellpadding="0" border="0" style="width:100%;
  max-width:600px;background:#ffffff;border:1px solid #e1e5eb;border-radius:16px;overflow:hidden;">
<tr><td style="height:6px;font-size:0;line-height:0;
  background:#f1592a;background-image:linear-gradient(90deg,#bf1e2e 0%,#f1592a 58%,#fcb040 100%);">&nbsp;</td></tr>
<tr><td style="padding:26px 34px 6px;">
  <img src="{safe_logo_src}" width="170" alt="Dijital Team"
    style="display:block;width:170px;max-width:60%;height:auto;border:0;">
</td></tr>
<tr><td style="padding:22px 34px 4px;">
  <div style="font-size:11px;line-height:16px;color:#bf1e2e;font-weight:700;
    text-transform:uppercase;letter-spacing:1px;">Your portal access is ready</div>
  <h1 style="margin:8px 0 12px;font-size:24px;line-height:30px;color:#0f0b0a;font-weight:600;">
    Welcome to the {BRAND_NAME}</h1>
  <p style="margin:0 0 8px;font-size:15px;line-height:23px;color:#344054;">{safe_greeting}</p>
  <p style="margin:0;font-size:15px;line-height:23px;color:#4d586b;">
    You've been invited to access the <strong style="color:#0f0b0a;">{BRAND_NAME}</strong>, your secure
    space for information and services shared with you by Dijital Team.</p>
</td></tr>{banner_html}
<tr><td style="padding:14px 34px 22px;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
    style="background:#fcfcfb;border:1px solid #e6e8ec;border-radius:10px;">
  <tr><td style="width:5px;background:#fcb040;font-size:0;line-height:0;">&nbsp;</td>
  <td style="padding:14px 16px;font-size:13px;line-height:20px;color:#566176;">
    <strong style="display:block;color:#8c4e21;font-size:11px;text-transform:uppercase;letter-spacing:.6px;">
      Simple, secure sign-in</strong>
    Sign in with your Microsoft account, or your Google account as a guest.
    There is no separate portal password to create.</td></tr></table>
</td></tr>
<tr><td style="padding:0 34px 28px;">
  <table role="presentation" cellspacing="0" cellpadding="0" border="0"><tr>
    <td bgcolor="#e55230" style="border-radius:8px;
      background-image:linear-gradient(105deg,#bf1e2e,#f1592a 66%,#ef8730);">
      <a href="{safe_url}" style="display:inline-block;padding:13px 22px;color:#ffffff;text-decoration:none;
        font-size:14px;line-height:18px;font-weight:700;border-radius:8px;">Access the Customer Portal &rarr;</a>
    </td></tr></table>
  <p style="margin:18px 0 4px;font-size:12px;line-height:18px;color:#667085;">
    If the button does not work, use this secure link:</p>
  <p style="margin:0;font-size:12px;line-height:18px;word-break:break-all;">
    <a href="{safe_url}" style="color:#bf1e2e;text-decoration:underline;">{safe_url}</a></p>
</td></tr>
<tr><td style="padding:18px 34px 22px;background:#fafafa;border-top:1px solid #e8ebf0;">
  <p style="margin:0 0 6px;font-size:12px;line-height:18px;color:#667085;">
    This invitation was sent by an authorised portal administrator. If you were not expecting it,
    you can safely ignore this email.</p>
  <p style="margin:0;font-size:11px;line-height:16px;color:#98a2b3;">&copy; Dijital Team Pty Ltd</p>
</td></tr>
</table></td></tr></table>
</body></html>"""

    text_body = (
        f"{banner_text}"
        f"Welcome to the {BRAND_NAME}\n\n"
        f"{greeting}\n\n"
        f"You've been invited to access the {BRAND_NAME}, your secure space for information "
        "and services shared with you by Dijital Team.\n\n"
        "Sign in with your Microsoft account - or your Google account as a guest - to access the "
        "portal. There is no separate portal password to create.\n\n"
        f"Access the Customer Portal: {portal_url}\n\n"
        "This invitation was sent by an authorised portal administrator. If you were not expecting "
        "it, you can safely ignore this email.\n"
    )
    return subject, html_body, text_body


# --------------------------------------------------------------------------- #
# Mail delivery test - a fixed, server-owned diagnostic message (2.3.1).      #
# Never an invitation: no token, no redemption URL, no client/employee data,  #
# no user-controlled content of any kind.                                    #
# --------------------------------------------------------------------------- #
def render_delivery_test_email(
    *,
    environment: str,
    correlation_id: str,
    sent_at_utc: str,
    logo_src: str | None = None,
) -> tuple[str, str, str]:
    """Returns (subject, html_body, text_body) for the fixed mail-delivery
    diagnostic. `environment` / `correlation_id` / `sent_at_utc` are all
    server-generated values, never request input, but are still escaped
    defensively before landing in the HTML body."""
    safe_logo_src = html.escape(logo_src or f"cid:{LOGO_CID}", quote=True)
    safe_env = html.escape(environment or "unknown")
    safe_corr = html.escape(correlation_id)
    safe_sent_at = html.escape(sent_at_utc)
    prefix, _banner = _env_marker(environment)
    subject = f"{prefix}Diji Customer Portal email delivery check"

    html_body = f"""\
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<meta name="supported-color-schemes" content="light">
<title>{BRAND_NAME} email delivery check</title>
</head>
<body style="margin:0;padding:0;background-color:#eef1f5;color:#0f0b0a;
  font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
  style="width:100%;background:#eef1f5;">
<tr><td align="center" style="padding:34px 14px;">
<table role="presentation" width="600" cellspacing="0" cellpadding="0" border="0" style="width:100%;
  max-width:600px;background:#ffffff;border:1px solid #e1e5eb;border-radius:16px;overflow:hidden;">
<tr><td style="height:6px;font-size:0;line-height:0;
  background:#f1592a;background-image:linear-gradient(90deg,#bf1e2e 0%,#f1592a 58%,#fcb040 100%);">&nbsp;</td></tr>
<tr><td style="padding:26px 34px 6px;">
  <img src="{safe_logo_src}" width="170" alt="Dijital Team"
    style="display:block;width:170px;max-width:60%;height:auto;border:0;">
</td></tr>
<tr><td style="padding:22px 34px 6px;">
  <div style="font-size:11px;line-height:16px;color:#bf1e2e;font-weight:700;
    text-transform:uppercase;letter-spacing:1px;">Email delivery check</div>
  <h1 style="margin:8px 0 12px;font-size:22px;line-height:28px;color:#0f0b0a;font-weight:600;">
    {BRAND_NAME} email delivery check</h1>
  <p style="margin:0 0 8px;font-size:15px;line-height:23px;color:#344054;">
    This is an authorised email-delivery diagnostic, sent by a Portal Administrator to confirm the
    mail channel is working.</p>
  <p style="margin:0 0 14px;font-size:15px;line-height:23px;color:#344054;font-weight:600;">
    This message does not grant portal access. No action is required.</p>
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
    style="background:#fcfcfb;border:1px solid #e6e8ec;border-radius:10px;">
    <tr><td style="width:5px;background:#fcb040;font-size:0;line-height:0;">&nbsp;</td>
    <td style="padding:14px 16px;font-size:13px;line-height:20px;color:#566176;">
      <strong style="display:block;color:#8c4e21;font-size:11px;text-transform:uppercase;letter-spacing:.6px;">
        Diagnostic details</strong>
      Environment: {safe_env}<br>
      Sent (UTC): {safe_sent_at}<br>
      Reference ID: {safe_corr}
    </td></tr></table>
</td></tr>
<tr><td style="padding:18px 34px 22px;background:#fafafa;border-top:1px solid #e8ebf0;">
  <p style="margin:0;font-size:11px;line-height:16px;color:#98a2b3;">&copy; Dijital Team Pty Ltd</p>
</td></tr>
</table></td></tr></table>
</body></html>"""

    text_body = (
        f"{BRAND_NAME} email delivery check\n\n"
        "This is an authorised email-delivery diagnostic, sent by a Portal Administrator to confirm "
        "the mail channel is working.\n\n"
        "This message does not grant portal access. No action is required.\n\n"
        f"Environment: {environment or 'unknown'}\n"
        f"Sent (UTC): {sent_at_utc}\n"
        f"Reference ID: {correlation_id}\n"
    )
    return subject, html_body, text_body
