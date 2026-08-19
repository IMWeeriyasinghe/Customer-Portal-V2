"use client";

import { useAuthContext } from "@/lib/AuthContext";
import { config } from "@/lib/config";
import { useAuthenticatedImage } from "@/lib/useAuthenticatedImage";
import { Avatar } from "./Avatar";

/**
 * Avatar backed by the real employee photo when one exists (docs/
 * CORE_UI_PARITY.md "Assigned Team" photo investigation - legacy shows
 * real BambooHR photos, not initials-only). Fetches GET /staff/{id}/photo
 * with auth headers (see lib/useAuthenticatedImage) and falls back to
 * initials on any failure, exactly like legacy's onerror/onload pattern.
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
  const photoUrl = useAuthenticatedImage(
    hasPhoto ? `${config.apiBaseUrl}/api/v1/staff/${employeeId}/photo` : null,
    headers
  );
  return <Avatar name={name} photoUrl={photoUrl} size={size} />;
}
