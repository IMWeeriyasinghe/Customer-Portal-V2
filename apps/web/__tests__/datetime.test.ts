import { describe, expect, it } from "vitest";
import { formatDateOnly, formatTimestamp } from "@/lib/datetime";

describe("formatTimestamp", () => {
  it("produces a fixed 'DD Mon YYYY, h:mm:ss am/pm' shape with a lowercase meridiem", () => {
    const d = new Date(2026, 8, 3, 2, 11, 47); // local-time constructor - no TZ ambiguity
    expect(formatTimestamp(d)).toBe("03 Sep 2026, 2:11:47 am");
  });

  it("renders noon and midnight correctly (12, never 0)", () => {
    expect(formatTimestamp(new Date(2026, 0, 1, 0, 0, 0))).toBe("01 Jan 2026, 12:00:00 am");
    expect(formatTimestamp(new Date(2026, 0, 1, 12, 0, 0))).toBe("01 Jan 2026, 12:00:00 pm");
  });

  it("pads single-digit day/minute/second but never the hour", () => {
    expect(formatTimestamp(new Date(2026, 8, 3, 9, 5, 7))).toBe("03 Sep 2026, 9:05:07 am");
  });

  it("returns an em dash for null/undefined/invalid input, never throws or shows 'Invalid Date'", () => {
    expect(formatTimestamp(null)).toBe("—");
    expect(formatTimestamp(undefined)).toBe("—");
    expect(formatTimestamp("not-a-date")).toBe("—");
  });
});

describe("formatDateOnly", () => {
  it("produces 'DD Mon YYYY' with no time component", () => {
    expect(formatDateOnly(new Date(2026, 8, 3))).toBe("03 Sep 2026");
  });
});
