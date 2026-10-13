"use client";

import { useMemo } from "react";
import { useRouter } from "next/navigation";
import { useMe } from "@/lib/MeContext";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";
import { resolveEligibleDocSections } from "@/lib/docs/filter";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import type { TourCategory, TourDefinition } from "@/lib/tours/types";
import type { DocSection } from "@/lib/docs/types";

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
 * Grouped, permanently-available learning/help library - rendered inside
 * UserMenu's dropdown. Two resource kinds per category: Guided Tours
 * (replay, never regresses a completed/skipped tour's stored status) and
 * User Guide sections (navigate to /help?section=<id>). Every eligible
 * resource stays listed here forever regardless of a tour's auto-offer
 * status (§7a: "automatic prompting is temporary, help availability is
 * permanent") - and a category is omitted entirely rather than shown
 * empty, per the Phase 1.5 spec.
 */
export function ProductToursPanel({ onClose }: { onClose: () => void }) {
  const { eligibleTours, replay } = useTourRuntime();
  const { me } = useMe();
  const router = useRouter();
  const eligibleDocs = useMemo(() => resolveEligibleDocSections(me, ALL_DOC_SECTIONS), [me]);

  const grouped = useMemo(() => {
    const toursByCategory = new Map<TourCategory, TourDefinition[]>();
    for (const tour of eligibleTours) {
      const list = toursByCategory.get(tour.category) ?? [];
      list.push(tour);
      toursByCategory.set(tour.category, list);
    }
    const docsByCategory = new Map<TourCategory, DocSection[]>();
    for (const doc of eligibleDocs) {
      const list = docsByCategory.get(doc.category) ?? [];
      list.push(doc);
      docsByCategory.set(doc.category, list);
    }
    return CATEGORY_ORDER.filter(
      (c) => (toursByCategory.get(c) ?? []).length > 0 || (docsByCategory.get(c) ?? []).length > 0,
    ).map((c) => ({
      category: c,
      tours: toursByCategory.get(c) ?? [],
      docs: docsByCategory.get(c) ?? [],
    }));
  }, [eligibleTours, eligibleDocs]);

  function openDoc(sectionId: string) {
    router.push(`/help?section=${encodeURIComponent(sectionId)}`);
    onClose();
  }

  if (grouped.length === 0) {
    return (
      <div className="px-3 py-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        No tours or guides available right now.
      </div>
    );
  }

  return (
    <div role="menu" aria-label="Product Tours and Help" className="max-h-96 overflow-y-auto py-1">
      <button
        type="button"
        role="menuitem"
        onClick={() => openDoc("dashboard")}
        className="flex w-full items-center gap-1.5 px-3 py-2 text-left text-sm font-medium hover:bg-[var(--dt-surface-50)]"
        style={{ color: "var(--dt-brand-orange)" }}
      >
        Open full User Guide
      </button>
      {grouped.map(({ category, tours, docs }) => (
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
          {docs.map((d) => (
            <button
              key={d.id}
              type="button"
              role="menuitem"
              onClick={() => openDoc(d.id)}
              className="flex w-full items-center gap-1.5 px-3 py-2 text-left text-sm hover:bg-[var(--dt-surface-50)]"
              style={{ color: "var(--dt-text-secondary)" }}
            >
              <svg aria-hidden="true" viewBox="0 0 16 16" width="14" height="14" style={{ color: "var(--dt-brand-orange)", flexShrink: 0 }}>
                <path
                  fill="currentColor"
                  d="M3 1.5A1.5 1.5 0 0 1 4.5 0h4.379a1.5 1.5 0 0 1 1.06.44l2.622 2.621A1.5 1.5 0 0 1 13 4.121V14.5A1.5 1.5 0 0 1 11.5 16h-7A1.5 1.5 0 0 1 3 14.5zM5 9a.5.5 0 0 0 0 1h6a.5.5 0 0 0 0-1zm0 3a.5.5 0 0 0 0 1h4a.5.5 0 0 0 0-1z"
                />
              </svg>
              {d.title}
            </button>
          ))}
        </div>
      ))}
    </div>
  );
}
