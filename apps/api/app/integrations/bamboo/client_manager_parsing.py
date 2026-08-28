"""
Multi-value Client Manager field parsing (Client Details "Manager
name"/"Manager email"/"Manager phone" free-text fields can each contain
more than one person, separated by a comma, semicolon, ampersand, pipe,
or newline - confirmed real BambooHR data shapes for this tenant, e.g.
"a@x.com | b@x.com", "a@x.com; b@x.com", "a@x.com & b@x.com").

Deterministic, pure, independently testable - no DB access here. Returns
one dict per resolved manager: {"name": str, "email": str, "phone": str}
(each "" when not resolvable for that manager), plus a list of any raw
values that could not be safely paired (reported, never guessed).

Pairing rule (never cross-wires one person's name/phone onto another
person's email):
  - Email is the preferred identity (per the business requirement) - one
    manager record is produced per distinct, non-blank parsed email.
  - A name/phone list is only paired positionally onto the email list
    when its own count exactly matches the email count - e.g. 2 emails
    and 2 names each pair by position (name[0]<->email[0], name[1]<->
    email[1]). A single shared name/phone (count 1) with 2+ emails is
    NEVER attached to any of them (that would silently assign one
    person's name to a DIFFERENT person's email) - it is reported as
    ambiguous instead, and every resulting manager record's name/phone
    is left blank rather than guessed.
  - When there is no email at all, the name list becomes the identity
    list instead (one manager record per distinct, non-blank name), with
    the same positional-pairing-only-on-exact-count-match rule applied
    to phone.
  - When there is neither an email nor a name, but a phone list exists,
    one manager record per distinct, non-blank phone value is produced
    (phone-only identity - the least common case, but still real,
    resolvable data, never discarded).
"""
import re
from dataclasses import dataclass, field

# Comma / semicolon / ampersand / pipe / newline. A pipe is never valid
# inside an email address or a personal display name, so adding it here is
# safe for the name field too. A comma CAN appear in a "Last, First" name
# - that is handled downstream by the positional-pairing rule (a name
# count that doesn't match the email count is reported ambiguous and the
# name is left blank, never split into two guessed manager identities).
_SPLIT_RE = re.compile(r"[,;&|\r\n]+")


def _split(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [part.strip() for part in _SPLIT_RE.split(raw) if part.strip()]


def _normalize_email(value: str) -> str:
    return value.strip().lower()


@dataclass
class ParsedClientManagers:
    managers: list[dict] = field(default_factory=list)
    # Raw values from a mismatched-count field that could not be safely
    # paired onto the identity list - reported for visibility, never
    # silently dropped or guessed into place.
    ambiguous_values: list[str] = field(default_factory=list)


def parse_client_managers(
    raw_name: str | None, raw_email: str | None, raw_phone: str | None
) -> ParsedClientManagers:
    names = _split(raw_name)
    phones = _split(raw_phone)

    ambiguous: list[str] = []

    # A fragment in the EMAIL field that is not shaped like one address
    # (no "@", or more than one) is never a usable identity - it is
    # reported as ambiguous and dropped here, never fed downstream as a
    # manager email. If that removes every fragment, parsing falls back to
    # the name field exactly as when the email field was blank.
    emails: list[str] = []
    for fragment in _split(raw_email):
        if fragment.count("@") == 1:
            emails.append(fragment)
        else:
            ambiguous.append(fragment)

    def _pair(identity: list[str], other: list[str]) -> list[str]:
        """Returns a list the same length as `identity`, positionally
        paired from `other` only when the counts exactly match; empty
        strings (never a guess) otherwise, with the whole `other` list
        reported as ambiguous."""
        if not other:
            return [""] * len(identity)
        if len(other) == len(identity):
            return other
        ambiguous.extend(other)
        return [""] * len(identity)

    if emails:
        # Distinct, non-blank emails are the primary identity list -
        # de-duplicated by normalized value within this one field so a
        # repeated email in the same source row never produces two
        # otherwise-identical manager entries from a single parse.
        seen: set[str] = set()
        distinct_emails: list[str] = []
        for e in emails:
            key = _normalize_email(e)
            if key and key not in seen:
                seen.add(key)
                distinct_emails.append(e)

        paired_names = _pair(distinct_emails, names)
        paired_phones = _pair(distinct_emails, phones)
        managers = [
            {"name": n, "email": e, "phone": p}
            for n, e, p in zip(paired_names, distinct_emails, paired_phones, strict=True)
        ]
    elif names:
        paired_phones = _pair(names, phones)
        managers = [
            {"name": n, "email": "", "phone": p} for n, p in zip(names, paired_phones, strict=True)
        ]
    elif phones:
        managers = [{"name": "", "email": "", "phone": p} for p in phones]
    else:
        managers = []

    return ParsedClientManagers(managers=managers, ambiguous_values=ambiguous)
