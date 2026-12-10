"""
Mail delivery test policy + rate limiting (2.3.1).

A Portal Administrator-only diagnostic, deliberately on its own policy path -
never the invitation eligibility pipeline (`app/services/invitation_policy.py`)
- so it can never become an alternative route to granting portal access, and
a change here can never widen who a genuine invitation may be sent to.

Two policies, selected by `Settings.mail_delivery_test_policy`:

* ``internal_allowlist`` - Dev / UAT: reuses the exact same effective
  allowlist (env `MAIL_ALLOWLIST` + `mail_recipient_allowlist`) as ordinary
  invitations, so the Dev/UAT protection stays one property, not two.
* ``admin_any_recipient`` - Prod: any syntactically valid recipient, internal
  or external. Still gated by the caller's permission, the Production
  confirmation dialog (frontend), and the rate limits below.

Fail closed: an empty or unrecognised policy blocks every request.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models.mail_delivery_test import MailDeliveryTest
from app.services import invitation_policy
from app.services.invitation_policy import (
    INTERNAL_DOMAIN,
    corporate_domain_required,
    db_allowlist_entry,
    is_valid_email,
    normalize_recipient,
    parsed_domain,
)

POLICY_INTERNAL_ALLOWLIST = "internal_allowlist"
POLICY_ADMIN_ANY_RECIPIENT = "admin_any_recipient"
_VALID_POLICIES = frozenset({POLICY_INTERNAL_ALLOWLIST, POLICY_ADMIN_ANY_RECIPIENT})

CODE_DISABLED_FEATURE = "DELIVERY_TEST_DISABLED"
CODE_NOT_CONFIGURED = "DELIVERY_TEST_POLICY_NOT_CONFIGURED"
CODE_INVALID = "DELIVERY_TEST_POLICY_INVALID"
CODE_ADDRESS_INVALID = "DELIVERY_TEST_ADDRESS_INVALID"
CODE_NOT_APPROVED = "DELIVERY_TEST_RECIPIENT_NOT_APPROVED"
CODE_COOLDOWN = "DELIVERY_TEST_COOLDOWN"
CODE_HOURLY_LIMIT = "DELIVERY_TEST_HOURLY_LIMIT"
CODE_DAILY_LIMIT = "DELIVERY_TEST_DAILY_LIMIT"

_MESSAGES = {
    CODE_DISABLED_FEATURE: "The email delivery test is not enabled in this environment.",
    CODE_NOT_CONFIGURED: (
        "The email delivery test is not configured for this environment. Contact an administrator."
    ),
    CODE_INVALID: (
        "The email delivery test is not configured correctly for this environment. "
        "Contact an administrator."
    ),
    CODE_ADDRESS_INVALID: "The recipient email address is not valid.",
    CODE_NOT_APPROVED: (
        "This environment can only send test email to an approved address. "
        "Add it to the Mail Allowlist and try again."
    ),
    CODE_COOLDOWN: "Please wait a short while before sending another delivery test.",
    CODE_HOURLY_LIMIT: "The hourly delivery-test limit has been reached. Try again later.",
    CODE_DAILY_LIMIT: "The daily delivery-test limit has been reached. Try again tomorrow.",
}


@dataclass(frozen=True)
class DeliveryTestDecision:
    allowed: bool
    environment: str
    policy: str
    normalized_recipient: str
    recipient_scope: str
    rejection_code: str | None = None
    user_message: str = ""


def _deny(env: str, policy: str, normalized: str, scope: str, code: str) -> DeliveryTestDecision:
    return DeliveryTestDecision(
        allowed=False,
        environment=env,
        policy=policy or "(unset)",
        normalized_recipient=normalized,
        recipient_scope=scope,
        rejection_code=code,
        user_message=_MESSAGES[code],
    )


def evaluate_delivery_test_recipient(
    db: Session, *, recipient_email: str, settings: Settings
) -> DeliveryTestDecision:
    env = settings.environment
    policy = (settings.mail_delivery_test_policy or "").strip().lower()
    normalized = normalize_recipient(recipient_email)
    domain = parsed_domain(normalized)
    scope = "internal" if domain == INTERNAL_DOMAIN else ("external" if domain else "unknown")

    if not settings.mail_delivery_test_enabled:
        return _deny(env, policy, normalized, scope, CODE_DISABLED_FEATURE)
    if not policy:
        return _deny(env, policy, normalized, scope, CODE_NOT_CONFIGURED)
    if policy not in _VALID_POLICIES:
        return _deny(env, policy, normalized, scope, CODE_INVALID)
    if not is_valid_email(normalized):
        return _deny(env, policy, normalized, scope, CODE_ADDRESS_INVALID)

    if policy == POLICY_ADMIN_ANY_RECIPIENT:
        return DeliveryTestDecision(
            allowed=True, environment=env, policy=policy, normalized_recipient=normalized, recipient_scope=scope
        )

    # ---- internal_allowlist (Dev / UAT) - identical gate to invitations ---
    if corporate_domain_required(settings) and domain != INTERNAL_DOMAIN:
        return _deny(env, policy, normalized, scope, CODE_NOT_APPROVED)
    entry = db_allowlist_entry(db, normalized)
    on_env = invitation_policy._env_allowlisted(normalized, settings)
    if (entry is None or not entry.enabled) and not on_env:
        return _deny(env, policy, normalized, scope, CODE_NOT_APPROVED)
    return DeliveryTestDecision(
        allowed=True, environment=env, policy=policy, normalized_recipient=normalized, recipient_scope=scope
    )


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    rejection_code: str | None = None
    user_message: str = ""


def check_rate_limits(db: Session, *, actor_user_id: uuid.UUID, settings: Settings) -> RateLimitDecision:
    """Per-administrator cooldown plus rolling hourly/daily caps, evaluated
    against this actor's own MailDeliveryTest rows only (never a global
    cross-admin limit)."""
    now = datetime.now(UTC)

    if settings.mail_delivery_test_cooldown_seconds > 0:
        last = db.execute(
            select(func.max(MailDeliveryTest.created_at)).where(
                MailDeliveryTest.requested_by_user_id == actor_user_id
            )
        ).scalar()
        if last is not None:
            last = last if last.tzinfo else last.replace(tzinfo=UTC)
            if (now - last) < timedelta(seconds=settings.mail_delivery_test_cooldown_seconds):
                return RateLimitDecision(False, CODE_COOLDOWN, _MESSAGES[CODE_COOLDOWN])

    if settings.mail_delivery_test_hourly_limit > 0:
        hourly = db.execute(
            select(func.count()).select_from(MailDeliveryTest).where(
                MailDeliveryTest.requested_by_user_id == actor_user_id,
                MailDeliveryTest.created_at >= now - timedelta(hours=1),
            )
        ).scalar_one()
        if hourly >= settings.mail_delivery_test_hourly_limit:
            return RateLimitDecision(False, CODE_HOURLY_LIMIT, _MESSAGES[CODE_HOURLY_LIMIT])

    if settings.mail_delivery_test_daily_limit > 0:
        daily = db.execute(
            select(func.count()).select_from(MailDeliveryTest).where(
                MailDeliveryTest.requested_by_user_id == actor_user_id,
                MailDeliveryTest.created_at >= now - timedelta(hours=24),
            )
        ).scalar_one()
        if daily >= settings.mail_delivery_test_daily_limit:
            return RateLimitDecision(False, CODE_DAILY_LIMIT, _MESSAGES[CODE_DAILY_LIMIT])

    return RateLimitDecision(True)
