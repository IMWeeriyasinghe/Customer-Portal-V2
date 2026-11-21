"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { WhatsNewFeature, WhatsNewRelease } from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";
import { resolveEligibleDocSections } from "@/lib/docs/filter";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import { formatReleaseDate, resolveFeatureActions, splitReleases } from "@/lib/whatsNew/actions";
import { ReadTracker } from "@/lib/whatsNew/readTracker";
import { useWhatsNew } from "@/lib/whatsNew/useWhatsNew";
import { EmptyState, ErrorState } from "../ui/EmptyState";
import { SkeletonCard } from "../ui/Skeleton";
import { WhatsNewIcon } from "./WhatsNewIcon";

// Existing portal button recipes (globals.css .dt-btn / .dt-btn-branded,
// admin/adminShared.tsx's outline) - no new button styles.
const PRIMARY_BTN = "dt-btn dt-btn-branded dt-btn-branded--strong text-sm";
const SECONDARY_BTN = "dt-btn border border-slate-300 bg-white text-sm text-slate-700";

const CATEGORY_LABEL: Record<string, string> = {
  "client-services": "Client Services",
  leave: "Leave",
  "team-access": "Team & Access",
  management: "Management",
  help: "Help",
};

/**
 * /whats-new - Chrome-style release announcements. Everything shown comes
 * from one server response that is already filtered to the viewer's
 * effective access, so the featured release, history, actions and "New"
 * pills always agree. Opening the page never marks anything read; a card
 * is acknowledged only once it has genuinely been on screen (ReadTracker),
 * or via "Mark all as read".
 */
export function WhatsNewView() {
  const { me } = useMe();
  const { data, error, loading, refetch, readOnly, unreadCount, acknowledge } = useWhatsNew();
  const { canLaunchTour } = useTourRuntime();
  const visibleDocIds = useMemo(() => new Set(resolveEligibleDocSections(me, ALL_DOC_SECTIONS).map((s) => s.id)), [me]);

  const [tracker] = useState(() => new ReadTracker());
  useEffect(() => {
    tracker.setHandler((ids) => void acknowledge(ids));
  }, [tracker, acknowledge]);
  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState !== "visible") {
        tracker.pageHidden();
        tracker.flush();
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pagehide", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pagehide", onVisibility);
      tracker.dispose();
    };
  }, [tracker]);

  const { featured, previous } = useMemo(() => splitReleases(data?.releases ?? []), [data]);

  const cardProps = { readOnly, canLaunchTour, visibleDocIds, tracker };

  return (
    <div className="mx-auto max-w-5xl px-4 py-8">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            What&apos;s New
          </h1>
          <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
            The latest improvements to the features you can use.
          </p>
        </div>
        {!readOnly && unreadCount > 0 && (
          <button type="button" onClick={() => void acknowledge("all")} className={SECONDARY_BTN}>
            Mark all as read
          </button>
        )}
      </header>

      {readOnly && (
        <p
          className="mt-4 rounded-md border px-3 py-2 text-sm"
          style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)", color: "var(--dt-text-secondary)" }}
        >
          You&apos;re viewing the updates available to the person you&apos;re viewing as. Nothing is marked as read.
        </p>
      )}

      <div className="mt-6">
        {loading && !data ? (
          <div className="space-y-4" aria-busy="true" aria-label="Loading updates">
            <SkeletonCard className="h-48" />
            <SkeletonCard className="h-24" />
          </div>
        ) : error && !data ? (
          <ErrorState message="We couldn't load the latest updates right now." onRetry={() => void refetch()} />
        ) : !featured ? (
          <EmptyState title="No updates to show yet" subtitle="New features for you will appear here when they're released." />
        ) : (
          <>
            <FeaturedRelease release={featured} {...cardProps} />
            {previous.length > 0 && (
              <section aria-labelledby="whats-new-previous" className="mt-10">
                <h2 id="whats-new-previous" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                  Previous releases
                </h2>
                <div className="mt-3 space-y-3">
                  {previous.map((r) => (
                    <PreviousRelease key={r.id} release={r} {...cardProps} />
                  ))}
                </div>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}

interface CardContext {
  readOnly: boolean;
  canLaunchTour: (tourId: string) => boolean;
  visibleDocIds: ReadonlySet<string>;
  tracker: ReadTracker;
}

function ReleaseMeta({ release }: { release: WhatsNewRelease }) {
  const date = formatReleaseDate(release.released_on);
  return (
    <p className="text-xs font-medium" style={{ color: "var(--dt-text-muted)" }}>
      Version {release.version}
      {date && (
        <>
          {" "}
          <span aria-hidden="true">·</span> {date}
        </>
      )}
    </p>
  );
}

function FeaturedRelease({ release, ...ctx }: { release: WhatsNewRelease } & CardContext) {
  return (
    <section
      aria-labelledby="whats-new-featured"
      data-testid="whats-new-featured"
      className="overflow-hidden rounded-2xl border"
      style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-white)", boxShadow: "var(--dt-shadow-card)" }}
    >
      <div className="h-1.5" style={{ background: "var(--dt-gradient-brand)" }} aria-hidden="true" />
      <div className="px-5 py-6 sm:px-8 sm:py-8">
        <p className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: "var(--dt-brand-orange)" }}>
          Latest release
        </p>
        <h2 id="whats-new-featured" className="mt-1 text-xl font-semibold sm:text-2xl" style={{ color: "var(--dt-text-primary)" }}>
          {release.title}
        </h2>
        <div className="mt-1">
          <ReleaseMeta release={release} />
        </div>
        {release.summary && (
          <p className="mt-3 max-w-2xl text-sm sm:text-base" style={{ color: "var(--dt-text-secondary)" }}>
            {release.summary}
          </p>
        )}
        <ul className="mt-6 grid gap-4 sm:grid-cols-2">
          {release.features.map((f) => (
            <li key={f.id}>
              <FeatureCard feature={f} prominent {...ctx} />
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function PreviousRelease({ release, ...ctx }: { release: WhatsNewRelease } & CardContext) {
  const unread = release.features.filter((f) => f.is_new).length;
  return (
    <details
      className="group rounded-xl border"
      style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-white)" }}
      open={unread > 0}
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 sm:px-5">
        <span className="min-w-0">
          <span className="block text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {release.title}
          </span>
          <ReleaseMeta release={release} />
        </span>
        <span className="flex shrink-0 items-center gap-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {unread > 0 && <NewPill />}
          {release.features.length} {release.features.length === 1 ? "update" : "updates"}
          <span aria-hidden="true" className="transition-transform group-open:rotate-90">
            ›
          </span>
        </span>
      </summary>
      <ul className="grid gap-3 border-t px-4 py-4 sm:grid-cols-2 sm:px-5" style={{ borderColor: "var(--dt-border-base)" }}>
        {release.features.map((f) => (
          <li key={f.id}>
            <FeatureCard feature={f} {...ctx} />
          </li>
        ))}
      </ul>
    </details>
  );
}

function NewPill() {
  return (
    <span
      className="rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide"
      style={{ background: "var(--dt-status-danger-bg)", color: "var(--dt-brand-orange)" }}
    >
      New
    </span>
  );
}

function FeatureCard({
  feature,
  prominent = false,
  readOnly,
  canLaunchTour,
  visibleDocIds,
  tracker,
}: { feature: WhatsNewFeature; prominent?: boolean } & CardContext) {
  const router = useRouter();
  const { replay } = useTourRuntime();
  const ref = useRef<HTMLDivElement>(null);
  const actions = resolveFeatureActions(feature, canLaunchTour, visibleDocIds);

  useEffect(() => {
    const el = ref.current;
    if (!el || !tracker || readOnly || !feature.is_new || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) tracker.observe(feature.id, e.isIntersecting ? e.intersectionRatio : 0);
      },
      { threshold: [0, 0.5, 1] },
    );
    io.observe(el);
    return () => {
      io.disconnect();
      tracker.observe(feature.id, 0);
    };
  }, [tracker, readOnly, feature.id, feature.is_new]);

  return (
    <div
      ref={ref}
      data-testid={`whats-new-feature-${feature.id}`}
      className={`flex h-full flex-col rounded-xl border p-4 ${prominent ? "sm:p-5" : ""}`}
      style={{ borderColor: feature.is_new ? "rgba(241, 89, 42, 0.35)" : "var(--dt-border-base)", background: "var(--dt-surface-50)" }}
    >
      <div className="flex items-start gap-3">
        <span
          className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-lg"
          style={{ background: "var(--dt-surface-white)", color: "var(--dt-brand-orange)", border: "1px solid var(--dt-border-base)" }}
        >
          <WhatsNewIcon name={feature.icon} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
              {CATEGORY_LABEL[feature.category] ?? feature.category}
            </span>
            {feature.is_new && <NewPill />}
          </div>
          <h3 className="mt-0.5 text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {feature.title}
          </h3>
          <p className="mt-1 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            {feature.description}
          </p>
        </div>
      </div>
      {(actions.showMeTourId || actions.openRoute || actions.learnMoreSectionId) && (
        <div className="mt-auto flex flex-wrap gap-2 pt-4">
          {actions.showMeTourId && (
            <button
              type="button"
              onClick={() => replay(actions.showMeTourId!)}
              className={PRIMARY_BTN}
            >
              Show me
            </button>
          )}
          {actions.openRoute && (
            <button type="button" onClick={() => router.push(actions.openRoute!)} className={PRIMARY_BTN}>
              Open
            </button>
          )}
          {actions.learnMoreSectionId && (
            <Link
              href={`/help?section=${encodeURIComponent(actions.learnMoreSectionId)}`}
              className={SECONDARY_BTN}
            >
              Learn more
            </Link>
          )}
        </div>
      )}
    </div>
  );
}
