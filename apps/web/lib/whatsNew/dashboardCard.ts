/**
 * Dismissal state for the Dashboard "Discover What's New" card (2.23.0).
 *
 * Dismissing the card only hides the card - it never acknowledges an
 * announcement (read state stays with POST /me/whats-new/ack). What is
 * stored is the set of unread announcement ids the user dismissed, per
 * user, in this browser. The card stays hidden while every currently
 * unread id was already in that set, and comes back as soon as a
 * genuinely new applicable announcement is unread. Per-browser by design:
 * a dismissed nudge reappearing on another device is harmless, and it
 * avoids a schema change for presentation-only state.
 */
const KEY_PREFIX = "dt-whats-new-card-dismissed:";

export function dismissalKey(userKey: string): string {
  return `${KEY_PREFIX}${userKey}`;
}

export function readDismissed(userKey: string): ReadonlySet<string> {
  if (typeof window === "undefined") return new Set();
  try {
    const raw = window.localStorage.getItem(dismissalKey(userKey));
    const parsed: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(parsed) ? parsed.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

export function writeDismissed(userKey: string, ids: Iterable<string>): void {
  if (typeof window === "undefined") return;
  try {
    // Cap the stored list; ids are short and only recent ones can be unread.
    window.localStorage.setItem(dismissalKey(userKey), JSON.stringify([...new Set(ids)].slice(-200)));
  } catch {
    // Storage unavailable (private mode, quota): the card simply shows again next time.
  }
}

/** Show the card only if at least one unread id has not already been dismissed. */
export function shouldShowDiscoveryCard(unreadIds: readonly string[], dismissed: ReadonlySet<string>): boolean {
  return unreadIds.some((id) => !dismissed.has(id));
}
