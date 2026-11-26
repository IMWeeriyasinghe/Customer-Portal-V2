"use client";

import { SkeletonBlock } from "../ui/Skeleton";

export type LoadStage = {
  id: string;
  label: string;
  /** True once this stage's real work has settled successfully. */
  done: boolean;
  /** True if this stage's request failed - the loader stops at this stage. */
  failed?: boolean;
};

/**
 * Dijital Team-branded Management loading screen with a REAL progress
 * percentage:
 *
 *   progress = (# stages settled successfully) / (# required stages) × 100
 *
 * Every percentage change corresponds to a genuinely completed request -
 * never a timer, an animation, or elapsed time. If a stage fails the bar
 * stops at the last completed stage and a Retry is shown (never 100%).
 *
 * Route- and tab-level callers pass their own stage list. The page shell
 * (heading + skeletons) stays visible around it.
 */
export function ManagementLoader({
  stages,
  onRetry,
  takingLong,
  compact = false,
}: {
  stages: LoadStage[];
  onRetry?: () => void;
  takingLong?: boolean;
  compact?: boolean;
}) {
  const total = stages.length || 1;
  const completed = stages.filter((s) => s.done).length;
  const failedStage = stages.find((s) => s.failed);
  const currentStage = failedStage ?? stages.find((s) => !s.done) ?? stages[stages.length - 1];
  const pct = Math.round((completed / total) * 100);

  return (
    <div
      className={compact ? "py-3" : "py-8"}
      role="status"
      aria-live="polite"
      aria-busy={!failedStage && completed < total}
    >
      <div className="mx-auto max-w-md">
        {!compact && (
          <div className="mb-4 flex items-center gap-2">
            <span
              aria-hidden
              className="inline-block h-6 w-6 rounded-md"
              style={{ background: "var(--dt-gradient-brand, linear-gradient(135deg,#f1592a,#fcb040))" }}
            />
            <span className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
              Dijital&nbsp;Team · Management
            </span>
          </div>
        )}

        <div className="flex items-center justify-between text-xs" style={{ color: "var(--dt-text-secondary)" }}>
          <span>{failedStage ? `Failed: ${failedStage.label}` : currentStage?.label}</span>
          <span aria-hidden className="font-mono tabular-nums">{pct}%</span>
        </div>
        <div
          className="mt-1 h-2 w-full overflow-hidden rounded-full"
          style={{ background: "var(--dt-surface-100, #eee)" }}
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`Loading ${pct}%`}
        >
          <div
            className="h-full rounded-full transition-[width] duration-300 motion-reduce:transition-none"
            style={{
              width: `${pct}%`,
              background: failedStage
                ? "var(--dt-brand-red, #bf1e2e)"
                : "var(--dt-gradient-brand, linear-gradient(90deg,#f1592a,#fcb040,#bf1e2e))",
            }}
          />
        </div>

        <ol className="mt-3 space-y-1 text-xs">
          {stages.map((s) => (
            <li key={s.id} className="flex items-center gap-2" style={{ color: "var(--dt-text-secondary)" }}>
              <span aria-hidden>
                {s.failed ? "✕" : s.done ? "✓" : "…"}
              </span>
              <span className={s.done ? "line-through opacity-70" : ""}>{s.label}</span>
            </li>
          ))}
        </ol>

        {(takingLong || failedStage) && (
          <div className="mt-3 rounded-lg border px-3 py-2 text-xs" style={{ borderColor: "var(--dt-border-base)" }}>
            <p style={{ color: "var(--dt-text-secondary)" }}>
              {failedStage
                ? "A step could not complete."
                : "This is taking longer than expected."}
            </p>
            {onRetry && (
              <button type="button" onClick={onRetry} className="mt-1 underline" style={{ color: "var(--dt-brand-orange, #f1592a)" }}>
                Retry
              </button>
            )}
          </div>
        )}

        {!compact && (
          <div className="mt-5 space-y-2" aria-hidden>
            <SkeletonBlock className="h-9" />
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <SkeletonBlock className="h-20" />
              <SkeletonBlock className="h-20" />
              <SkeletonBlock className="h-20" />
              <SkeletonBlock className="h-20" />
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
