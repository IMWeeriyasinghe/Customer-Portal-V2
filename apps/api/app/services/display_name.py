"""
Single shared employee display-name fallback, used everywhere a row-level
"Team Member" name is rendered (Assigned Team, Leave, Admin pickers) so
none of them can ever drift apart or produce "None None"/"null null"/a
bare stray space. Real BambooHR data is not guaranteed to carry a
populated displayName, and not every employee resolves to a real M365
account, so this never assumes either is present.

Precedence:
  1. A valid (non-blank, after stripping) BambooHR displayName.
  2. Trimmed "first_name last_name" (only when that trim is itself
     non-blank - two blank names must not collapse to a single space).
  3. (Not implemented here - see note below) a Microsoft 365/Entra
     display name, only via an already-authorized Graph integration
     matching a confirmed work email.
  4. The work email, if present (a safe, always-unique fallback).
  5. "Unnamed employee" - a FINAL DEFENSIVE UI FALLBACK ONLY (see
     allow_unnamed_fallback below) - never persisted to the database.

Tier 3 (Microsoft 365 enrichment) is deliberately not implemented: no
authorized app-only Microsoft Graph integration exists anywhere in this
backend (confirmed by inspection - the only existing Graph usage is the
frontend's own delegated, sign-in-scoped User.Read call for a user's own
photo, apps/web/lib/useMsalProfilePhoto.ts, which cannot look up an
arbitrary OTHER employee's profile). Building one would require
requesting a materially broader Graph permission (application-level
User.Read.All or equivalent) than this feature alone justifies - exactly
what this requirement explicitly says not to do "merely to populate this
field". If a genuinely authorized Graph integration is added for another
reason in the future, this is the one place a tier-3 lookup should be
wired in, ahead of tier 4.
"""


def resolve_display_name(
    display_name: str | None,
    first_name: str | None,
    last_name: str | None,
    email: str | None = None,
    *,
    allow_unnamed_fallback: bool = True,
) -> str:
    """
    allow_unnamed_fallback controls only the final tier: UI/API call
    sites (Assigned Team, Leave, Admin pickers) want it True - a row must
    always render something. The sync/persistence layer
    (app/integrations/bamboo/source.py) calls this with False, so a
    genuinely unresolved employee is stored with an EMPTY display_name
    rather than the literal string "Unnamed employee" - keeping "resolved
    from real data" and "nothing to resolve yet" distinguishable in the
    database itself, so a future backfill/enrichment pass (or this same
    function gaining a real tier 3) can still find and fix these rows by
    checking for blank, not by string-matching a placeholder.
    """
    if display_name and display_name.strip():
        return display_name.strip()

    combined = f"{(first_name or '').strip()} {(last_name or '').strip()}".strip()
    if combined:
        return combined

    if email and email.strip():
        return email.strip()

    return "Unnamed employee" if allow_unnamed_fallback else ""
