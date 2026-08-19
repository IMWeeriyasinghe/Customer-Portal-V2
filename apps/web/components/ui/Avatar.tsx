"use client";

/**
 * Circular initials avatar - the legacy portal never had a photo asset
 * either (see docs/CORE_UI_DATA_ISSUES.md #2), so this is initials-first
 * by design, with a real <img> swapped in only if photoUrl loads.
 */
export function Avatar({
  name,
  photoUrl,
  size = "md",
}: {
  name: string;
  photoUrl?: string | null;
  size?: "sm" | "md" | "lg" | "xl";
}) {
  const initials = getInitials(name);
  const dims =
    size === "xl"
      ? "h-20 w-20 text-xl"
      : size === "lg"
        ? "h-16 w-16 text-lg"
        : size === "sm"
          ? "h-8 w-8 text-xs"
          : "h-11 w-11 text-sm";

  return (
    <span
      className={`inline-flex ${dims} shrink-0 items-center justify-center rounded-full border font-semibold`}
      style={{
        borderColor: "var(--dt-avatar-border)",
        background: photoUrl ? "transparent" : "var(--dt-avatar-bg)",
        color: "var(--dt-avatar-text)",
      }}
      aria-hidden="true"
    >
      {photoUrl ? (
        // eslint-disable-next-line @next/next/no-img-element -- avatar source is a runtime API value, not a static asset
        <img
          src={photoUrl}
          alt=""
          className="h-full w-full rounded-full object-cover"
          onError={(e) => {
            e.currentTarget.style.display = "none";
          }}
        />
      ) : (
        initials
      )}
    </span>
  );
}

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "?";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}
