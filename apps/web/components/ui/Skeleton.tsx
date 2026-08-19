"use client";

export function SkeletonBlock({ className = "" }: { className?: string }) {
  return <div className={`dt-skeleton ${className}`} />;
}

/** Skeleton rows matching the real staff table's shape, shown while data loads instead of an abrupt blank/plain-text state. */
export function SkeletonTableRows({ columns, rows = 6 }: { columns: number; rows?: number }) {
  return (
    <>
      {Array.from({ length: rows }).map((_, r) => (
        <tr key={r} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
          {Array.from({ length: columns }).map((_, c) => (
            <td key={c} className="px-4 py-3">
              <SkeletonBlock className="h-4 w-full max-w-[10rem]" />
            </td>
          ))}
        </tr>
      ))}
    </>
  );
}

export function SkeletonCard({ className = "" }: { className?: string }) {
  return (
    <div className={`dt-card p-4 ${className}`}>
      <SkeletonBlock className="h-4 w-1/3" />
      <SkeletonBlock className="mt-3 h-7 w-1/2" />
      <SkeletonBlock className="mt-2 h-3 w-2/3" />
    </div>
  );
}
