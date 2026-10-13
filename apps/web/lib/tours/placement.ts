/**
 * Pure, viewport-aware popover placement for the tour overlay (UX
 * correction round 2 - the original implementation only ever anchored
 * "below the target", which clipped Next/Back off-screen on a short
 * viewport). No DOM access here deliberately, so this is testable
 * without rendering anything - TourOverlay.tsx supplies the measured
 * rects and calls this on every mount, resize, scroll, route change and
 * target change.
 */
export interface Rect {
  top: number;
  left: number;
  width: number;
  height: number;
}

export interface Viewport {
  width: number;
  height: number;
}

export type Placement = "top" | "bottom" | "left" | "right" | "center";

export interface PlacementResult {
  placement: Placement;
  top: number;
  left: number;
  /** The popover's own usable height budget at this viewport - callers cap/scroll the body to this. */
  maxHeight: number;
}

export const VIEWPORT_MARGIN = 16;
const GAP = 10;
const MIN_FIT_HEIGHT = 140;
const MIN_FIT_WIDTH = 180;

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(value, max));
}

function placeAt(
  placement: Placement,
  target: Rect,
  popover: { width: number; height: number },
  viewport: Viewport,
): PlacementResult {
  let top: number;
  let left: number;
  switch (placement) {
    case "bottom":
      top = target.top + target.height + GAP;
      left = target.left;
      break;
    case "top":
      top = target.top - GAP - popover.height;
      left = target.left;
      break;
    case "right":
      top = target.top;
      left = target.left + target.width + GAP;
      break;
    case "left":
      top = target.top;
      left = target.left - GAP - popover.width;
      break;
    case "center":
    default:
      top = (viewport.height - popover.height) / 2;
      left = (viewport.width - popover.width) / 2;
      break;
  }

  const maxTop = Math.max(VIEWPORT_MARGIN, viewport.height - popover.height - VIEWPORT_MARGIN);
  const maxLeft = Math.max(VIEWPORT_MARGIN, viewport.width - popover.width - VIEWPORT_MARGIN);
  top = clamp(top, VIEWPORT_MARGIN, maxTop);
  left = clamp(left, VIEWPORT_MARGIN, maxLeft);

  const maxHeight = Math.max(MIN_FIT_HEIGHT, viewport.height - VIEWPORT_MARGIN * 2);
  return { placement, top, left, maxHeight };
}

/**
 * Picks the first placement (in fallback order, starting from
 * `preferred`) with enough room, clamped so the popover never renders
 * outside the viewport - never just "bottom, then hope". Falls back to
 * "center" (a floating, fully-clamped placement) when nothing around the
 * target genuinely fits, which always succeeds since center is clamped
 * to the viewport itself.
 */
export function computePlacement(
  target: Rect,
  popover: { width: number; height: number },
  viewport: Viewport,
  preferred: Exclude<Placement, "center"> | "auto" = "auto",
): PlacementResult {
  const spaceBelow = viewport.height - (target.top + target.height) - GAP - VIEWPORT_MARGIN;
  const spaceAbove = target.top - GAP - VIEWPORT_MARGIN;
  const spaceRight = viewport.width - (target.left + target.width) - GAP - VIEWPORT_MARGIN;
  const spaceLeft = target.left - GAP - VIEWPORT_MARGIN;

  const fallbackOrder: Placement[] = ["bottom", "top", "right", "left", "center"];
  const order: Placement[] =
    preferred === "auto"
      ? fallbackOrder
      : [preferred, ...fallbackOrder.filter((p) => p !== preferred)];

  for (const candidate of order) {
    if (candidate === "bottom" && spaceBelow >= Math.min(popover.height, MIN_FIT_HEIGHT)) {
      return placeAt("bottom", target, popover, viewport);
    }
    if (candidate === "top" && spaceAbove >= Math.min(popover.height, MIN_FIT_HEIGHT)) {
      return placeAt("top", target, popover, viewport);
    }
    if (candidate === "right" && spaceRight >= Math.min(popover.width, MIN_FIT_WIDTH)) {
      return placeAt("right", target, popover, viewport);
    }
    if (candidate === "left" && spaceLeft >= Math.min(popover.width, MIN_FIT_WIDTH)) {
      return placeAt("left", target, popover, viewport);
    }
  }
  return placeAt("center", target, popover, viewport);
}

/** A genuinely small/short viewport gets the bottom-sheet treatment instead of an anchored popover. */
export function shouldUseSheetMode(viewport: Viewport): boolean {
  return viewport.width < 480 || viewport.height < 480;
}
