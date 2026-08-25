"use client";

import { useEffect, useRef, useState } from "react";

/**
 * True once the observed element has ever entered the viewport (stays
 * true afterward - a row scrolled past shouldn't discard its
 * already-fetched photo). Used to defer expensive per-row fetches
 * (employee photos) until a row is actually visible, rather than firing
 * one request per row the instant a page of data renders - confirmed
 * live: a full page of avatars firing simultaneously contributed to
 * Azure SQL connection-pool pressure right after a serverless resume
 * (see app/services/sync/db_retry.py's 08001 entry on the API side).
 *
 * Falls back to "always in view" when IntersectionObserver isn't
 * available (very old browsers, some test environments) so a photo
 * never silently fails to load rather than degrading gracefully.
 */
export function useInView<T extends Element>(rootMargin = "200px"): [React.RefObject<T | null>, boolean] {
  const ref = useRef<T | null>(null);
  const [inView, setInView] = useState(false);

  useEffect(() => {
    if (inView) return;
    const el = ref.current;
    if (!el) return;
    if (typeof IntersectionObserver === "undefined") {
      setInView(true);
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setInView(true);
          observer.disconnect();
        }
      },
      { rootMargin }
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [inView, rootMargin]);

  return [ref, inView];
}
