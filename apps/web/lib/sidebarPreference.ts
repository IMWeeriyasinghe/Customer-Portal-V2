const KEY = "dt-sidebar-collapsed";

/** null = no stored preference yet (first visit) - caller falls back to a responsive default. */
export function getStoredSidebarCollapsed(): boolean | null {
  if (typeof window === "undefined") return null;
  const v = window.localStorage.getItem(KEY);
  if (v === "true") return true;
  if (v === "false") return false;
  return null;
}

export function setStoredSidebarCollapsed(collapsed: boolean): void {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(KEY, String(collapsed));
}
