import { describe, it, expect } from "vitest";
import { computePosition, flip, offset, shift, size, type Platform } from "@floating-ui/core";

/**
 * Validates the exact middleware configuration used by
 * lib/tours/floatingPlacement.ts (offset -> flip -> shift -> size)
 * against @floating-ui/core directly, via a minimal hand-written
 * "platform" of plain rect objects - no DOM/jsdom involved at all. This
 * is what proves our usage of Floating UI (not Floating UI itself,
 * which has its own upstream test suite) does what the Phase 1.5/round-3
 * spec requires: flips when the preferred side doesn't fit, and never
 * lets the popover's computed position fall outside the viewport.
 */
interface FakeRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

function makePlatform(viewport: { width: number; height: number }): Platform {
  return {
    getElementRects: async ({ reference, floating }) => ({
      reference: reference as FakeRect,
      floating: floating as FakeRect,
    }),
    getClippingRect: async () => ({ x: 0, y: 0, width: viewport.width, height: viewport.height }),
    getDimensions: async (el) => ({ width: (el as FakeRect).width, height: (el as FakeRect).height }),
  };
}

const POPOVER = { width: 320, height: 220 };

async function place(targetRect: { x: number; y: number; width: number; height: number }, viewport: { width: number; height: number }) {
  const reference = targetRect;
  const floating = { x: 0, y: 0, ...POPOVER };
  return computePosition(reference, floating, {
    platform: makePlatform(viewport),
    placement: "bottom",
    middleware: [offset(10), flip({ padding: 16 }), shift({ padding: 16 }), size({ padding: 16, apply: () => {} })],
  });
}

describe("floating-ui middleware configuration (offset+flip+shift+size)", () => {
  it("places below the target when there's plenty of room", async () => {
    const r = await place({ x: 400, y: 200, width: 100, height: 40 }, { width: 1920, height: 1080 });
    expect(r.placement).toBe("bottom");
    expect(r.y).toBeGreaterThan(200 + 40);
  });

  it("flips to top when there isn't enough room below (1366x768, target near the bottom)", async () => {
    const r = await place({ x: 400, y: 700, width: 100, height: 40 }, { width: 1366, height: 768 });
    expect(r.placement).toBe("top");
    expect(r.y + POPOVER.height).toBeLessThanOrEqual(700 + 1);
  });

  it("never computes a position outside the viewport, at extreme target positions", async () => {
    const cases = [
      { x: 0, y: 0, width: 20, height: 20 },
      { x: 1919, y: 1079, width: 1, height: 1 },
      { x: 0, y: 400, width: 10, height: 10 },
      { x: 1910, y: 400, width: 10, height: 10 },
    ];
    for (const target of cases) {
      const r = await place(target, { width: 1920, height: 1080 });
      expect(r.x).toBeGreaterThanOrEqual(0);
      expect(r.y).toBeGreaterThanOrEqual(0);
      expect(r.x + POPOVER.width).toBeLessThanOrEqual(1920);
      expect(r.y + POPOVER.height).toBeLessThanOrEqual(1080);
    }
  });
});
