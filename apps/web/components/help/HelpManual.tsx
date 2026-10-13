"use client";

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { useMe } from "@/lib/MeContext";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";
import { resolveEligibleDocSections } from "@/lib/docs/filter";
import { matchesDocSearch } from "@/lib/docs/search";
import type { DocSection } from "@/lib/docs/types";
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
 * Role/permission-aware HTML user guide (Phase 1 uplift, round 2: a real
 * feature-oriented help centre, not a thin text companion). One
 * structured data source (lib/docs/sections/*) filtered at runtime via
 * the exact same /me-derived predicate the tour framework uses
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
  const [activeSectionId, setActiveSectionId] = useState<string | null>(deepLinkSection);

  const eligible = useMemo(() => resolveEligibleDocSections(me, ALL_DOC_SECTIONS), [me]);

  const filtered = useMemo(() => eligible.filter((s) => matchesDocSearch(s, query)), [eligible, query]);

  const grouped = useMemo(() => {
    const byCategory = new Map<TourCategory, DocSection[]>();
    for (const section of filtered) {
      const list = byCategory.get(section.category) ?? [];
      list.push(section);
      byCategory.set(section.category, list);
    }
    for (const list of byCategory.values()) list.sort((a, b) => a.sortOrder - b.sortOrder);
    return CATEGORY_ORDER.filter((c) => (byCategory.get(c) ?? []).length > 0).map((c) => ({
      category: c,
      sections: byCategory.get(c) ?? [],
    }));
  }, [filtered]);

  useEffect(() => {
    if (!deepLinkSection) return;
    document.getElementById(`help-section-${deepLinkSection}`)?.scrollIntoView({ block: "start" });
    setActiveSectionId(deepLinkSection);
  }, [deepLinkSection, grouped]);

  const byId = useMemo(() => new Map(eligible.map((s) => [s.id, s])), [eligible]);
  const activeSection = activeSectionId ? byId.get(activeSectionId) : undefined;

  return (
    <div className="mx-auto flex max-w-6xl gap-8 px-4 py-8">
      <aside className="hidden w-64 shrink-0 lg:block">
        <h1 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          User Guide
        </h1>
        <input
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search the user guide…"
          aria-label="Search the user guide"
          className="mt-3 w-full dt-control"
        />
        <nav aria-label="User Guide sections" className="mt-4 max-h-[70vh] overflow-y-auto">
          {grouped.map(({ category, sections }) => (
            <div key={category} className="mb-4">
              <p className="px-1 pb-1 text-[11px] font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                {CATEGORY_LABEL[category]}
              </p>
              {sections.map((s) => (
                <a
                  key={s.id}
                  href={`#help-section-${s.id}`}
                  onClick={() => setActiveSectionId(s.id)}
                  className="block rounded-md px-2 py-1.5 text-sm hover:bg-[var(--dt-surface-50)]"
                  style={{
                    color: activeSectionId === s.id ? "var(--dt-brand-orange)" : "var(--dt-text-secondary)",
                    fontWeight: activeSectionId === s.id ? 600 : 400,
                  }}
                >
                  {s.title}
                </a>
              ))}
            </div>
          ))}
        </nav>
      </aside>

      <div className="min-w-0 flex-1">
        <div className="lg:hidden">
          <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            User Guide
          </h1>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search the user guide…"
            aria-label="Search the user guide"
            className="mt-3 w-full dt-control"
          />
        </div>
        <p className="mt-2 hidden text-sm lg:block" style={{ color: "var(--dt-text-muted)" }}>
          Documentation for the features you have access to. Sections you don&apos;t have access to aren&apos;t shown here.
        </p>

        {activeSection && (
          <p className="mt-4 text-xs" style={{ color: "var(--dt-text-muted)" }}>
            {CATEGORY_LABEL[activeSection.category]} <span aria-hidden="true">›</span> {activeSection.title}
          </p>
        )}

        {grouped.length === 0 ? (
          <p className="mt-6 text-sm" style={{ color: "var(--dt-text-muted)" }}>
            No matching sections.
          </p>
        ) : (
          <div className="mt-4 space-y-10">
            {grouped.map(({ category, sections }) => (
              <section key={category} aria-labelledby={`help-cat-${category}`}>
                <h2 id={`help-cat-${category}`} className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                  {CATEGORY_LABEL[category]}
                </h2>
                <div className="mt-3 space-y-6">
                  {sections.map((s) => (
                    <DocSectionCard key={s.id} section={s} highlighted={deepLinkSection === s.id} byId={byId} />
                  ))}
                </div>
              </section>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function DocSectionCard({
  section,
  highlighted,
  byId,
}: {
  section: DocSection;
  highlighted: boolean;
  byId: Map<string, DocSection>;
}) {
  return (
    <article
      id={`help-section-${section.id}`}
      className="dt-card scroll-mt-24 p-5"
      style={highlighted ? { borderColor: "var(--dt-brand-orange)", boxShadow: "var(--dt-shadow-focus-brand)" } : undefined}
    >
      <h3 className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        {section.title}
      </h3>
      <p className="mt-0.5 text-sm font-medium" style={{ color: "var(--dt-text-muted)" }}>
        {section.summary}
      </p>

      {section.content.map((paragraph, i) => (
        <p key={i} className="mt-3 text-sm leading-relaxed" style={{ color: "var(--dt-text-secondary)" }}>
          {paragraph}
        </p>
      ))}

      {section.steps && section.steps.length > 0 && (
        <div className="mt-3">
          <h4 className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
            How to
          </h4>
          <ol className="mt-1.5 list-decimal space-y-1 pl-5 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            {section.steps.map((step, i) => (
              <li key={i}>{step}</li>
            ))}
          </ol>
        </div>
      )}

      {section.scenarios && section.scenarios.length > 0 && (
        <div className="mt-3">
          <h4 className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
            Common scenarios
          </h4>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            {section.scenarios.map((s, i) => (
              <li key={i}>{s}</li>
            ))}
          </ul>
        </div>
      )}

      {section.notes && section.notes.length > 0 && (
        <div className="mt-3 rounded-md border-l-4 p-3 text-sm" style={{ borderColor: "var(--dt-brand-orange-happy)", background: "var(--dt-surface-50)", color: "var(--dt-text-secondary)" }}>
          {section.notes.map((n, i) => (
            <p key={i} className={i > 0 ? "mt-1.5" : undefined}>
              {n}
            </p>
          ))}
        </div>
      )}

      {section.limitations && section.limitations.length > 0 && (
        <div className="mt-3">
          <h4 className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
            Limitations
          </h4>
          <ul className="mt-1.5 list-disc space-y-1 pl-5 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            {section.limitations.map((l, i) => (
              <li key={i}>{l}</li>
            ))}
          </ul>
        </div>
      )}

      {section.images && section.images.length > 0 && (
        <div className="mt-3 space-y-2">
          {section.images.map((img, i) => (
            <figure key={i}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={img.src} alt={img.alt} className="rounded-md border" style={{ borderColor: "var(--dt-border-base)" }} />
              {img.caption && (
                <figcaption className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                  {img.caption}
                </figcaption>
              )}
            </figure>
          ))}
        </div>
      )}

      {section.relatedSectionIds && section.relatedSectionIds.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t pt-3" style={{ borderColor: "var(--dt-border-base)" }}>
          <span className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
            Related
          </span>
          {section.relatedSectionIds
            .filter((id) => byId.has(id))
            .map((id) => (
              <a
                key={id}
                href={`#help-section-${id}`}
                className="text-xs font-medium underline"
                style={{ color: "var(--dt-brand-orange)" }}
              >
                {byId.get(id)?.title}
              </a>
            ))}
        </div>
      )}
    </article>
  );
}
