"use client";

import { useMemo } from "react";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import type { TourCategory, TourDefinition } from "@/lib/tours/types";

const CATEGORY_ORDER: readonly TourCategory[] = ["getting-started", "whats-new", "team-access", "leave", "management"];
const CATEGORY_LABEL: Record<TourCategory, string> = {
  "getting-started": "Getting Started",
  "whats-new": "What's New",
  "team-access": "Team / Access",
  leave: "Leave",
  management: "Management",
};

/** The small lit dot shown on the "Product Tours" trigger in UserMenu. */
export function ProductToursBadgeDot() {
  const { hasBadge } = useTourRuntime();
  if (!hasBadge) return null;
  return (
    <span
      aria-hidden="true"
      className="ml-auto inline-block h-2 w-2 rounded-full"
      style={{ background: "var(--dt-danger, #dc2626)" }}
    />
  );
}

/**
 * Grouped, permanently-available tour library - rendered inside
 * UserMenu's dropdown. Every eligible tour stays listed here forever,
 * regardless of completed/skipped auto-offer status (§7a: "automatic
 * prompting is temporary, help availability is permanent").
 */
export function ProductToursPanel({ onClose }: { onClose: () => void }) {
  const { eligibleTours, replay } = useTourRuntime();

  const grouped = useMemo(() => {
    const byCategory = new Map<TourCategory, TourDefinition[]>();
    for (const tour of eligibleTours) {
      const list = byCategory.get(tour.category) ?? [];
      list.push(tour);
      byCategory.set(tour.category, list);
    }
    return CATEGORY_ORDER.filter((c) => (byCategory.get(c) ?? []).length > 0).map((c) => ({
      category: c,
      tours: byCategory.get(c) ?? [],
    }));
  }, [eligibleTours]);

  if (grouped.length === 0) {
    return (
      <div className="px-3 py-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        No tours available right now.
      </div>
    );
  }

  return (
    <div role="menu" aria-label="Product Tours" className="max-h-80 overflow-y-auto py-1">
      {grouped.map(({ category, tours }) => (
        <div key={category}>
          <p className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
            {CATEGORY_LABEL[category]}
          </p>
          {tours.map((t) => (
            <button
              key={t.tour_id}
              type="button"
              role="menuitem"
              onClick={() => {
                replay(t.tour_id);
                onClose();
              }}
              className="flex w-full items-center px-3 py-2 text-left text-sm hover:bg-[var(--dt-surface-50)]"
              style={{ color: "var(--dt-text-secondary)" }}
            >
              {t.title}
            </button>
          ))}
        </div>
      ))}
    </div>
  );
}
