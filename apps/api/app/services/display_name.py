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
  3. The work email, if present (a safe, always-unique fallback).
  4. "Unnamed employee" - the final defensive fallback, never blank.
"""


def resolve_display_name(
    display_name: str | None,
    first_name: str | None,
    last_name: str | None,
    email: str | None = None,
) -> str:
    if display_name and display_name.strip():
        return display_name.strip()

    combined = f"{(first_name or '').strip()} {(last_name or '').strip()}".strip()
    if combined:
        return combined

    if email and email.strip():
        return email.strip()

    return "Unnamed employee"
