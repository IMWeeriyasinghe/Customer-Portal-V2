"use client";

import { useEffect, useState } from "react";

/**
 * Circular initials avatar - the legacy portal never had a photo asset
 * either (see docs/qa/CORE_UI_DATA_ISSUES.md #2), so this is initials-first
 * by design, with a real <img> swapped in only if photoUrl loads.
 */
/*
 * Deterministic initials tints, drawn from the official Dijital Team
 * palette (Brand Guidelines §3.0): Outrageous Orange, Vibrant Red, Fun
 * Green, Happy Orange and Stout. Each is a light wash of the brand colour
 * with a hand-darkened text tone so the initials clear 4.5:1 on their own
 * background rather than being the brand hue at full strength (which is
 * only ~3:1 on white at this text size).
 *
 * Used only when the caller passes `colorKey` - existing callers
 * (Assigned Team via EmployeeAvatar) keep the single --dt-avatar-* tint
 * they already ship, so this adds variety exactly where a list of
 * different people benefits from it without restyling anything else.
 */
const AVATAR_TINTS = [
  { bg: "rgba(241, 89, 42, 0.12)", fg: "#9c360f", border: "rgba(241, 89, 42, 0.35)" },
  { bg: "rgba(191, 30, 46, 0.12)", fg: "#8f1622", border: "rgba(191, 30, 46, 0.35)" },
  { bg: "rgba(5, 104, 57, 0.12)", fg: "#04512c", border: "rgba(5, 104, 57, 0.35)" },
  { bg: "rgba(252, 176, 64, 0.20)", fg: "#7d5205", border: "rgba(252, 176, 64, 0.50)" },
  { bg: "rgba(15, 11, 10, 0.08)", fg: "#2b2422", border: "rgba(15, 11, 10, 0.25)" },
] as const;

/** Stable FNV-1a-ish hash so the same person always gets the same tint. */
function tintFor(key: string): (typeof AVATAR_TINTS)[number] {
  let h = 0;
  for (let i = 0; i < key.length; i++) h = (h * 31 + key.charCodeAt(i)) >>> 0;
  return AVATAR_TINTS[h % AVATAR_TINTS.length];
}

export function Avatar({
  name,
  photoUrl,
  size = "md",
  colorKey,
}: {
  name: string;
  photoUrl?: string | null;
  size?: "sm" | "md" | "lg" | "xl";
  /**
   * When set, picks a deterministic tint from the brand palette based on
   * this value (use something stable and unique per person, e.g. their
   * email). Omit to keep the single shared --dt-avatar-* tint.
   */
  colorKey?: string;
}) {
  const initials = getInitials(name);
  // A photo that 404s/errors must fall back to initials, not leave a
  // broken-image glyph - so failure is tracked in state and re-renders as
  // the initials branch rather than just hiding the <img>.
  const [imgFailed, setImgFailed] = useState(false);
  const showPhoto = Boolean(photoUrl) && !imgFailed;

  useEffect(() => {
    setImgFailed(false);
  }, [photoUrl]);

  const dims =
    size === "xl"
      ? "h-20 w-20 text-xl"
      : size === "lg"
        ? "h-16 w-16 text-lg"
        : size === "sm"
          ? "h-8 w-8 text-xs"
          : "h-11 w-11 text-sm";

  const tint = colorKey ? tintFor(colorKey) : null;

  return (
    <span
      className={`inline-flex ${dims} shrink-0 items-center justify-center rounded-full border font-semibold`}
      style={{
        borderColor: tint ? tint.border : "var(--dt-avatar-border)",
        background: showPhoto ? "transparent" : tint ? tint.bg : "var(--dt-avatar-bg)",
        color: tint ? tint.fg : "var(--dt-avatar-text)",
      }}
      aria-hidden="true"
    >
      {showPhoto ? (
        // eslint-disable-next-line @next/next/no-img-element -- avatar source is a runtime API value, not a static asset
        <img
          src={photoUrl!}
          alt=""
          className="h-full w-full rounded-full object-cover"
          onError={() => setImgFailed(true)}
        />
      ) : (
        initials
      )}
    </span>
  );
}

function getInitials(name: string): string {
  // Bracketed labels (e.g. "[Synthetic] Blake Example") are not part of the name.
  const parts = name
    .replace(/\[[^\]]*\]/g, " ")
    .trim()
    .split(/\s+/)
    .filter((p) => /^[\p{L}\p{N}]/u.test(p));
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}
