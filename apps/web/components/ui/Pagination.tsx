"use client";

/**
 * Numbered pager with ellipsis - legacy implemented this same windowed
 * algorithm 3 separate times (Assigned Staff window=7, Leave's two
 * tables window=5); consolidated into one component here
 * (docs/qa/CORE_UI_PARITY.md).
 */
export function Pagination({
  page,
  totalPages,
  onChange,
  windowSize = 7,
}: {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
  windowSize?: number;
}) {
  if (totalPages <= 1) return null;

  const buttons = buildPageButtons(page, totalPages, windowSize);

  return (
    <nav aria-label="Pagination" className="flex flex-wrap items-center gap-1">
      <button
        type="button"
        disabled={page <= 1}
        onClick={() => onChange(page - 1)}
        aria-label="Previous page"
        className="rounded-md border px-2.5 py-1 text-sm disabled:opacity-40"
        style={{ borderColor: "var(--dt-border-medium)" }}
      >
        ← Prev
      </button>

      {buttons.map((b, i) =>
        b === "…" ? (
          <span key={`ellipsis-${i}`} className="px-1.5 text-sm" style={{ color: "var(--dt-text-muted)" }} aria-hidden="true">
            …
          </span>
        ) : (
          <button
            key={b}
            type="button"
            onClick={() => onChange(b)}
            aria-current={b === page ? "page" : undefined}
            className="min-w-[2.25rem] rounded-md border px-2 py-1 text-sm font-medium"
            style={
              b === page
                ? {
                    background: "var(--dt-pill-active-bg)",
                    borderColor: "var(--dt-pill-active-border)",
                    color: "var(--dt-pill-active-text)",
                  }
                : { borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }
            }
          >
            {b}
          </button>
        )
      )}

      <button
        type="button"
        disabled={page >= totalPages}
        onClick={() => onChange(page + 1)}
        aria-label="Next page"
        className="rounded-md border px-2.5 py-1 text-sm disabled:opacity-40"
        style={{ borderColor: "var(--dt-border-medium)" }}
      >
        Next →
      </button>
    </nav>
  );
}

function buildPageButtons(page: number, totalPages: number, windowSize: number): (number | "…")[] {
  if (totalPages <= windowSize) {
    return Array.from({ length: totalPages }, (_, i) => i + 1);
  }

  const half = Math.floor(windowSize / 2);
  let start = Math.max(1, page - half);
  const end = Math.min(totalPages, start + windowSize - 1);
  start = Math.max(1, end - windowSize + 1);

  const buttons: (number | "…")[] = [];
  if (start > 1) {
    buttons.push(1);
    if (start > 2) buttons.push("…");
  }
  for (let p = start; p <= end; p++) buttons.push(p);
  if (end < totalPages) {
    if (end < totalPages - 1) buttons.push("…");
    buttons.push(totalPages);
  }
  return buttons;
}
