"use client";

import dynamic from "next/dynamic";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { useHelpDrawer } from "@/lib/help/HelpDrawerContext";
import { useMe } from "@/lib/MeContext";
import type { Me } from "@/lib/api";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";

// The panel's code and every help request wait until the first open.
const AssistantPanel = dynamic(() => import("./AssistantPanel").then((m) => m.AssistantPanel), { ssr: false });

/**
 * Remounts the panel (dropping the conversation and cancelling requests)
 * whenever the effective identity or its access changes.
 */
export function accessIdentity(me: Me, viewAsKey: string | null): string {
  return JSON.stringify([
    me.user_id,
    me.email,
    me.viewing_as?.session_id ?? null,
    viewAsKey,
    [...(me.roles ?? [])].sort(),
    [...(me.permissions ?? [])].sort(),
    me.client_relationships.map((r) => `${r.client_id}:${r.assignment_type}:${r.manager_scope}`).sort(),
    me.client_services ?? null,
  ]);
}

/** True while another modal surface is open, so the launcher never covers it. */
function useModalOpen(): boolean {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const check = () => setOpen(document.querySelector('[aria-modal="true"]:not([data-assistant])') !== null);
    check();
    const observer = new MutationObserver(check);
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["aria-modal"],
    });
    return () => observer.disconnect();
  }, []);
  return open;
}

export function AssistantLauncher() {
  const { me } = useMe();
  const { viewAsKey } = useAuthContext();
  const { activeTour } = useTourRuntime();
  const { openSectionId } = useHelpDrawer();
  const modalOpen = useModalOpen();
  // "closed" unmounts the panel (conversation erased); "minimised" keeps it.
  const [state, setState] = useState<"closed" | "minimised" | "open">("closed");
  const buttonRef = useRef<HTMLButtonElement>(null);
  const returnFocus = useRef(false);

  const leave = useCallback((next: "closed" | "minimised") => {
    returnFocus.current = true;
    setState(next);
  }, []);
  const minimise = useCallback(() => leave("minimised"), [leave]);
  const close = useCallback(() => leave("closed"), [leave]);

  useEffect(() => {
    if (state !== "open" && returnFocus.current) {
      returnFocus.current = false;
      buttonRef.current?.focus();
    }
  }, [state]);

  if (!me) return null;
  const covered = Boolean(activeTour) || Boolean(openSectionId) || modalOpen;
  const visible = state === "open" && !covered;

  return (
    <>
      {state !== "closed" && (
        <AssistantPanel
          key={accessIdentity(me, viewAsKey)}
          visible={visible}
          onMinimise={minimise}
          onClose={close}
        />
      )}
      {!visible && !covered && (
        <button
          ref={buttonRef}
          type="button"
          onClick={() => setState("open")}
          aria-label="Open Portal Assistant"
          aria-haspopup="dialog"
          title="Portal Assistant"
          className="fixed right-4 bottom-4 flex h-14 w-14 items-center justify-center rounded-full text-white shadow-lg transition-transform hover:scale-105 focus-visible:outline-2 focus-visible:outline-offset-2 motion-reduce:transition-none sm:right-6 sm:bottom-6 print:hidden"
          style={{
            zIndex: "var(--dt-z-assistant)",
            background: "linear-gradient(135deg, var(--dt-brand-red, #bf1e2e), var(--dt-brand-orange, #f1592a))",
          }}
        >
          <svg aria-hidden="true" viewBox="0 0 24 24" className="h-7 w-7" fill="none" stroke="currentColor" strokeWidth="1.8">
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              d="M21 11.5a8.4 8.4 0 0 1-8.5 8.3 8.8 8.8 0 0 1-3.8-.9L3 20.5l1.7-4.8a8 8 0 0 1-1.2-4.2 8.4 8.4 0 0 1 8.5-8.3 8.4 8.4 0 0 1 9 8.3Z"
            />
            <path strokeLinecap="round" d="M8.5 11.5h.01M12.2 11.5h.01M16 11.5h.01" strokeWidth="2.6" />
          </svg>
        </button>
      )}
    </>
  );
}
