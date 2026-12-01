"use client";

import { createContext, useCallback, useContext, useMemo, useState } from "react";

interface HelpDrawerValue {
  openSectionId: string | null;
  openHelpDrawer: (sectionId: string) => void;
  closeHelpDrawer: () => void;
  /** Increases each time something asks for the assistant to be opened. */
  assistantRequests: number;
  openAssistant: () => void;
}

const HelpDrawerContext = createContext<HelpDrawerValue | null>(null);

/**
 * "Learn more" opens this in-app drawer instead of a new browser tab.
 * Round 6 fix: MSAL's cacheLocation is "sessionStorage" (confirmed in
 * lib/msal.ts), which is scoped per-tab - a new tab has no account
 * state and forces a second sign-in. Rather than widen the auth cache
 * to localStorage (a real session-persistence/security posture change
 * the user explicitly said not to make "purely for this UX"), the
 * drawer renders the same DocSection content in-place: no navigation,
 * no new tab, nothing to re-authenticate. It also means an active
 * tour's state is trivially preserved (nothing unmounts) while the
 * drawer is open - satisfying the "don't mark the tour completed /
 * preserve step / clean return" requirement without any special-case
 * logic in the tour runtime itself.
 */
export function HelpDrawerProvider({ children }: { children: React.ReactNode }) {
  const [openSectionId, setOpenSectionId] = useState<string | null>(null);

  const [assistantRequests, setAssistantRequests] = useState(0);

  const openAssistant = useCallback(() => setAssistantRequests((n) => n + 1), []);
  const openHelpDrawer = useCallback((sectionId: string) => setOpenSectionId(sectionId), []);
  const closeHelpDrawer = useCallback(() => setOpenSectionId(null), []);

  const value = useMemo(
    () => ({ openSectionId, openHelpDrawer, closeHelpDrawer, assistantRequests, openAssistant }),
    [openSectionId, openHelpDrawer, closeHelpDrawer, assistantRequests, openAssistant],
  );

  return <HelpDrawerContext.Provider value={value}>{children}</HelpDrawerContext.Provider>;
}

export function useHelpDrawer(): HelpDrawerValue {
  const ctx = useContext(HelpDrawerContext);
  if (!ctx) throw new Error("useHelpDrawer must be used within HelpDrawerProvider");
  return ctx;
}

/** For shared components that may also be shown outside the portal shell. */
export function useOptionalHelpDrawer(): HelpDrawerValue | null {
  return useContext(HelpDrawerContext);
}
