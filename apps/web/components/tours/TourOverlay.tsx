"use client";

import { createPortal } from "react-dom";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import { attachTourPlacement, type TourPlacementResult } from "@/lib/tours/floatingPlacement";
import { shouldUseSheetMode } from "@/lib/tours/placement";

const TARGET_POLL_TIMEOUT_MS = 6000;
const TARGET_POLL_INTERVAL_MS = 150;

/**
 * Modal guided-tour overlay (round 3 rewrite). Three cooperating pieces:
 *
 * 1. A full-viewport click/touch-eating scrim beneath the popover - the
 *    rest of the application is genuinely not interactive while a tour
 *    step is showing, not merely dimmed. Combined with a real focus trap
 *    and `document.body` scroll-lock, this is modal in substance, not
 *    just in ARIA attributes.
 * 2. Floating UI (lib/tours/floatingPlacement.ts) for positioning -
 *    flip/shift/size handle every "recalculate on resize/scroll/route/
 *    target/zoom" requirement in one `autoUpdate` subscription, instead
 *    of hand-wired listeners.
 * 3. A bottom-sheet variant on small/short viewports instead of forcing
 *    a desktop anchored popover where it no longer makes sense.
 */
export function TourOverlay() {
  const { activeTour, next, back, skip, maybeLater } = useTourRuntime();
  const [targetEl, setTargetEl] = useState<Element | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [pos, setPos] = useState<TourPlacementResult | null>(null);
  const [sheetMode, setSheetMode] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const priorFocusRef = useRef<HTMLElement | null>(null);

  const step = activeTour?.steps[activeTour.stepIndex];

  // Find the target (bounded poll, auto-skip on timeout), scroll it into
  // view, then lock page scroll for the duration of this step - per the
  // spec's preferred behaviour ("lock normal user scrolling while each
  // step is active") rather than letting the popover chase a manually-
  // scrolled page and visually detach from its target.
  useEffect(() => {
    if (!step) return;
    const currentStep = step;
    const tourId = activeTour?.tour.tour_id;
    setTargetEl(null);
    setNotFound(false);
    let cancelled = false;
    const startedAt = Date.now();

    function poll() {
      if (cancelled) return;
      const el = document.querySelector(`[data-tour="${currentStep.target}"]`);
      if (el) {
        el.scrollIntoView({ block: "center", inline: "nearest" });
        requestAnimationFrame(() => {
          if (!cancelled) setTargetEl(el);
        });
        return;
      }
      if (Date.now() - startedAt > TARGET_POLL_TIMEOUT_MS) {
        if (process.env.NODE_ENV !== "production") {
          console.warn(`[tours] target not found: tour=${tourId} step=${currentStep.id} target=${currentStep.target}`);
        }
        setNotFound(true);
        return;
      }
      setTimeout(poll, TARGET_POLL_INTERVAL_MS);
    }
    poll();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step?.id, activeTour?.tour.tour_id]);

  useEffect(() => {
    if (notFound) next();
  }, [notFound, next]);

  // Scroll lock for the lifetime of the active popover - restored the
  // instant it's gone (step change, skip, finish, or unmount).
  useEffect(() => {
    if (!targetEl) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, [targetEl]);

  // Floating UI positioning, wired directly to the real target and
  // popover DOM nodes - autoUpdate covers resize/scroll/zoom/content-
  // change on its own.
  useEffect(() => {
    if (!targetEl || !dialogRef.current) return;
    setSheetMode(shouldUseSheetMode({ width: window.innerWidth, height: window.innerHeight }));
    const onResize = () => setSheetMode(shouldUseSheetMode({ width: window.innerWidth, height: window.innerHeight }));
    window.addEventListener("resize", onResize);
    window.addEventListener("orientationchange", onResize);
    const detach = attachTourPlacement(
      targetEl,
      dialogRef.current,
      setPos,
      step?.placement && step.placement !== "auto" ? step.placement : undefined,
    );
    return () => {
      window.removeEventListener("resize", onResize);
      window.removeEventListener("orientationchange", onResize);
      detach();
    };
  }, [targetEl, step?.placement]);

  // Focus trap + Escape-to-skip. Background inertness is handled by the
  // full-viewport scrim below, not by toggling `inert` on the app root -
  // simpler, and avoids fighting Next.js's own root node ownership.
  useEffect(() => {
    if (!targetEl) return;
    priorFocusRef.current = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        skip();
        return;
      }
      if (e.key === "Tab" && dialogRef.current) {
        const focusables = dialogRef.current.querySelectorAll<HTMLElement>(
          "button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])",
        );
        if (focusables.length === 0) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      priorFocusRef.current?.focus();
    };
  }, [targetEl, skip]);

  if (!activeTour || !step || !targetEl || typeof document === "undefined") return null;

  const stepNumber = activeTour.stepIndex + 1;
  const total = activeTour.steps.length;
  const rect = targetEl.getBoundingClientRect();

  return createPortal(
    <>
      {/* Full-viewport scrim: physically sits above every other element
          on the page (position: fixed, inset-0, same tour z-index), so
          every click/touch on the app lands on this element instead of
          whatever is visually behind it - the rest of the app is
          genuinely not interactive while a step is showing, not merely
          dimmed with live controls underneath. */}
      <div aria-hidden="true" className="fixed inset-0 z-[var(--dt-z-tour)]" style={{ background: "transparent" }} />
      <div
        aria-hidden="true"
        className="dt-tour-spotlight pointer-events-none fixed z-[var(--dt-z-tour)]"
        style={{
          top: rect.top - 4,
          left: rect.left - 4,
          width: rect.width + 8,
          height: rect.height + 8,
        }}
      />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="dt-tour-heading"
        tabIndex={-1}
        className={`dt-tour-popover fixed z-[var(--dt-z-tour)] flex w-80 flex-col focus:outline-none ${sheetMode ? "dt-tour-popover--sheet" : ""}`}
        style={
          sheetMode
            ? { maxHeight: "80vh" }
            : {
                top: pos?.top ?? rect.bottom + 10,
                left: pos?.left ?? 16,
                maxHeight: pos?.maxHeight ?? 400,
              }
        }
      >
        <div className="dt-tour-body overflow-y-auto p-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="dt-tour-step-badge" aria-hidden="true">
              {stepNumber}
            </span>
            <span className="text-xs font-medium" style={{ color: "var(--dt-tour-text-muted)" }} aria-live="polite">
              Step {stepNumber} of {total}
            </span>
            <button
              type="button"
              onClick={skip}
              aria-label="Skip this tour"
              className="ml-auto text-xs font-semibold underline"
              style={{ color: "var(--dt-tour-text-muted)" }}
            >
              Skip
            </button>
          </div>
          <h2 id="dt-tour-heading" className="text-sm font-bold" style={{ color: "var(--dt-tour-text-title)" }}>
            {step.heading}
          </h2>
          <p className="mt-1.5 text-sm leading-relaxed" style={{ color: "var(--dt-tour-text-body)" }}>
            {step.body}
          </p>
          {step.learnMoreSectionId && (
            <Link
              href={`/help?section=${encodeURIComponent(step.learnMoreSectionId)}`}
              target="_blank"
              className="mt-1.5 inline-block text-xs font-bold underline"
              style={{ color: "var(--dt-brand-orange)" }}
            >
              Learn more
            </Link>
          )}
        </div>
        <div className="dt-tour-footer flex items-center justify-between gap-2 px-4 py-3">
          <button
            type="button"
            onClick={maybeLater}
            className="text-xs font-semibold underline"
            style={{ color: "var(--dt-tour-text-muted)" }}
          >
            Maybe later
          </button>
          <div className="flex gap-2">
            {activeTour.stepIndex > 0 && (
              <button
                type="button"
                onClick={back}
                className="rounded-md border px-3 py-1.5 text-sm font-semibold transition-colors"
                style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-tour-text-body)" }}
              >
                Back
              </button>
            )}
            <button
              type="button"
              onClick={next}
              className="rounded-md px-3 py-1.5 text-sm font-semibold text-white shadow-sm transition-colors"
              style={{ background: "linear-gradient(135deg, var(--dt-brand-orange), var(--dt-brand-orange-happy))" }}
            >
              {stepNumber === total ? "Finish" : "Next"}
            </button>
          </div>
        </div>
      </div>
    </>,
    document.body,
  );
}
