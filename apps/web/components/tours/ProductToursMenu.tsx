"use client";

import { useMemo } from "react";
import { useRouter } from "next/navigation";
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

/**
 * Guided Tours, grouped by category, plus a link to the Help Centre (which
 * now lists every article itself). Replaying never regresses a completed or
 * skipped tour's stored status. Empty categories are omitted.
 */
export function ProductToursPanel({ onClose }: { onClose: () => void }) {
  const { eligibleTours, replay } = useTourRuntime();
  const router = useRouter();

  const grouped = useMemo(() => {
    const toursByCategory = new Map<TourCategory, TourDefinition[]>();
    for (const tour of eligibleTours) {
      const list = toursByCategory.get(tour.category) ?? [];
      list.push(tour);
      toursByCategory.set(tour.category, list);
    }
    return CATEGORY_ORDER.filter((c) => toursByCategory.has(c)).map((c) => ({
      category: c,
      tours: toursByCategory.get(c) ?? [],
    }));
  }, [eligibleTours]);

  return (
    <div role="menu" aria-label="Product Tours and Help" className="max-h-96 overflow-y-auto py-1">
      <button
        type="button"
        role="menuitem"
        onClick={() => {
          router.push("/help");
          onClose();
        }}
        className="flex w-full items-center gap-1.5 px-3 py-2 text-left text-sm font-medium hover:bg-[var(--dt-surface-50)]"
        style={{ color: "var(--dt-brand-orange)" }}
      >
        Open full User Guide
      </button>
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
              className="flex w-full items-center gap-1.5 px-3 py-2 text-left text-sm hover:bg-[var(--dt-surface-50)]"
              style={{ color: "var(--dt-text-secondary)" }}
            >
              <span aria-hidden="true" style={{ color: "var(--dt-brand-orange)" }}>▶</span> {t.title}
            </button>
          ))}
        </div>
      ))}
    </div>
  );
}
