"use client";

import { useState } from "react";
import type { DocSection } from "@/lib/docs/types";

/**
 * Shared doc-section renderer - used by both the full User Guide page
 * and the in-tour Learn More drawer, so the two never drift into two
 * different presentations of the same content.
 */
export function DocSectionCard({
  section,
  highlighted,
  byId,
  onRelatedClick,
  compact,
}: {
  section: DocSection;
  highlighted?: boolean;
  byId: Map<string, DocSection>;
  /** When set, a "Related" link calls this instead of jumping to an anchor - used by the drawer, which has no in-page anchors. */
  onRelatedClick?: (id: string) => void;
  /** Slightly tighter spacing/no outer card chrome - used inside the drawer, which already has its own container. */
  compact?: boolean;
}) {
  const [enlargedSrc, setEnlargedSrc] = useState<string | null>(null);

  return (
    <article
      id={compact ? undefined : `help-section-${section.id}`}
      className={compact ? "scroll-mt-24" : "dt-card scroll-mt-24 p-5"}
      style={highlighted ? { borderColor: "var(--dt-brand-orange)", boxShadow: "var(--dt-shadow-focus-brand)" } : undefined}
    >
      {!compact && (
        <>
          <h3 className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {section.title}
          </h3>
          <p className="mt-0.5 text-sm font-medium" style={{ color: "var(--dt-text-muted)" }}>
            {section.summary}
          </p>
        </>
      )}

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
          {section.images.map((img, i) => {
            const { src } = img;
            if (!src) {
              return (
                <p
                  key={i}
                  className="rounded-md border border-dashed p-3 text-sm"
                  style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
                >
                  <span className="font-semibold">{img.caption ?? img.alt}</span>: this screenshot is temporarily
                  unavailable. The written guidance still applies.
                </p>
              );
            }
            return (
            <figure key={i}>
              <button
                type="button"
                onClick={() => setEnlargedSrc(src)}
                aria-label={`Enlarge screenshot: ${img.alt}`}
                className="block w-full cursor-zoom-in rounded-md border p-0 focus-visible:outline-2"
                style={{ borderColor: "var(--dt-border-base)" }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={src} alt={img.alt} className="w-full rounded-md" loading="lazy" />
              </button>
              {img.caption && (
                <figcaption className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                  {img.caption}
                </figcaption>
              )}
            </figure>
            );
          })}
        </div>
      )}

      {section.relatedSectionIds && section.relatedSectionIds.length > 0 && (
        <div className="mt-4 flex flex-wrap items-center gap-2 border-t pt-3" style={{ borderColor: "var(--dt-border-base)" }}>
          <span className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
            Related
          </span>
          {section.relatedSectionIds
            .filter((id) => byId.has(id))
            .map((id) =>
              onRelatedClick ? (
                <button
                  key={id}
                  type="button"
                  onClick={() => onRelatedClick(id)}
                  className="text-xs font-medium underline"
                  style={{ color: "var(--dt-brand-orange)" }}
                >
                  {byId.get(id)?.title}
                </button>
              ) : (
                <a key={id} href={`#help-section-${id}`} className="text-xs font-medium underline" style={{ color: "var(--dt-brand-orange)" }}>
                  {byId.get(id)?.title}
                </a>
              ),
            )}
        </div>
      )}

      {enlargedSrc && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Enlarged screenshot"
          className="fixed inset-0 z-[var(--dt-z-tour)] flex items-center justify-center p-6"
          style={{ background: "rgba(15, 23, 42, 0.75)" }}
          onClick={() => setEnlargedSrc(null)}
        >
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={enlargedSrc} alt="" className="max-h-full max-w-full rounded-lg shadow-2xl" />
          <button
            type="button"
            onClick={() => setEnlargedSrc(null)}
            aria-label="Close enlarged screenshot"
            className="absolute right-6 top-6 rounded-full bg-white/90 px-3 py-1.5 text-sm font-semibold"
          >
            Close
          </button>
        </div>
      )}
    </article>
  );
}
