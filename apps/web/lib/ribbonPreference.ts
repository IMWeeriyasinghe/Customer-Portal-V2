const KEY = "dt-admin-ribbon-expanded";

/**
 * The Management ribbon's collapsed/expanded preference (mgmt-ux-viewas
 * item 3 - the Office-style "Pin expanded" / "Unpin/collapse" control on
 * the Management tab ribbon). Mirrors lib/sidebarPreference.ts exactly:
 * null = no stored preference yet (first visit) - caller falls back to a
 * responsive default (expanded on larger screens, collapsed on a normal/
 * smaller laptop width) rather than assuming either state.
 */
export function getStoredRibbonExpanded(): boolean | null {
  if (typeof window === "undefined") return null;
  const v = window.localStorage.getItem(KEY);
  if (v === "true") return true;
  if (v === "false") return false;
  return null;
}

export function setStoredRibbonExpanded(expanded: boolean): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(KEY, String(expanded));
}
