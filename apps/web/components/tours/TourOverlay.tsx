"use client";

import { createPortal } from "react-dom";
import Link from "next/link";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import { computePlacement, shouldUseSheetMode, VIEWPORT_MARGIN, type PlacementResult } from "@/lib/tours/placement";

const TARGET_POLL_TIMEOUT_MS = 6000;
const TARGET_POLL_INTERVAL_MS = 150;
const DEFAULT_POPOVER_SIZE = { width: 320, height: 220 };

function viewportSize() {
  return { width: window.innerWidth, height: window.innerHeight };
}

/**
 * Anchored popover for the active tour step, following the same portal
 * technique already proven by Sidebar.tsx's collapsed-state tooltip, but
 * with a real viewport-aware placement engine (lib/tours/placement.ts)
 * instead of a fixed "always below" offset - the original version let
 * Next/Back clip off a short viewport (Dev review, round 2). Recomputes
 * on resize, scroll, and whenever the target/step changes; on a narrow
 * or short viewport it switches to a bottom-sheet instead of trying to
 * preserve a desktop anchored layout that no longer fits.
 */
export function TourOverlay() {
  const { activeTour, next, back, skip, maybeLater } = useTourRuntime();
  const [targetRect, setTargetRect] = useState<DOMRect | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [placement, setPlacement] = useState<PlacementResult | null>(null);
  const [sheetMode, setSheetMode] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const priorFocusRef = useRef<HTMLElement | null>(null);
  const popoverSizeRef = useRef(DEFAULT_POPOVER_SIZE);

  const step = activeTour?.steps[activeTour.stepIndex];

  // Find the target (bounded poll, auto-skip on timeout), then scroll it
  // into a visible position before measuring - a target inside a
  // scrollable table/long page must never stay hidden behind the
  // viewport edge, a sticky header, or the sidebar.
  useEffect(() => {
    if (!step) return;
    const currentStep = step;
    const tourId = activeTour?.tour.tour_id;
    setTargetRect(null);
    setNotFound(false);
    let cancelled = false;
    const startedAt = Date.now();

    function poll() {
      if (cancelled) return;
      const el = document.querySelector(`[data-tour="${currentStep.target}"]`);
      if (el) {
        el.scrollIntoView({ block: "center", inline: "nearest" });
        // scrollIntoView is async-ish (smooth scrolling, layout settling) -
        // one rAF is enough for a same-frame instant scroll to land before
        // the first real measurement.
        requestAnimationFrame(() => {
          if (!cancelled) setTargetRect(el.getBoundingClientRect());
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

  // Auto-skip (never block) when the target genuinely never appears.
  useEffect(() => {
    if (notFound) next();
  }, [notFound, next]);

  function recompute(rect: DOMRect | null) {
    const vp = viewportSize();
    setSheetMode(shouldUseSheetMode(vp));
    if (!rect) return;
    setPlacement(
      computePlacement(
        { top: rect.top, left: rect.left, width: rect.width, height: rect.height },
        popoverSizeRef.current,
        vp,
        step?.placement && step.placement !== "auto" ? step.placement : "auto",
      ),
    );
  }

  // Recalculate on every signal that can move the target or change the
  // viewport - resize, scroll (capture phase, so a scroll inside any
  // nested scrollable container is caught too), and orientation change.
  // Never computed once and assumed static.
  useEffect(() => {
    recompute(targetRect);
    const onChange = () => recompute(targetRect);
    window.addEventListener("resize", onChange);
    window.addEventListener("scroll", onChange, true);
    window.addEventListener("orientationchange", onChange);
    return () => {
      window.removeEventListener("resize", onChange);
      window.removeEventListener("scroll", onChange, true);
      window.removeEventListener("orientationchange", onChange);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [targetRect, step?.id]);

  // Two-pass sizing: once the dialog has actually rendered, measure its
  // real size and recompute placement against that instead of the
  // estimate - a long body (e.g. a Learn More link present) can be
  // taller than the default guess.
  useLayoutEffect(() => {
    if (!dialogRef.current) return;
    const ro = new ResizeObserver((entries) => {
      const entry = entries[0];
      if (!entry) return;
      const { width, height } = entry.contentRect;
      if (width === 0 || height === 0) return;
      popoverSizeRef.current = { width, height };
      recompute(targetRect);
    });
    ro.observe(dialogRef.current);
    return () => ro.disconnect();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [targetRect, step?.id]);

  useEffect(() => {
    if (!targetRect) return;
    priorFocusRef.current = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        skip();
        return;
      }
      if (e.key === "Tab" && dialogRef.current) {
        const focusables = dialogRef.current.querySelectorAll<HTMLElement>("button, [href], input, select, textarea, [tabindex]:not([tabindex='-1'])");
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
  }, [targetRect, skip]);

  if (!activeTour || !step || !targetRect || typeof document === "undefined") return null;

  const stepNumber = activeTour.stepIndex + 1;
  const total = activeTour.steps.length;
  const popoverStyle: React.CSSProperties = sheetMode
    ? { maxHeight: "80vh", maxWidth: `calc(100vw - ${VIEWPORT_MARGIN * 2}px)` }
    : {
        top: placement?.top ?? targetRect.bottom + 10,
        left: placement?.left ?? VIEWPORT_MARGIN,
        maxHeight: placement?.maxHeight ?? 400,
        maxWidth: `calc(100vw - ${VIEWPORT_MARGIN * 2}px)`,
      };

  const titleColor = "var(--dt-tour-text-title)";
  const bodyColor = "var(--dt-tour-text-body)";
  const mutedColor = "var(--dt-tour-text-muted)";

  return createPortal(
    <>
      <div
        aria-hidden="true"
        className="dt-tour-spotlight pointer-events-none fixed z-[var(--dt-z-tour)]"
        style={{
          top: targetRect.top - 4,
          left: targetRect.left - 4,
          width: targetRect.width + 8,
          height: targetRect.height + 8,
        }}
      />
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="dt-tour-heading"
        tabIndex={-1}
        className={`dt-tour-popover fixed z-[var(--dt-z-tour)] flex w-80 flex-col focus:outline-none ${sheetMode ? "dt-tour-popover--sheet" : ""}`}
        style={popoverStyle}
      >
        <div className="dt-tour-body overflow-y-auto p-4">
          <div className="mb-2 flex items-center justify-between gap-2">
            <span className="dt-tour-step-badge" aria-hidden="true">
              {stepNumber}
            </span>
            <span className="text-xs font-medium" style={{ color: mutedColor }} aria-live="polite">
              Step {stepNumber} of {total}
            </span>
            <button
              type="button"
              onClick={skip}
              aria-label="Skip this tour"
              className="ml-auto text-xs font-semibold underline"
              style={{ color: mutedColor }}
            >
              Skip
            </button>
          </div>
          <h2 id="dt-tour-heading" className="text-sm font-bold" style={{ color: titleColor }}>
            {step.heading}
          </h2>
          <p className="mt-1.5 text-sm leading-relaxed" style={{ color: bodyColor }}>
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
            style={{ color: mutedColor }}
          >
            Maybe later
          </button>
          <div className="flex gap-2">
            {activeTour.stepIndex > 0 && (
              <button
                type="button"
                onClick={back}
                className="rounded-md border px-3 py-1.5 text-sm font-semibold transition-colors"
                style={{ borderColor: "var(--dt-border-medium)", color: bodyColor }}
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
