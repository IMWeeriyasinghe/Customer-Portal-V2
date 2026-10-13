/**
 * Small viewport-classification helper for the tour overlay. The actual
 * popover positioning math moved to lib/tours/floatingPlacement.ts
 * (Floating UI's flip/shift/size middleware) in round 3 - this file now
 * only decides desktop-anchored-popover vs. mobile-bottom-sheet mode,
 * which is orthogonal to how a desktop popover gets placed.
 */
export interface Viewport {
  width: number;
  height: number;
}

export const VIEWPORT_MARGIN = 16;

/** A genuinely small/short viewport gets the bottom-sheet treatment instead of an anchored popover. */
export function shouldUseSheetMode(viewport: Viewport): boolean {
  return viewport.width < 480 || viewport.height < 480;
}
