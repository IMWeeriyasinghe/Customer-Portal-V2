"use client";

import { useEffect, useState } from "react";

/**
 * True below Tailwind's `sm` breakpoint (640px). Renders as `false`
 * (desktop) until mounted, then updates - deliberately a single source of
 * truth for "which layout is mounted" rather than rendering both and
 * hiding one with CSS, which would duplicate every row in the DOM (bad
 * for screen readers and for testing - `getByText` would find two of
 * everything).
 */
export function useIsMobile(breakpointPx = 640): boolean {
  const [isMobile, setIsMobile] = useState(false);

  useEffect(() => {
    const query = window.matchMedia(`(max-width: ${breakpointPx - 1}px)`);
    setIsMobile(query.matches);
    const listener = (e: MediaQueryListEvent) => setIsMobile(e.matches);
    query.addEventListener("change", listener);
    return () => query.removeEventListener("change", listener);
  }, [breakpointPx]);

  return isMobile;
}
