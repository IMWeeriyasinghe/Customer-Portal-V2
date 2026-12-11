"""The one shared salutation resolver for invitation emails (CP-04, v2.30.0).

Every invitation path - initial send, resend, bulk send, the reopen
auto-resend and the admin preview - renders its greeting through
``resolve_invitation_greeting`` so the HTML and plain-text bodies always
agree. Purely local: no Graph / Entra / BambooHR lookups happen here.

Priority:
1. A reliable first-name value the caller already holds locally (e.g. a
   synced employee's single-part preferred name or legal first name).
2. Otherwise a first name derived from the email local part:
   trim -> local part -> drop ``+suffix`` -> text before the first dot ->
   proper capitalisation (hyphens, apostrophes and Unicode preserved).
3. Generic / shared mailboxes, malformed or missing input -> ``"Hello,"``.

The returned greeting is plain text; the HTML template escapes it.
"""

from __future__ import annotations

import re

FALLBACK_GREETING = "Hello,"

# Shared / role mailboxes that must never be addressed as a person.
GENERIC_MAILBOXES: frozenset[str] = frozenset(
    {
        "accounts",
        "account",
        "accounting",
        "admin",
        "administrator",
        "billing",
        "bookings",
        "careers",
        "contact",
        "contactus",
        "customerservice",
        "customerservices",
        "enquiries",
        "enquiry",
        "finance",
        "hello",
        "help",
        "helpdesk",
        "hr",
        "info",
        "information",
        "it",
        "jobs",
        "mail",
        "marketing",
        "media",
        "no-reply",
        "noreply",
        "do-not-reply",
        "donotreply",
        "office",
        "operations",
        "ops",
        "orders",
        "payroll",
        "postmaster",
        "reception",
        "recruitment",
        "sales",
        "service",
        "services",
        "support",
        "team",
        "test",
        "webmaster",
        "general",
        "events",
        "feedback",
        "privacy",
        "security",
        "legal",
        "purchasing",
        "procurement",
        "invoices",
        "ap",
        "ar",
        "it-support",
        "itsupport",
        "frontdesk",
        "studio",
        "hq",
        "staff",
        "all",
        "everyone",
        "noc",
    }
)

# Letters (any script) optionally joined by single hyphens / apostrophes.
_NAME_RE = re.compile(r"^[^\W\d_]+(?:['\u2019-][^\W\d_]+)*$")


def _capitalise(name: str) -> str:
    """'julie-anne' -> 'Julie-Anne', "o'brien" -> "O'Brien", 'ÉMILIE' -> 'Émilie'."""
    out: list[str] = []
    upper_next = True
    for ch in name:
        out.append(ch.upper() if upper_next else ch.lower())
        upper_next = ch in "-'\u2019"
    return "".join(out)


def _clean_first_name(raw: str | None) -> str | None:
    if not raw or not isinstance(raw, str):
        return None
    candidate = " ".join(raw.split())
    if not candidate or " " in candidate or not _NAME_RE.match(candidate):
        return None
    return candidate


def first_name_from_email(email: str | None) -> str | None:
    """Derives a first name from an email local part, or None when the
    address is missing, malformed, or a generic/shared mailbox."""
    if not email or not isinstance(email, str):
        return None
    value = email.strip()
    if value.count("@") != 1:
        return None
    local, domain = value.split("@")
    if not local or not domain:
        return None
    local = local.split("+", 1)[0]
    if local.lower() in GENERIC_MAILBOXES:
        return None
    first = local.split(".", 1)[0]
    if not first or first.lower() in GENERIC_MAILBOXES or len(first) < 2:
        return None
    if not _NAME_RE.match(first):
        return None
    return _capitalise(first)


def resolve_first_name(*, email: str | None, first_name: str | None = None) -> str | None:
    known = _clean_first_name(first_name)
    if known:
        # A stored value is used as recorded, except all-lower/all-upper
        # values are normalised to proper case.
        return _capitalise(known) if known in (known.lower(), known.upper()) else known
    return first_name_from_email(email)


def resolve_invitation_greeting(*, email: str | None, first_name: str | None = None) -> str:
    """``"Dear <First>,"`` or ``"Hello,"`` - plain text, not HTML-escaped."""
    name = resolve_first_name(email=email, first_name=first_name)
    return f"Dear {name}," if name else FALLBACK_GREETING
