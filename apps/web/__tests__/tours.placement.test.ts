import { describe, it, expect } from "vitest";
import { shouldUseSheetMode } from "@/lib/tours/placement";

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
