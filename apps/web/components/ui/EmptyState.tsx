"use client";

/** Dashed-border text empty state - matches legacy's pattern (no illustration assets exist - docs/qa/CORE_UI_PARITY.md). */
export function EmptyState({ title, subtitle }: { title: string; subtitle?: string }) {
  return (
    <div
      className="rounded-lg border border-dashed p-8 text-center"
      style={{ borderColor: "var(--dt-border-base)" }}
    >
      <p className="text-sm font-medium" style={{ color: "var(--dt-text-secondary)" }}>
        {title}
      </p>
      {subtitle && (
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          {subtitle}
        </p>
      )}
    </div>
  );
}

/** API-failure state with a Retry action - legacy had no equivalent (no client-side fetch failures were possible), a deliberate improvement. */
export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
      <p>{message}</p>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-3 rounded-md border border-red-300 bg-white px-3 py-1.5 text-sm font-medium text-red-800 hover:bg-red-100"
        >
          Retry
        </button>
      )}
    </div>
  );
}
