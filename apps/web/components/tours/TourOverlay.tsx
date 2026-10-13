"use client";

import { createPortal } from "react-dom";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";

const TARGET_POLL_TIMEOUT_MS = 6000;
const TARGET_POLL_INTERVAL_MS = 150;

/**
 * Anchored popover for the active tour step, following the same portal +
 * fixed-position-from-getBoundingClientRect technique already proven by
 * Sidebar.tsx's collapsed-state tooltip. Waits (bounded) for the step's
 * data-tour target to appear after a navigation; on timeout, auto-skips
 * to the next step rather than blocking - the same single failure mode a
 * failed permission predicate already uses.
 */
export function TourOverlay() {
  const { activeTour, next, back, skip, maybeLater } = useTourRuntime();
  const [rect, setRect] = useState<DOMRect | null>(null);
  const [notFound, setNotFound] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const priorFocusRef = useRef<HTMLElement | null>(null);

  const step = activeTour?.steps[activeTour.stepIndex];

  useEffect(() => {
    if (!step) return;
    const currentStep = step;
    const tourId = activeTour?.tour.tour_id;
    setRect(null);
    setNotFound(false);
    let cancelled = false;
    const startedAt = Date.now();

    function poll() {
      if (cancelled) return;
      const el = document.querySelector(`[data-tour="${currentStep.target}"]`);
      if (el) {
        setRect(el.getBoundingClientRect());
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

  useEffect(() => {
    if (!rect) return;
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
  }, [rect, skip]);

  if (!activeTour || !step || !rect || typeof document === "undefined") return null;

  const stepNumber = activeTour.stepIndex + 1;
  const total = activeTour.steps.length;
  const top = rect.bottom + 10;
  const left = Math.max(12, Math.min(rect.left, window.innerWidth - 336));

  return createPortal(
    <>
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
        className="dt-tour-popover fixed z-[var(--dt-z-tour)] w-80 p-4 focus:outline-none"
        style={{ top, left }}
      >
        <div className="mb-2 flex items-center justify-between gap-2">
          <span className="dt-tour-step-badge" aria-hidden="true">
            {stepNumber}
          </span>
          <span className="text-xs font-medium" style={{ color: "var(--dt-text-muted)" }} aria-live="polite">
            Step {stepNumber} of {total}
          </span>
          <button
            type="button"
            onClick={skip}
            aria-label="Skip this tour"
            className="ml-auto text-xs font-medium underline"
            style={{ color: "var(--dt-text-muted)" }}
          >
            Skip
          </button>
        </div>
        <h2 id="dt-tour-heading" className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          {step.heading}
        </h2>
        <p className="mt-1.5 text-sm leading-relaxed" style={{ color: "var(--dt-text-secondary)" }}>
          {step.body}
        </p>
        {step.learnMoreSectionId && (
          <Link
            href={`/help?section=${encodeURIComponent(step.learnMoreSectionId)}`}
            target="_blank"
            className="mt-1.5 inline-block text-xs font-medium underline"
            style={{ color: "var(--dt-brand-orange)" }}
          >
            Learn more
          </Link>
        )}
        <div className="mt-3 flex items-center justify-between gap-2 border-t pt-3" style={{ borderColor: "rgba(241, 89, 42, 0.15)" }}>
          <button
            type="button"
            onClick={maybeLater}
            className="text-xs font-medium underline"
            style={{ color: "var(--dt-text-muted)" }}
          >
            Maybe later
          </button>
          <div className="flex gap-2">
            {activeTour.stepIndex > 0 && (
              <button
                type="button"
                onClick={back}
                className="rounded-md border px-3 py-1.5 text-sm font-medium transition-colors"
                style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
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
