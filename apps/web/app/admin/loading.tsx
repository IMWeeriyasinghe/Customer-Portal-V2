/**
 * Route-level loading UI for /admin (Management). Shown by Next.js during
 * navigation, before AdminView hydrates - so the transition into
 * Management never flashes a blank page. Mirrors AdminView's first-load
 * skeleton shape (hero + tablist + Overview-style grid). Static markup, no
 * client JS; `.dt-skeleton` (globals.css) suppresses its shimmer under
 * prefers-reduced-motion.
 */
function Bar({ className = "" }: { className?: string }) {
  return <div className={`dt-skeleton ${className}`} />;
}

export default function AdminLoading() {
  return (
    <div className="mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8" aria-hidden="true">
      <Bar className="h-3 w-40" />
      <Bar className="mt-2 h-7 w-56" />
      <div
        className="mt-4 flex flex-wrap gap-2 border-b pb-3"
        style={{ borderColor: "var(--dt-border-base)" }}
      >
        {Array.from({ length: 7 }).map((_, i) => (
          <Bar key={i} className="h-8 w-28 rounded-full" />
        ))}
      </div>
      <Bar className="mt-5 h-16 w-full rounded-lg" />
      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="dt-card p-4">
            <Bar className="h-3 w-20" />
            <Bar className="mt-3 h-7 w-16" />
          </div>
        ))}
      </div>
      <span className="sr-only" role="status" aria-live="polite">
        Loading the Management console…
      </span>
    </div>
  );
}
