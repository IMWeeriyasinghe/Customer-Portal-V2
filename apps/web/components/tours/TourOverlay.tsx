"use client";

import { createPortal } from "react-dom";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import { useHelpDrawer } from "@/lib/help/HelpDrawerContext";
import { attachTourPlacement, type TourPlacementResult } from "@/lib/tours/floatingPlacement";
import { shouldUseSheetMode } from "@/lib/tours/placement";
import type { TourStep } from "@/lib/tours/types";

const TARGET_POLL_TIMEOUT_MS = 6000;
const TARGET_POLL_INTERVAL_MS = 150;
/** Bounded wait for the measured popover to confirm itself on-screen before giving up and using the fallback dialog instead. */
const READINESS_TIMEOUT_MS = 2000;
const VIEWPORT_TOLERANCE_PX = 2;

/**
 * Modal guided-tour overlay. Round 5: the popover is measured and
 * verified actually on-screen BEFORE the blocking scrim/scroll-lock/
 * focus-trap activate and before it's revealed to the user - closing
 * the gap where a mispositioned card could leave the page blocked with
 * nothing visible to interact with. Four cooperating pieces:
 *
 * 1. Readiness gate: once a target is found, the popover mounts
 *    immediately but stays invisible (`opacity: 0`, non-interactive)
 *    while its real DOM box is measured - `getComputedStyle(...).
 *    position === "fixed"`, non-zero size, and its bounding rect inside
 *    the viewport's safe margin. Only once all three hold does it
 *    become visible and does the scrim/lock/focus-trap engage. If that
 *    never happens within a bounded timeout, it falls back (next
 *    point) rather than leaving an invisible, unreachable card.
 * 2. A centered fallback dialog - same controls, no spotlight, always
 *    deterministically on-screen (plain centering, no Floating UI
 *    math) - used both when a step's target can't be found at all, and
 *    when an anchored popover's own on-screen readiness can't be
 *    confirmed in time.
 * 3. A full-viewport click/touch-eating scrim beneath the popover - the
 *    rest of the application is genuinely not interactive while a step
 *    is visible, not merely dimmed. Combined with a real focus trap and
 *    `document.body` scroll-lock, this is modal in substance, not just
 *    ARIA attributes. It only ever mounts once the card is confirmed
 *    visible (or in fallback mode) - never during target discovery or
 *    readiness measurement, which is what keeps the "no trapped-screen"
 *    condition true even while this gate is waiting.
 * 4. Floating UI (lib/tours/floatingPlacement.ts) for anchored
 *    positioning - flip/shift/size handle every "recalculate on
 *    resize/scroll/route/target/zoom" case via one `autoUpdate`
 *    subscription. `position: fixed` itself comes only from the
 *    `fixed` Tailwind utility class (anchored) or `.dt-tour-popover--
 *    sheet` (mobile) - this component never sets `top`/`left` from more
 *    than one source at once.
 */
export function TourOverlay() {
  const { activeTour, next, back, skip, maybeLater } = useTourRuntime();
  const { openHelpDrawer, openSectionId: helpDrawerOpenSectionId } = useHelpDrawer();
  const [targetEl, setTargetEl] = useState<Element | null>(null);
  const [notFound, setNotFound] = useState(false);
  const [pos, setPos] = useState<TourPlacementResult | null>(null);
  const [sheetMode, setSheetMode] = useState(false);
  const [ready, setReady] = useState(false);
  const [readinessFailed, setReadinessFailed] = useState(false);
  const dialogRef = useRef<HTMLDivElement>(null);
  const priorFocusRef = useRef<HTMLElement | null>(null);
  // Mirrors helpDrawerOpenSectionId synchronously for the focus-trap
  // effect's cleanup below, which must NOT steal focus back from the
  // Help drawer when the effect re-runs because the drawer just opened
  // (only when the tour dialog itself is actually going away/hiding).
  const helpDrawerOpenRef = useRef(false);
  useLayoutEffect(() => {
    helpDrawerOpenRef.current = Boolean(helpDrawerOpenSectionId);
  }, [helpDrawerOpenSectionId]);

  const step = activeTour?.steps[activeTour.stepIndex];
  const fallback = notFound || readinessFailed;
  const visible = !!activeTour && !!step && (fallback || (!!targetEl && ready));
  const mounted = !!activeTour && !!step && (!!targetEl || fallback);

  // Find the target (bounded poll), scroll it into view. On timeout,
  // fall back to the centered dialog instead of silently skipping.
  useEffect(() => {
    if (!step) return;
    const currentStep = step;
    const tourId = activeTour?.tour.tour_id;
    setTargetEl(null);
    setNotFound(false);
    setReady(false);
    setReadinessFailed(false);
    setPos(null);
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

  // Scroll lock only once the card is actually visible (or the fallback
  // is showing) - never during target discovery or readiness
  // measurement, so the page is never blocked with nothing presentable.
  useEffect(() => {
    if (!visible) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, [visible]);

  // Floating UI positioning - only wired when there's a real target to
  // anchor to; the fallback dialog is simply centered via CSS instead.
  useEffect(() => {
    if (!targetEl || !dialogRef.current || fallback) return;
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
  }, [targetEl, step?.placement, fallback]);

  // Readiness check: verify the mounted-but-still-invisible popover is
  // genuinely `position: fixed`, has real size, and sits fully inside
  // the viewport's safe margin before revealing it or engaging the
  // scrim/lock/focus-trap. Re-checked whenever Floating UI recomputes
  // `pos` or the sheet/anchored mode changes.
  useEffect(() => {
    if (fallback || ready || !targetEl) return;
    let cancelled = false;
    const raf = requestAnimationFrame(() => {
      if (cancelled) return;
      const el = dialogRef.current;
      if (!el) return;
      const box = el.getBoundingClientRect();
      const isFixed = window.getComputedStyle(el).position === "fixed";
      const hasSize = box.width > 0 && box.height > 0;
      const withinViewport =
        box.top >= -VIEWPORT_TOLERANCE_PX &&
        box.left >= -VIEWPORT_TOLERANCE_PX &&
        box.right <= window.innerWidth + VIEWPORT_TOLERANCE_PX &&
        box.bottom <= window.innerHeight + VIEWPORT_TOLERANCE_PX;
      if (isFixed && hasSize && withinViewport) {
        setReady(true);
      }
    });
    return () => {
      cancelled = true;
      cancelAnimationFrame(raf);
    };
  }, [pos, sheetMode, targetEl, fallback, ready]);

  // Bounded wait for readiness - if the card never confirms itself
  // on-screen in time, switch to the guaranteed-safe centered fallback
  // rather than leaving an invisible, unreachable card up indefinitely.
  useEffect(() => {
    if (!targetEl || ready || fallback) return;
    const timer = setTimeout(() => {
      if (process.env.NODE_ENV !== "production") {
        console.warn("[tours] popover readiness not confirmed within timeout - using centered fallback");
      }
      setReadinessFailed(true);
    }, READINESS_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [targetEl, ready, fallback]);

  useEffect(() => {
    if (!targetEl) setSheetMode(shouldUseSheetMode({ width: window.innerWidth, height: window.innerHeight }));
  }, [targetEl, notFound]);

  // Focus trap + Escape-to-skip, active only once the card is visible
  // (anchored-and-ready, or fallback). Background inertness is handled
  // by the full-viewport scrim, not by toggling `inert` on the app
  // root - simpler, and avoids fighting Next.js's own root node
  // ownership.
  useEffect(() => {
    if (!visible) return;
    priorFocusRef.current = document.activeElement as HTMLElement | null;
    dialogRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      // The Learn More drawer is a higher, independently-interactive
      // layer (see --dt-z-help-drawer) with its own Escape/focus
      // handling - while it's open, this tour-level trap must get out
      // of its way entirely, or Escape inside the drawer also skips the
      // whole tour and Tab gets fought over between two traps.
      if (helpDrawerOpenSectionId) return;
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
      // Don't steal focus back from the Help drawer - this cleanup also
      // fires when helpDrawerOpenSectionId changes (the drawer opening),
      // not only when the tour dialog itself is going away.
      if (!helpDrawerOpenRef.current) priorFocusRef.current?.focus();
    };
  }, [visible, skip, helpDrawerOpenSectionId]);

  if (!activeTour || !step || !mounted || typeof document === "undefined") return null;

  const stepNumber = activeTour.stepIndex + 1;
  const total = activeTour.steps.length;
  const rect = targetEl?.getBoundingClientRect();
  const anchored = !fallback;

  return createPortal(
    <>
      {/* Full-viewport scrim: physically sits above every other element
          on the page (position: fixed, inset-0, same tour z-index), so
          every click/touch on the app lands on this element instead of
          whatever is visually behind it. Only mounted once the card is
          actually visible. */}
      {visible && (
        <div
          aria-hidden="true"
          className="fixed inset-0 z-[var(--dt-z-tour)]"
          style={{ background: fallback ? "rgba(15, 23, 42, 0.46)" : "transparent" }}
        />
      )}
      {visible && anchored && rect && (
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
        style={{
          opacity: visible ? 1 : 0,
          pointerEvents: visible ? "auto" : "none",
          ...(sheetMode
            ? { maxHeight: "65vh" }
            : fallback
              ? { maxHeight: "80vh" }
              : {
                top: pos?.top ?? (rect ? rect.bottom + 10 : 16),
                left: pos?.left ?? 16,
                maxHeight: pos?.maxHeight ?? 400,
              }),
        }}
      >
        <TourPopoverBody step={step} stepNumber={stepNumber} total={total} skip={skip} openHelpDrawer={openHelpDrawer} compact={sheetMode} />
        <TourPopoverFooter
          canGoBack={activeTour.stepIndex > 0}
          isLastStep={stepNumber === total}
          back={back}
          next={next}
          maybeLater={maybeLater}
          compact={sheetMode}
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
  openHelpDrawer,
  compact,
}: {
  step: TourStep;
  stepNumber: number;
  total: number;
  skip: () => void;
  openHelpDrawer: (sectionId: string) => void;
  compact?: boolean;
}) {
  return (
    <div className={`dt-tour-body overflow-y-auto ${compact ? "p-3" : "p-4"}`}>
      <div className={`flex items-center justify-between gap-2 ${compact ? "mb-1.5" : "mb-2"}`}>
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
      <h2 id="dt-tour-heading" className={compact ? "text-[13px] font-bold" : "text-sm font-bold"} style={{ color: "var(--dt-tour-text-title)" }}>
        {step.heading}
      </h2>
      <p className={`leading-relaxed ${compact ? "mt-1 text-[13px]" : "mt-1.5 text-sm"}`} style={{ color: "var(--dt-tour-text-body)" }}>
        {step.body}
      </p>
      {step.learnMoreSectionId && (
        <button
          type="button"
          onClick={() => openHelpDrawer(step.learnMoreSectionId!)}
          className="mt-1.5 inline-block text-xs font-bold underline"
          style={{ color: "var(--dt-brand-orange)" }}
        >
          Learn more
        </button>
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
  compact,
}: {
  canGoBack: boolean;
  isLastStep: boolean;
  back: () => void;
  next: () => void;
  maybeLater: () => void;
  compact?: boolean;
}) {
  // Touch targets stay >=44px tall (thumb-friendly) even in the tighter
  // mobile/sheet layout - "compact" trims horizontal padding and gap,
  // never the tappable height.
  const btnPad = compact ? "px-2.5 py-2.5" : "px-3 py-1.5";
  return (
    <div className={`dt-tour-footer flex flex-wrap items-center justify-between gap-2 ${compact ? "px-3 py-2" : "px-4 py-3"}`}>
      <button
        type="button"
        onClick={maybeLater}
        className={`text-xs font-semibold underline ${compact ? "py-2.5" : ""}`}
        style={{ color: "var(--dt-tour-text-muted)" }}
      >
        Maybe later
      </button>
      <div className="flex gap-2">
        {canGoBack && (
          <button
            type="button"
            onClick={back}
            className={`rounded-md border text-sm font-semibold transition-colors ${btnPad}`}
            style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-tour-text-body)" }}
          >
            Back
          </button>
        )}
        <button
          type="button"
          onClick={next}
          className={`rounded-md text-sm font-semibold text-white shadow-sm transition-colors ${btnPad}`}
          style={{ background: "linear-gradient(135deg, var(--dt-brand-orange), var(--dt-brand-orange-happy))" }}
        >
          {isLastStep ? "Finish" : "Next"}
        </button>
      </div>
    </div>
  );
}
