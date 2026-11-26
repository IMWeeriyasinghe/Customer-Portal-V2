"use client";

type InlineLoaderProps = {
  label?: string;
  size?: "xs" | "sm" | "md";
  className?: string;
  /** Keeps the text available to assistive technology without displaying it. */
  visuallyHiddenLabel?: boolean;
  /**
   * "default" - the standard brand activity indicator (a foreground mutation).
   * "quiet" - a softer, muted variant for background confirmation ("Refreshing
   * access…") that should read as secondary to any concurrent mutation loader.
   */
  tone?: "default" | "quiet";
};

const SIZE = {
  xs: "h-3.5 w-3.5 border-2",
  sm: "h-4 w-4 border-2",
  md: "h-5 w-5 border-[3px]",
} as const;

/**
 * Shared, dependency-free Dijital Team activity indicator.
 * It is indeterminate because request progress is not measurable. The visual
 * stops moving for reduced-motion users while the accessible status remains
 * (`role="status"` + `aria-live="polite"`, plus the reduced-motion rule on
 * `.dt-inline-loader` in globals.css).
 */
export function InlineLoader({
  label = "Loading…",
  size = "sm",
  className = "",
  visuallyHiddenLabel = false,
  tone = "default",
}: InlineLoaderProps) {
  const quiet = tone === "quiet";
  return (
    <span
      role="status"
      aria-live="polite"
      aria-label={visuallyHiddenLabel ? label : undefined}
      className={`inline-flex min-w-0 items-center gap-2 text-xs ${quiet ? "font-normal" : "font-medium"} ${className}`}
      style={{ color: quiet ? "var(--dt-text-muted)" : "var(--dt-text-secondary)" }}
    >
      <span
        aria-hidden="true"
        className={`${SIZE[size]} dt-inline-loader shrink-0 rounded-full ${quiet ? "opacity-60" : ""}`}
      />
      <span className={visuallyHiddenLabel ? "sr-only" : "truncate"}>{label}</span>
    </span>
  );
}
