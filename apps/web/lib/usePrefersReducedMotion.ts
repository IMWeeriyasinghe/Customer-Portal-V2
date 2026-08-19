"use client";

import { useEffect, useState } from "react";

/**
 * Shared reduced-motion signal (UAT Round 3) - every motion touch added
 * this pass (hero cross-fade, news-card entrance, Analytics card
 * entrance, Admin tab hover/active) gates behind this so a
 * prefers-reduced-motion user gets an instant, fully-functional
 * experience with zero animation anywhere. Also drives disabling the
 * hero's auto-advance timer entirely (manual prev/next/dot navigation
 * always remains available regardless).
 */
export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState(false);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mql = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReduced(mql.matches);
    const onChange = () => setReduced(mql.matches);
    mql.addEventListener("change", onChange);
    return () => mql.removeEventListener("change", onChange);
  }, []);

  return reduced;
}
