"use client";

import { useAuthContext } from "@/lib/AuthContext";
import { config } from "@/lib/config";
import { useAuthenticatedImage } from "@/lib/useAuthenticatedImage";
import { useInView } from "@/lib/useInView";
import { Avatar } from "./Avatar";

/**
 * Avatar backed by the real employee photo when one exists (docs/
 * CORE_UI_PARITY.md "Assigned Team" photo investigation - legacy shows
 * real BambooHR photos, not initials-only). Fetches GET /staff/{id}/photo
 * with auth headers (see lib/useAuthenticatedImage) and falls back to
 * initials on any failure, exactly like legacy's onerror/onload pattern.
 *
 * The fetch is deferred until the avatar actually scrolls into view
 * (see lib/useInView) - a full page of rows otherwise fires every photo
 * request simultaneously the instant data loads, which live evidence
 * showed contributing to Azure SQL connection-pool pressure (see
 * app/services/sync/db_retry.py's 08001 entry on the API side).
 */
export function EmployeeAvatar({
  employeeId,
  hasPhoto,
  name,
  size = "md",
}: {
  employeeId: string;
  hasPhoto: boolean;
  name: string;
  size?: "sm" | "md" | "lg" | "xl";
}) {
  const { headers } = useAuthContext();
  const [ref, inView] = useInView<HTMLSpanElement>();
  const photoUrl = useAuthenticatedImage(
    hasPhoto && inView ? `${config.apiBaseUrl}/api/v1/staff/${employeeId}/photo` : null,
    headers
  );
  return (
    <span ref={ref} className="inline-flex">
      <Avatar name={name} photoUrl={photoUrl} size={size} />
    </span>
  );
}
