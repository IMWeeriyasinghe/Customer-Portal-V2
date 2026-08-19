"use client";

/**
 * Tab-scoped storage for the active View-As session's raw key (UAT
 * Round 3 §6). sessionStorage is inherently per-tab - a new tab/window
 * never inherits it (View-As never silently affects unrelated tabs or
 * devices) and it survives a hard refresh in the SAME tab (View-As is
 * recoverable after refresh, not lost). The raw key is never persisted
 * to localStorage, a cookie, or the server (only its hash is stored
 * server-side) - clearing it here is the only way to "forget" it
 * client-side, and the server independently expires/invalidates it too.
 */
const STORAGE_KEY = "dt-view-as-session-key";

export function getStoredViewAsKey(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(STORAGE_KEY);
}

export function setStoredViewAsKey(key: string | null): void {
  if (typeof window === "undefined") return;
  if (key) {
    window.sessionStorage.setItem(STORAGE_KEY, key);
  } else {
    window.sessionStorage.removeItem(STORAGE_KEY);
  }
}
