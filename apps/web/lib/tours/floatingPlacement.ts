/**
 * Tour popover positioning (round 3 - replaces the hand-rolled flip/clamp
 * logic from lib/tours/placement.ts with Floating UI, per the explicit
 * instruction not to keep manually-calculated coordinates as the main
 * solution). @floating-ui/dom supplies: `flip()` (bottom -> top -> ... in
 * the order least likely to overlap the reference), `shift()` (keeps the
 * popover inside the viewport with a safe margin instead of letting it
 * spill off an edge - this is what guarantees the popover never renders
 * outside the viewport, at any target position), `size()` (shrinks the
 * popover's own maxHeight to whatever room is actually available, so the
 * body scrolls rather than overflowing), and `offset()` (the gap from
 * the target). `autoUpdate` covers every "recalculate on..." trigger
 * (resize, scroll including nested scroll containers, target layout
 * change) in one call instead of manually wiring separate listeners.
 */
import { autoUpdate, computePosition, flip, offset, type Placement, shift, size } from "@floating-ui/dom";

export const VIEWPORT_MARGIN = 16;
const MIN_FIT_HEIGHT = 140;

export interface TourPlacementResult {
  top: number;
  left: number;
  placement: Placement;
  maxHeight: number;
}

/**
 * Wires Floating UI to a real reference (the highlighted target) and
 * floating (the popover) element, calling `onUpdate` with the computed
 * position every time anything relevant changes - resize, scroll (any
 * ancestor, not just window), and a layout change on either element.
 * Returns a cleanup function - callers must invoke it when the
 * step/tour ends or the elements are about to unmount.
 */
export function attachTourPlacement(
  referenceEl: Element,
  floatingEl: HTMLElement,
  onUpdate: (result: TourPlacementResult) => void,
  preferred?: Placement,
): () => void {
  function recompute() {
    computePosition(referenceEl, floatingEl, {
      placement: preferred ?? "bottom",
      middleware: [
        offset(10),
        flip({ padding: VIEWPORT_MARGIN }),
        shift({ padding: VIEWPORT_MARGIN }),
        size({
          padding: VIEWPORT_MARGIN,
          apply: ({ availableHeight, elements }) => {
            elements.floating.style.setProperty("--dt-tour-fit-height", `${Math.max(MIN_FIT_HEIGHT, availableHeight)}px`);
          },
        }),
      ],
    }).then(({ x, y, placement }) => {
      const fit = parseFloat(floatingEl.style.getPropertyValue("--dt-tour-fit-height"));
      onUpdate({ top: y, left: x, placement, maxHeight: Number.isFinite(fit) ? fit : 400 });
    });
  }

  return autoUpdate(referenceEl, floatingEl, recompute);
}
