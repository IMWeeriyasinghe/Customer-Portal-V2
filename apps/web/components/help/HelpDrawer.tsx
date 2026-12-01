"use client";

import Link from "next/link";
import { useEffect, useRef } from "react";
import { ApiError } from "@/lib/api";
import { useHelpDrawer } from "@/lib/help/HelpDrawerContext";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import { articleHref, useHelpArticle } from "@/lib/help/useHelp";
import { HelpArticleBody } from "./HelpArticleBody";

/**
 * A right-side slide-over showing one help article in place -
 * see lib/help/HelpDrawerContext.tsx for why this exists instead of a
 * new-tab link. Works identically on mobile as a full-width sheet
 * (max-w-full below the sm breakpoint).
 */
export function HelpDrawer() {
  const { openSectionId, openHelpDrawer, closeHelpDrawer } = useHelpDrawer();
  const { activeTour, skip: skipTour } = useTourRuntime();
  const panelRef = useRef<HTMLDivElement>(null);
  const priorFocusRef = useRef<HTMLElement | null>(null);

  const { data: article, error, retry } = useHelpArticle(openSectionId);
  const isOpen = openSectionId !== null;
  const unavailable = error instanceof ApiError && error.status === 404;

  useEffect(() => {
    if (!isOpen) return;
    priorFocusRef.current = document.activeElement as HTMLElement | null;
    panelRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") closeHelpDrawer();
      // It is a modal dialog, so Tab must stay inside it. An enlarged
      // screenshot is its own dialog, and handles its own keys.
      const panel = panelRef.current;
      if (e.key !== "Tab" || !panel) return;
      const active = document.activeElement;
      const otherDialog = active?.closest('[aria-modal="true"]');
      if (otherDialog && otherDialog !== panel && !otherDialog.contains(panel)) return;
      const items = Array.from(
        panel.querySelectorAll<HTMLElement>('a[href], button:not([disabled]), input:not([disabled]), summary'),
      );
      const first = items[0];
      const last = items[items.length - 1];
      if (!first) {
        e.preventDefault();
        panel.focus();
      } else if (e.shiftKey && (active === first || active === panel || !panel.contains(active))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (active === last || !panel.contains(active))) {
        e.preventDefault();
        first.focus();
      }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      priorFocusRef.current?.focus();
    };
  }, [isOpen, closeHelpDrawer]);

  if (!isOpen) return null;

  // "Open full guide" must actually leave the active tour behind - not
  // just close this drawer. TourRuntimeContext's own navigate-wait-show
  // effect otherwise still thinks a tour step is driving the route, and
  // snaps the URL straight back to that step's route on the very next
  // render, silently cancelling this navigation (the exact reported bug:
  // the drawer/tour closes, but the user never actually lands on /help).
  // Ending the tour first (skip - replayable forever, never re-offered)
  // means activeTour is null before that effect can act, so the
  // navigation to /help actually sticks.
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
            {article?.title ?? "Help"}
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
          {article ? (
            <>
              <p className="mb-5 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
                {article.summary}
              </p>
              <HelpArticleBody blocks={article.blocks} anchors={false} />
              {article.related.length > 0 && (
                <div className="mt-6">
                  <p className="text-sm font-semibold">Related articles</p>
                  {article.related.map((link) => (
                    <button
                      key={link.id}
                      type="button"
                      onClick={() => openHelpDrawer(link.id)}
                      className="mt-1 block min-h-11 text-left text-sm underline"
                    >
                      {link.title}
                    </button>
                  ))}
                </div>
              )}
            </>
          ) : error ? (
            <div role="alert" className="text-sm">
              <p>{unavailable ? "This article isn't available." : "This article couldn't be loaded."}</p>
              {!unavailable && (
                <button type="button" onClick={retry} className="mt-2 min-h-11 rounded-md border px-3 font-semibold">
                  Try again
                </button>
              )}
            </div>
          ) : (
            <p role="status" className="text-sm">
              Loading article…
            </p>
          )}
        </div>
        <div className="border-t p-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <Link
            href={unavailable ? "/help" : articleHref(openSectionId)}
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
