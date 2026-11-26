"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef } from "react";
import { useMe } from "@/lib/MeContext";
import { useHelpDrawer } from "@/lib/help/HelpDrawerContext";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";
import { resolveEligibleDocSections } from "@/lib/docs/filter";
import { DocSectionCard } from "./DocSectionCard";

/**
 * A right-side slide-over showing one DocSection's content in place -
 * see lib/help/HelpDrawerContext.tsx for why this exists instead of a
 * new-tab link. Works identically on mobile as a full-width sheet
 * (max-w-full below the sm breakpoint).
 */
export function HelpDrawer() {
  const { openSectionId, openHelpDrawer, closeHelpDrawer } = useHelpDrawer();
  const { activeTour, skip: skipTour } = useTourRuntime();
  const { me } = useMe();
  const panelRef = useRef<HTMLDivElement>(null);
  const priorFocusRef = useRef<HTMLElement | null>(null);

  const eligible = useMemo(() => resolveEligibleDocSections(me, ALL_DOC_SECTIONS), [me]);
  const byId = useMemo(() => new Map(eligible.map((s) => [s.id, s])), [eligible]);
  const section = openSectionId ? byId.get(openSectionId) : undefined;

  useEffect(() => {
    if (!section) return;
    priorFocusRef.current = document.activeElement as HTMLElement | null;
    panelRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") closeHelpDrawer();
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      priorFocusRef.current?.focus();
    };
  }, [section, closeHelpDrawer]);

  if (!section) return null;

  // "Open full guide" must actually leave the active tour behind - not
  // just close this drawer. TourRuntimeContext's own navigate-wait-show
  // effect otherwise still thinks a tour step is driving the route, and
  // snaps the URL straight back to that step's route on the very next
  // render, silently cancelling this navigation (the exact reported bug:
  // the drawer/tour closes, but the user never actually lands on /help).
  // Ending the tour first (skip - replayable forever, never re-offered)
  // means activeTour is null before that effect can act, so the
  // navigation to /help?section=... actually sticks.
  function openFullGuide() {
    if (activeTour) skipTour();
    closeHelpDrawer();
  }

  return (
    <>
      <div
        aria-hidden="true"
        className="fixed inset-0 z-[var(--dt-z-help-drawer)]"
        style={{ background: "rgba(15, 23, 42, 0.4)" }}
        onClick={closeHelpDrawer}
      />
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="dt-help-drawer-heading"
        tabIndex={-1}
        className="fixed inset-y-0 right-0 z-[var(--dt-z-help-drawer)] flex w-full max-w-md flex-col bg-white shadow-2xl focus:outline-none sm:max-w-md"
      >
        <div className="flex items-center justify-between gap-3 border-b p-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <h2 id="dt-help-drawer-heading" className="text-sm font-bold" style={{ color: "var(--dt-text-primary)" }}>
            {section.title}
          </h2>
          <button
            type="button"
            onClick={closeHelpDrawer}
            aria-label="Close help"
            className="rounded-md px-2 py-1 text-sm font-semibold"
            style={{ color: "var(--dt-text-muted)" }}
          >
            ✕
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-4">
          <DocSectionCard section={section} byId={byId} compact onRelatedClick={openHelpDrawer} />
        </div>
        <div className="border-t p-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <Link
            href={`/help?section=${encodeURIComponent(section.id)}`}
            className="block rounded-md px-3 py-2 text-center text-sm font-semibold text-white shadow-sm"
            style={{ background: "linear-gradient(135deg, var(--dt-brand-orange), var(--dt-brand-orange-happy))" }}
            onClick={openFullGuide}
          >
            Open full guide
          </Link>
        </div>
      </div>
    </>
  );
}
