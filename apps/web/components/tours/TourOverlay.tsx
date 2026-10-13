"use client";

import { createPortal } from "react-dom";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import { attachTourPlacement, type TourPlacementResult } from "@/lib/tours/floatingPlacement";
import { shouldUseSheetMode } from "@/lib/tours/placement";
import type { TourStep } from "@/lib/tours/types";

const TARGET_POLL_TIMEOUT_MS = 6000;
const TARGET_POLL_INTERVAL_MS = 150;

/**
 * Modal guided-tour overlay. Three cooperating pieces:
 *
 * 1. A full-viewport click/touch-eating scrim beneath the popover - the
 *    rest of the application is genuinely not interactive while a tour
 *    step is showing, not merely dimmed. Combined with a real focus trap
 *    and `document.body` scroll-lock, this is modal in substance, not
 *    just in ARIA attributes. It only mounts once the step actually has
 *    something to show (an anchored popover or the fallback below) -
 *    never blocking the page during the target-discovery poll, which is
 *    what the "no trapped-screen condition" acceptance criterion rules
 *    out: background-blocked-with-no-visible-card must never happen.
 * 2. Floating UI (lib/tours/floatingPlacement.ts) for anchored
 *    positioning - flip/shift/size handle every "recalculate on resize/
 *    scroll/route/target/zoom" requirement in one `autoUpdate`
 *    subscription.
 * 3. A centered fallback dialog - same controls, no spotlight - shown
 *    instead of silently skipping when a step's target genuinely can't
 *    be found after the poll window. The user always has an exit route
 *    (every control still works) rather than the tour vanishing with no
 *    explanation.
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
  const showing = !!activeTour && !!step && (!!targetEl || notFound);

  // Find the target (bounded poll), scroll it into view, then lock page
  // scroll for the duration of this step - the spec's preferred
  // behaviour ("lock normal user scrolling while each step is active")
  // rather than letting the popover chase a manually-scrolled page and
  // visually detach from its target. On timeout, fall back to the
  // centered dialog instead of silently skipping.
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

  // Scroll lock only while something is actually showing - restored the
  // instant it's gone (step change, skip, finish, or unmount).
  useEffect(() => {
    if (!showing) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, [showing]);

  // Floating UI positioning - only wired when there's a real target to
  // anchor to; the fallback dialog is simply centered via CSS instead.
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

  useEffect(() => {
    if (!targetEl) setSheetMode(shouldUseSheetMode({ width: window.innerWidth, height: window.innerHeight }));
  }, [targetEl, notFound]);

  // Focus trap + Escape-to-skip, active whenever anything is showing
  // (anchored or fallback). Background inertness is handled by the
  // full-viewport scrim, not by toggling `inert` on the app root -
  // simpler, and avoids fighting Next.js's own root node ownership.
  useEffect(() => {
    if (!showing) return;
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
  }, [showing, skip]);

  if (!activeTour || !step || !showing || typeof document === "undefined") return null;

  const stepNumber = activeTour.stepIndex + 1;
  const total = activeTour.steps.length;
  const rect = targetEl?.getBoundingClientRect();
  const fallback = !targetEl; // notFound, no real target to anchor to

  return createPortal(
    <>
      {/* Full-viewport scrim: physically sits above every other element
          on the page (position: fixed, inset-0, same tour z-index), so
          every click/touch on the app lands on this element instead of
          whatever is visually behind it - the rest of the app is
          genuinely not interactive while a step is showing, not merely
          dimmed with live controls underneath. */}
      <div aria-hidden="true" className="fixed inset-0 z-[var(--dt-z-tour)]" style={{ background: fallback ? "rgba(15, 23, 42, 0.46)" : "transparent" }} />
      {rect && (
        <div
          aria-hidden="true"
          className="dt-tour-spotlight pointer-events-none fixed z-[var(--dt-z-tour)]"
          style={{ top: rect.top - 4, left: rect.left - 4, width: rect.width + 8, height: rect.height + 8 }}
        />
      )}
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="dt-tour-heading"
        tabIndex={-1}
        className={`dt-tour-popover fixed z-[var(--dt-z-tour)] flex w-80 flex-col focus:outline-none ${
          fallback ? "left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2" : sheetMode ? "dt-tour-popover--sheet" : ""
        }`}
        style={
          fallback
            ? { maxHeight: "80vh" }
            : sheetMode
              ? { maxHeight: "80vh" }
              : {
                  top: pos?.top ?? (rect ? rect.bottom + 10 : 16),
                  left: pos?.left ?? 16,
                  maxHeight: pos?.maxHeight ?? 400,
                }
        }
      >
        <TourPopoverBody step={step} stepNumber={stepNumber} total={total} skip={skip} />
        <TourPopoverFooter
          canGoBack={activeTour.stepIndex > 0}
          isLastStep={stepNumber === total}
          back={back}
          next={next}
          maybeLater={maybeLater}
        />
      </div>
    </>,
    document.body,
  );
}

function TourPopoverBody({
  step,
  stepNumber,
  total,
  skip,
}: {
  step: TourStep;
  stepNumber: number;
  total: number;
  skip: () => void;
}) {
  return (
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
  );
}

function TourPopoverFooter({
  canGoBack,
  isLastStep,
  back,
  next,
  maybeLater,
}: {
  canGoBack: boolean;
  isLastStep: boolean;
  back: () => void;
  next: () => void;
  maybeLater: () => void;
}) {
  return (
    <div className="dt-tour-footer flex items-center justify-between gap-2 px-4 py-3">
      <button type="button" onClick={maybeLater} className="text-xs font-semibold underline" style={{ color: "var(--dt-tour-text-muted)" }}>
        Maybe later
      </button>
      <div className="flex gap-2">
        {canGoBack && (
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
          {isLastStep ? "Finish" : "Next"}
        </button>
      </div>
    </div>
  );
}
