"use client";

import { useEffect, useState } from "react";
import type { AuthHeaders } from "./api";

/**
 * Fetches a protected image URL WITH auth headers (a plain <img src> can't
 * send Authorization/X-Dev-User-Email) and exposes it as a blob object URL.
 * Used for the employee photo proxy (GET /staff/{id}/photo) - the browser
 * never talks to the real BambooHR-hosted URL directly, and the fetch
 * carries the same auth as every other API call.
 */
export function useAuthenticatedImage(url: string | null, headers: AuthHeaders): string | null {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);

  useEffect(() => {
    if (!url || !headers) {
      setObjectUrl(null);
      return;
    }

    let cancelled = false;
    let createdUrl: string | null = null;

    fetch(url, { headers })
      .then((res) => {
        if (!res.ok) throw new Error("no photo");
        return res.blob();
      })
      .then((blob) => {
        if (cancelled) return;
        createdUrl = URL.createObjectURL(blob);
        setObjectUrl(createdUrl);
      })
      .catch(() => {
        if (!cancelled) setObjectUrl(null);
      });

    return () => {
      cancelled = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
    // headers is a fresh object every render (lib/useAuth.ts) - keying off
    // its Authorization/X-Dev-User-Email value, not identity, avoids
    // refetching the same photo on every unrelated re-render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, headers ? JSON.stringify(headers) : null]);

  return objectUrl;
}
