"use client";

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMe } from "@/lib/MeContext";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";
import { resolveEligibleDocSections } from "@/lib/docs/filter";
import type { TourCategory } from "@/lib/tours/types";

const CATEGORY_ORDER: readonly TourCategory[] = ["getting-started", "whats-new", "team-access", "leave", "management"];
const CATEGORY_LABEL: Record<TourCategory, string> = {
  "getting-started": "Getting Started",
  "whats-new": "What's New",
  "team-access": "Team / Access",
  leave: "Leave",
  management: "Management",
};

/**
 * Role/permission-aware HTML user manual (Phase 1 uplift). One structured
 * data source (lib/docs/sections/*) filtered at runtime via the exact
 * same /me-derived predicate the tour framework uses
 * (resolveEligibleDocSections -> evaluateTourApplicability) - never a
 * second, independently-maintained access rule. Presentation only: a
 * hidden section here is never what actually gates the underlying
 * feature, the real API permission check is.
 */
export function HelpManual() {
  const { me } = useMe();
  const searchParams = useSearchParams();
  const deepLinkSection = searchParams.get("section");
  const [query, setQuery] = useState("");

  const eligible = useMemo(() => resolveEligibleDocSections(me, ALL_DOC_SECTIONS), [me]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return eligible;
    return eligible.filter(
      (s) => s.title.toLowerCase().includes(q) || s.content.some((p) => p.toLowerCase().includes(q)),
    );
  }, [eligible, query]);

  const grouped = useMemo(() => {
    const byCategory = new Map<TourCategory, typeof filtered>();
    for (const section of filtered) {
      const list = byCategory.get(section.category) ?? [];
      list.push(section);
      byCategory.set(section.category, list);
    }
    return CATEGORY_ORDER.filter((c) => (byCategory.get(c) ?? []).length > 0).map((c) => ({
      category: c,
      sections: byCategory.get(c) ?? [],
    }));
  }, [filtered]);

  useEffect(() => {
    if (!deepLinkSection) return;
    document.getElementById(`help-section-${deepLinkSection}`)?.scrollIntoView({ block: "start" });
  }, [deepLinkSection, grouped]);

  return (
    <div className="mx-auto max-w-4xl px-4 py-8">
      <h1 className="text-2xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        User Guide
      </h1>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Documentation for the features you have access to. Sections you can&apos;t use today aren&apos;t shown here.
      </p>

      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search the user guide…"
        aria-label="Search the user guide"
        className="mt-4 w-full max-w-sm dt-control"
      />

      {grouped.length === 0 ? (
        <p className="mt-6 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          No matching sections.
        </p>
      ) : (
        <div className="mt-6 space-y-8">
          {grouped.map(({ category, sections }) => (
            <section key={category} aria-labelledby={`help-cat-${category}`}>
              <h2 id={`help-cat-${category}`} className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                {CATEGORY_LABEL[category]}
              </h2>
              <div className="mt-3 space-y-4">
                {sections.map((s) => (
                  <article
                    key={s.id}
                    id={`help-section-${s.id}`}
                    className="dt-card scroll-mt-20 p-4"
                    style={
                      deepLinkSection === s.id
                        ? { borderColor: "var(--dt-brand-orange)", boxShadow: "var(--dt-shadow-focus-brand)" }
                        : undefined
                    }
                  >
                    <h3 className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                      {s.title}
                    </h3>
                    {s.content.map((paragraph, i) => (
                      <p key={i} className="mt-2 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
                        {paragraph}
                      </p>
                    ))}
                    {s.image && (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={s.image.src} alt={s.image.alt} className="mt-3 rounded-md border" style={{ borderColor: "var(--dt-border-base)" }} />
                    )}
                  </article>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
