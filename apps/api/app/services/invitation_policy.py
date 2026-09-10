"""
Central invitation-delivery policy (one decision point for every send path).

`MAIL_INVITATION_POLICY` (server config only - never a request value) selects
the mode:

* ``internal_allowlist`` - Dev / UAT. The recipient must be an **enabled**
  entry on the effective allowlist (environment ``MAIL_ALLOWLIST`` entries
  plus enabled ``mail_recipient_allowlist`` rows). UAT additionally requires the
  recipient's parsed domain to equal ``dijitalteam.com``; Dev allows an
  explicitly-approved non-corporate address (the Dev test-recipient
  exception).
* ``production`` - Prod. Any eligible portal recipient (internal or external)
  may be sent to; the allowlist / domain are not a gate. Authorization, the
  explicit confirmation, invitation eligibility, auditing and idempotency
  still apply (enforced by the route + ``_do_send``).

Fail closed: an empty or unrecognised policy blocks every send. The Graph
mail service is only ever reached after ``evaluate_recipient`` returns
``allowed=True``.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from email.utils import parseaddr

from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.mail_allowlist import MailRecipientAllowlist

logger = logging.getLogger(__name__)

# Raised when mail_recipient_allowlist does not exist yet - i.e. the code is
# deployed but migration i5e6f7a8b9c0 has not been applied. The policy then
# falls back to the environment MAIL_ALLOWLIST only (fail-safe: it can only
# ever narrow who is reachable, never widen it).
_MISSING_TABLE_ERRORS = (OperationalError, ProgrammingError)

POLICY_INTERNAL_ALLOWLIST = "internal_allowlist"
POLICY_PRODUCTION = "production"
_VALID_POLICIES = frozenset({POLICY_INTERNAL_ALLOWLIST, POLICY_PRODUCTION})

# Environments (Settings.environment) that run the internal_allowlist policy in
# "corporate domain required" mode. Plain Dev / azure-dev keep the Dev
# test-recipient exception (an explicitly approved address may be non-corporate).
_CORPORATE_ONLY_ENVIRONMENTS = frozenset({"uat"})

INTERNAL_DOMAIN = "dijitalteam.com"

CODE_NOT_CONFIGURED = "INVITATION_POLICY_NOT_CONFIGURED"
CODE_INVALID = "INVITATION_POLICY_INVALID"
CODE_EXTERNAL_BLOCKED = "EXTERNAL_RECIPIENT_BLOCKED"
CODE_NOT_APPROVED = "RECIPIENT_NOT_APPROVED"
CODE_DISABLED = "RECIPIENT_DISABLED"
CODE_IMPERSONATION = "IMPERSONATION_NOT_ALLOWED"
CODE_NOT_ELIGIBLE = "INVITATION_NOT_ELIGIBLE"
CODE_ADDRESS_INVALID = "RECIPIENT_ADDRESS_INVALID"

# Safe, user-facing text - never exposes env-var names or internal config.
_MESSAGES = {
    CODE_NOT_CONFIGURED: (
        "Invitation delivery is not configured for this environment. "
        "Contact an administrator."
    ),
    CODE_INVALID: (
        "Invitation delivery is not configured correctly for this environment. "
        "Contact an administrator."
    ),
    CODE_EXTERNAL_BLOCKED: (
        "Invitation not sent. This environment can only send test invitations "
        "to Dijital Team email addresses."
    ),
    CODE_NOT_APPROVED: (
        "Invitation not sent. This email address is not currently approved for "
        "portal invitations. Add it to the Mail Allowlist and try again."
    ),
    CODE_DISABLED: (
        "Invitation not sent. This email address is on the Mail Allowlist but "
        "is currently disabled."
    ),
    CODE_IMPERSONATION: (
        "Invitations cannot be sent while viewing the portal as another user."
    ),
    CODE_NOT_ELIGIBLE: (
        "Invitation not sent. This invitation is not in a state that can be sent."
    ),
    CODE_ADDRESS_INVALID: (
        "Invitation not sent. The recipient email address is not valid."
    ),
}

# Deliberately strict: exactly one @, a dotted domain, no whitespace, no
# consecutive dots. Proper parsing (email.utils.parseaddr) happens first.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s.]+$")


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    environment: str
    policy: str
    normalized_recipient: str
    recipient_scope: str  # "internal" | "external" | "unknown"
    rejection_code: str | None = None
    user_message: str = ""


def normalize_recipient(raw: str) -> str:
    """Trim, unwrap a display-name form, lower-case."""
    _name, addr = parseaddr(raw or "")
    return (addr or raw or "").strip().lower()


def parsed_domain(normalized_email: str) -> str:
    if "@" not in normalized_email:
        return ""
    return normalized_email.rsplit("@", 1)[1].strip().lower()


def is_valid_email(normalized_email: str) -> bool:
    if not _EMAIL_RE.match(normalized_email):
        return False
    return ".." not in normalized_email


def _has_plus_addressing(normalized_email: str) -> bool:
    local = normalized_email.rsplit("@", 1)[0] if "@" in normalized_email else normalized_email
    return "+" in local


def _env_allowlisted(normalized_email: str, settings: Settings) -> bool:
    """The environment-configured MAIL_ALLOWLIST entries (exact address or
    ``@domain``). Kept for backward compatibility with existing env config."""
    for entry in settings.mail_allowlist_list:
        if entry.startswith("@"):
            if normalized_email.endswith(entry):
                return True
        elif normalized_email == entry:
            return True
    return False


def db_allowlist_entry(db: Session, normalized_email: str) -> MailRecipientAllowlist | None:
    try:
        return (
            db.query(MailRecipientAllowlist)
            .filter(MailRecipientAllowlist.normalized_email == normalized_email)
            .first()
        )
    except _MISSING_TABLE_ERRORS:  # migration i5e6f7a8b9c0 not applied yet
        db.rollback()
        logger.warning("mail_recipient_allowlist unavailable; using env allowlist only", exc_info=True)
        return None


def effective_allowlist(db: Session, settings: Settings) -> list[dict]:
    """The full effective allowlist for display: environment entries (read-only)
    plus portal-managed rows. Used by the admin UI."""
    out: list[dict] = []
    for entry in settings.mail_allowlist_list:
        out.append(
            {
                "normalized_email": entry,
                "enabled": True,
                "note": "",
                "source": "environment",
                "updated_at": None,
                "updated_by": None,
                "id": None,
            }
        )
    try:
        db_rows = (
            db.query(MailRecipientAllowlist)
            .order_by(MailRecipientAllowlist.normalized_email.asc())
            .all()
        )
    except _MISSING_TABLE_ERRORS:  # migration i5e6f7a8b9c0 not applied yet
        db.rollback()
        logger.warning("mail_recipient_allowlist unavailable; showing env entries only", exc_info=True)
        db_rows = []
    for row in db_rows:
        out.append(
            {
                "id": str(row.id),
                "normalized_email": row.normalized_email,
                "enabled": row.enabled,
                "note": row.note or "",
                "source": "portal_managed",
                "updated_at": row.updated_at,
                "updated_by": str(row.updated_by) if row.updated_by else None,
            }
        )
    return out


def corporate_domain_required(settings: Settings) -> bool:
    """True when the internal_allowlist policy also requires the corporate
    domain (UAT). Dev keeps the explicitly-approved-address exception."""
    return settings.environment in _CORPORATE_ONLY_ENVIRONMENTS


def evaluate_recipient(
    db: Session,
    *,
    recipient_email: str,
    settings: Settings,
    invitation_is_eligible: bool = True,
    is_impersonating: bool = False,
) -> PolicyDecision:
    env = settings.environment
    policy = (settings.mail_invitation_policy or "").strip().lower()
    normalized = normalize_recipient(recipient_email)
    domain = parsed_domain(normalized)
    scope = "internal" if domain == INTERNAL_DOMAIN else ("external" if domain else "unknown")

    def deny(code: str) -> PolicyDecision:
        return PolicyDecision(
            allowed=False,
            environment=env,
            policy=policy or "(unset)",
            normalized_recipient=normalized,
            recipient_scope=scope,
            rejection_code=code,
            user_message=_MESSAGES[code],
        )

    def allow() -> PolicyDecision:
        return PolicyDecision(
            allowed=True,
            environment=env,
            policy=policy,
            normalized_recipient=normalized,
            recipient_scope=scope,
        )

    if is_impersonating:
        return deny(CODE_IMPERSONATION)
    if not policy:
        return deny(CODE_NOT_CONFIGURED)
    if policy not in _VALID_POLICIES:
        return deny(CODE_INVALID)
    if not is_valid_email(normalized):
        return deny(CODE_ADDRESS_INVALID)
    if not invitation_is_eligible:
        return deny(CODE_NOT_ELIGIBLE)

    if policy == POLICY_PRODUCTION:
        return allow()

    # ---- internal_allowlist (Dev / UAT) --------------------------------------
    # Plus-addressing is an allowlist-bypass vector - never accepted here.
    if _has_plus_addressing(normalized):
        return deny(CODE_NOT_APPROVED)

    if corporate_domain_required(settings) and domain != INTERNAL_DOMAIN:
        return deny(CODE_EXTERNAL_BLOCKED)

    entry = db_allowlist_entry(db, normalized)
    on_env = _env_allowlisted(normalized, settings)
    if entry is None and not on_env:
        return deny(CODE_NOT_APPROVED)
    if entry is not None and not entry.enabled:
        return deny(CODE_DISABLED)
    return allow()
