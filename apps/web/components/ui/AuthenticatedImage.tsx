"use client";

import React, { useEffect, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { config } from "@/lib/config";

const AUTH_REQUIRED_PREFIXES = [
  "/api/v1/dashboard/media/",
  "/api/v1/merchandise/catalogue/images/",
  "/api/v1/help/assets/",
];

function isLocallyStoredUrl(src: string): boolean {
  return AUTH_REQUIRED_PREFIXES.some((p) => src.startsWith(p));
}

/**
 * Renders an announcement image that may be either a locally-stored
 * upload (served through an authenticated proxy - GET /api/v1/dashboard/
 * media/{filename} requires an Authorization header, so a plain <img
 * src> 401s for it) or an externally-hosted https:// URL (which a plain
 * <img> already handles correctly, no auth needed). This is the fix for
 * "uploaded images are visible in the admin form but don't actually
 * render anywhere" (UAT remediation round 2) - the upload pipeline was
 * real, but nothing was fetching the result with auth headers.
 */
export function AuthenticatedImage({
  src,
  alt,
  className,
  fallback,
}: {
  src: string;
  alt: string;
  className?: string;
  fallback?: React.ReactNode;
}) {
  const { headers } = useAuthContext();
  const local = isLocallyStoredUrl(src);
  const [objectUrl, setObjectUrl] = useState<string | null>(null);
  const [status, setStatus] = useState<"loading" | "loaded" | "error">(local ? "loading" : "loaded");

  useEffect(() => {
    if (!local) {
      setStatus("loaded");
      setObjectUrl(null);
      return;
    }
    if (!headers) {
      // Session not ready yet (or expired) - show a loading state rather
      // than a broken image; a real 401 once headers ARE present is
      // handled below and surfaces as the error state.
      setStatus("loading");
      return;
    }

    let cancelled = false;
    let createdUrl: string | null = null;
    setStatus("loading");

    fetch(`${config.apiBaseUrl}${src}`, { headers })
      .then((res) => {
        if (!res.ok) throw new Error(`image request failed: ${res.status}`);
        return res.blob();
      })
      .then((blob) => {
        if (cancelled) return;
        createdUrl = URL.createObjectURL(blob);
        setObjectUrl(createdUrl);
        setStatus("loaded");
      })
      .catch(() => {
        if (!cancelled) setStatus("error");
      });

    return () => {
      cancelled = true;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [src, local, headers ? JSON.stringify(headers) : null]);

  if (status === "error") {
    if (fallback !== undefined) return <>{fallback}</>;
    return (
      <div
        className={`flex items-center justify-center ${className ?? ""}`}
        style={{ background: "var(--dt-surface-100)", color: "var(--dt-text-muted)" }}
        role="img"
        aria-label={`${alt || "Image"} unavailable`}
      >
        <span className="text-lg">🛍️</span>
      </div>
    );
  }

  if (status === "loading") {
    return (
      <div
        className={`animate-pulse ${className ?? ""}`}
        style={{ background: "var(--dt-surface-100)" }}
        aria-hidden="true"
      />
    );
  }

  const resolvedSrc = local ? (objectUrl ?? "") : src;
  if (!resolvedSrc) return null;

  // eslint-disable-next-line @next/next/no-img-element -- runtime blob/announcement URL, not a static asset
  return <img src={resolvedSrc} alt={alt} className={className} />;
}
