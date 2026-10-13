import { describe, it, expect } from "vitest";
import { computePlacement, shouldUseSheetMode, VIEWPORT_MARGIN } from "@/lib/tours/placement";

const POPOVER = { width: 320, height: 220 };

describe("computePlacement", () => {
  it("places below the target when there's plenty of room (1920x1080 desktop)", () => {
    const target = { top: 200, left: 400, width: 100, height: 40 };
    const r = computePlacement(target, POPOVER, { width: 1920, height: 1080 });
    expect(r.placement).toBe("bottom");
    expect(r.top).toBeGreaterThan(target.top + target.height);
  });

  it("flips to top when there isn't enough room below (target near the bottom of a 1366x768 screen)", () => {
    const target = { top: 700, left: 400, width: 100, height: 40 };
    const r = computePlacement(target, POPOVER, { width: 1366, height: 768 });
    expect(r.placement).toBe("top");
    expect(r.top + POPOVER.height).toBeLessThanOrEqual(target.top);
  });

  it("never renders any part of the popover outside the viewport, however extreme the target position", () => {
    const cases = [
      { top: 0, left: 0, width: 20, height: 20 },
      { top: 1079, left: 1919, width: 1, height: 1 },
      { top: 400, left: 0, width: 10, height: 10 },
      { top: 400, left: 1910, width: 10, height: 10 },
    ];
    for (const target of cases) {
      const r = computePlacement(target, POPOVER, { width: 1920, height: 1080 });
      expect(r.left).toBeGreaterThanOrEqual(VIEWPORT_MARGIN);
      expect(r.top).toBeGreaterThanOrEqual(VIEWPORT_MARGIN);
      expect(r.left + POPOVER.width).toBeLessThanOrEqual(1920 - VIEWPORT_MARGIN + 0.01);
      expect(r.top + POPOVER.height).toBeLessThanOrEqual(1080 - VIEWPORT_MARGIN + 0.01);
    }
  });

  it("falls back to a clamped center placement when nothing around the target fits at all (tiny viewport)", () => {
    // A 320x220 popover cannot fit above/below/left/right a target that
    // fills almost the whole of a 360x400 viewport.
    const target = { top: 20, left: 20, width: 320, height: 360 };
    const r = computePlacement(target, POPOVER, { width: 360, height: 400 });
    expect(r.placement).toBe("center");
    expect(r.left).toBeGreaterThanOrEqual(VIEWPORT_MARGIN);
    expect(r.top).toBeGreaterThanOrEqual(VIEWPORT_MARGIN);
  });

  it("provides a maxHeight budget that always fits within the viewport minus margins", () => {
    const target = { top: 100, left: 100, width: 50, height: 50 };
    for (const viewport of [
      { width: 1920, height: 1080 },
      { width: 1280, height: 720 },
      { width: 390, height: 300 }, // very low height
    ]) {
      const r = computePlacement(target, POPOVER, viewport);
      expect(r.maxHeight).toBeLessThanOrEqual(viewport.height - VIEWPORT_MARGIN * 2 + 0.01);
      expect(r.maxHeight).toBeGreaterThan(0);
    }
  });

  it("respects a preferred placement when there's room for it", () => {
    const target = { top: 400, left: 400, width: 100, height: 40 };
    const r = computePlacement(target, POPOVER, { width: 1920, height: 1080 }, "right");
    expect(r.placement).toBe("right");
  });
});

describe("shouldUseSheetMode", () => {
  it("is false for ordinary desktop/tablet viewports", () => {
    expect(shouldUseSheetMode({ width: 1920, height: 1080 })).toBe(false);
    expect(shouldUseSheetMode({ width: 768, height: 1024 })).toBe(false);
  });

  it("is true for a narrow mobile width or a very short height", () => {
    expect(shouldUseSheetMode({ width: 375, height: 812 })).toBe(true);
    expect(shouldUseSheetMode({ width: 1024, height: 400 })).toBe(true);
  });
});
