"""
Single shared employee display-name resolver, used everywhere a row-level
"Team Member" name is rendered (Assigned Team, Leave, Admin pickers, audit
target labels, derived-access grant labels) so none of them can ever drift
apart or produce "None None"/"null null"/a bare stray space. Real BambooHR
data is not guaranteed to carry a populated preferredName or displayName,
and not every employee resolves to a real M365 account, so this never
assumes any of them is present.

Precedence (BambooHR Preferred Name first - docs/integrations/bamboohr/BAMBOO_MAPPING.md):
  0a. A Preferred Name with TWO OR MORE parts (after trimming + collapsing
      repeated internal whitespace) - used VERBATIM, exactly as HR supplied
      it. The legal last name is NOT appended (a two-part preferred name is
      already a complete display name; appending would duplicate the
      surname, e.g. "Maddie Weeriyasinghe" -> "Maddie Weeriyasinghe
      Weeriyasinghe").
  0b. A single-part Preferred Name that, compared case-insensitively on the
      normalized values, EQUALS the legal last name (e.g. first "Mohamed",
      last "Afra", preferred "Afra") is NOT a nickname - it is just the
      surname. Pairing it with the last name would render "Afra Afra", and
      reversing it to "Afra Mohamed" would change the name order, so this
      case uses the normal legal order: legal first + legal last
      ("Mohamed Afra"). Exact normalized equality only - no fuzzy matching.
  0c. A single-part Preferred Name that DIFFERS from the legal last name,
      PLUS a legal last name -> "Preferred Last" (BambooHR's preferredName
      is a first-name substitute / nickname, so pairing it with the legal
      surname keeps table rows scannable and sortable).
      A single-part Preferred Name with NO legal last name falls through -
      a bare single token is not trusted as a complete display name.
  1. Trimmed "first_name last_name" (only when that trim is itself
     non-blank - two blank names must not collapse to a single space).
  2. A valid (non-blank, after normalizing) existing displayName - the
     value previously stored/synced.
  3. (Not implemented here - see note below) a Microsoft 365/Entra display
     name, only via an already-authorized Graph integration matching a
     confirmed work email.
  4. The work email, if present (a safe, always-unique fallback).
  5. "Unnamed employee" - a FINAL DEFENSIVE UI FALLBACK ONLY (see
     allow_unnamed_fallback below) - never persisted to the database.

Tier 3 (Microsoft 365 enrichment) is deliberately not implemented: no
authorized app-only Microsoft Graph integration exists anywhere in this
backend (confirmed by inspection - the only existing Graph usage is the
frontend's own delegated, sign-in-scoped User.Read call for a user's own
photo, apps/web/lib/useMsalProfilePhoto.ts, which cannot look up an
arbitrary OTHER employee's profile). Building one would require requesting
a materially broader Graph permission (application-level User.Read.All or
equivalent) than this feature alone justifies. If a genuinely authorized
Graph integration is added for another reason in the future, this is the
one place a tier-3 lookup should be wired in, ahead of tier 4.
"""


def _norm_ws(value: str | None) -> str:
    """Trim, and collapse every run of internal whitespace to a single
    space, so "  Maddie   Weeriyasinghe " -> "Maddie Weeriyasinghe" and a
    whitespace-only value -> "". Used on every name input before it is
    considered, so accidental double spaces / tabs from HR data never reach
    a rendered name."""
    return " ".join((value or "").split())


def resolve_display_name(
    preferred_name: str | None,
    display_name: str | None,
    first_name: str | None,
    last_name: str | None,
    email: str | None = None,
    *,
    allow_unnamed_fallback: bool = True,
) -> str:
    """
    allow_unnamed_fallback controls only the final tier: UI/API call sites
    (Assigned Team, Leave, Admin pickers) want it True - a row must always
    render something. The sync/persistence layer
    (app/integrations/bamboo/source.py) calls this with False, so a
    genuinely unresolved employee is stored with an EMPTY display_name
    rather than the literal string "Unnamed employee" - keeping "resolved
    from real data" and "nothing to resolve yet" distinguishable in the
    database itself, so a future backfill/enrichment pass can still find
    and fix these rows by checking for blank, not by string-matching a
    placeholder.

    preferred_name is BambooHR's "Preferred Name" (GET /employees/directory
    -> preferredName); it is a first-name substitute, not a full name. See
    the module docstring for the full precedence.
    """
    preferred = _norm_ws(preferred_name)
    first = _norm_ws(first_name)
    last = _norm_ws(last_name)

    if preferred:
        if len(preferred.split()) >= 2:
            # Already a complete name - use exactly as supplied (normalized).
            return preferred
        if last and preferred.casefold() == last.casefold():
            # Single-part preferred name that is just the legal surname
            # ("Afra"/"Afra"): "Afra Afra" would be wrong and reversing to
            # "Afra Mohamed" changes the name order - use the normal legal
            # order instead. Exact normalized (case-insensitive) equality.
            legal = f"{first} {last}".strip()
            if legal:
                return legal
        if last:
            return f"{preferred} {last}"
        # single-part preferred with no last name -> fall through to legal names

    if first or last:
        return f"{first} {last}".strip()

    if display_name and display_name.strip():
        return _norm_ws(display_name)

    if email and email.strip():
        return email.strip()

    return "Unnamed employee" if allow_unnamed_fallback else ""
