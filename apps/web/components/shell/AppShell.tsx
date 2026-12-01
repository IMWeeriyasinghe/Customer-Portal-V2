"use client";

import { useEffect, useRef, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { useIsMobile } from "@/lib/useIsMobile";
import { getStoredSidebarCollapsed, setStoredSidebarCollapsed } from "@/lib/sidebarPreference";
import { TourRuntimeProvider } from "@/lib/tours/TourRuntimeContext";
import { HelpDrawerProvider } from "@/lib/help/HelpDrawerContext";
import { AssistantLauncher } from "../assistant/AssistantLauncher";
import { HelpDrawer } from "../help/HelpDrawer";
import { TourOverlay } from "../tours/TourOverlay";
import { MobileDrawer } from "./MobileDrawer";
import { Sidebar } from "./Sidebar";
import { TopHeader } from "./TopHeader";
import { ViewAsBanner } from "./ViewAsBanner";

/**
 * Top header + left sidebar (desktop) / overlay drawer (< 1024px) shell
 * around every page. Sidebar/drawer only render once actually
 * authenticated (each page's own AuthGate still controls its content) -
 * an unauthenticated visitor sees a bare header with no nav, matching the
 * legacy sign-in screen having no functional sidebar either.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { mode } = useAuthContext();
  const authenticated = mode === "msal" || mode === "dev";

  const isBelowDesktop = useIsMobile(1024); // < 1024px: sidebar hidden, drawer only

  const [collapsed, setCollapsed] = useState(false);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);

  // Resolve the effective collapsed state once, client-side only, so the
  // server-rendered markup (always "expanded") never mismatches on
  // hydration - a stored preference wins; otherwise fall back to the
  // 1024-1279px "collapsed by default" responsive rule. Reads matchMedia
  // directly (not via useIsMobile's own state) because this must run
  // exactly once on mount, before that hook's own effect has necessarily
  // resolved in the same initial effect flush.
  useEffect(() => {
    const stored = getStoredSidebarCollapsed();
    setCollapsed(stored ?? window.matchMedia("(max-width: 1279px)").matches);
  }, []);

  // If the drawer is left open and the viewport grows into desktop width
  // (sidebar takes over), close it - otherwise both the sidebar nav and
  // the drawer nav would be mounted at once (duplicate landmarks in the
  // accessibility tree). Matches legacy's own resize-crossing behavior.
  useEffect(() => {
    if (!isBelowDesktop) setDrawerOpen(false);
  }, [isBelowDesktop]);

  function toggleCollapsed() {
    setCollapsed((prev) => {
      const next = !prev;
      setStoredSidebarCollapsed(next);
      return next;
    });
  }

  const shell = (
    <div className="flex flex-1 flex-col">
      <TopHeader onOpenDrawer={() => setDrawerOpen(true)} menuButtonRef={menuButtonRef} />
      {authenticated && <ViewAsBanner />}
      <div className="flex flex-1 items-start">
        {authenticated && !isBelowDesktop && <Sidebar collapsed={collapsed} onToggleCollapse={toggleCollapsed} />}
        <main id="main-content" className={`min-w-0 flex-1 ${authenticated ? "pb-20" : ""}`}>
          {children}
        </main>
      </div>
      {authenticated && (
        <MobileDrawer open={drawerOpen} onClose={() => setDrawerOpen(false)} returnFocusRef={menuButtonRef} />
      )}
      {authenticated && <TourOverlay />}
      {authenticated && <HelpDrawer />}
      {authenticated && <AssistantLauncher />}
    </div>
  );

  return authenticated ? (
    <TourRuntimeProvider>
      <HelpDrawerProvider>{shell}</HelpDrawerProvider>
    </TourRuntimeProvider>
  ) : (
    shell
  );
}
