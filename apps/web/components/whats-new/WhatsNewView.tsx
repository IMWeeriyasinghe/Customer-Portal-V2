"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { WhatsNewFeature, WhatsNewRelease } from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";
import { resolveEligibleDocSections } from "@/lib/docs/filter";
import { useTourRuntime } from "@/lib/tours/TourRuntimeContext";
import {
  CATEGORY_LABEL,
  type FeatureItem,
  formatReleaseDate,
  highlightSegments,
  newForYou,
  resolveFeatureActions,
  searchFeatures,
  splitReleases,
} from "@/lib/whatsNew/actions";
import { ReadTracker } from "@/lib/whatsNew/readTracker";
import { useWhatsNew } from "@/lib/whatsNew/useWhatsNew";
import { EmptyState, ErrorState } from "../ui/EmptyState";
import { SkeletonCard } from "../ui/Skeleton";
import { WhatsNewIcon } from "./WhatsNewIcon";

// Existing portal button recipes (globals.css .dt-btn / .dt-btn-branded,
// admin/adminShared.tsx's outline) - no new button styles.
const PRIMARY_BTN = "dt-btn dt-btn-branded dt-btn-branded--strong text-sm";
const SECONDARY_BTN = "dt-btn border border-slate-300 bg-white text-sm text-slate-700";

/**
 * /whats-new - Chrome-style release announcements. Everything shown comes
 * from one server response that is already filtered to the viewer's
 * effective access, so New for You, the featured release, history, search
 * results, actions and "New" pills always agree with the sidebar badge.
 *
 * Read state: opening the page never marks anything read; a card is
 * acknowledged only once it has genuinely been on screen (ReadTracker), or
 * via "Mark all as read". Search results never acknowledge anything.
 * New for You lists unread announcements first; a card shown there is not
 * repeated in the featured release or history below.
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

  const [query, setQuery] = useState("");
  const [debounced, setDebounced] = useState("");
  useEffect(() => {
    const t = setTimeout(() => setDebounced(query.trim()), 150);
    return () => clearTimeout(t);
  }, [query]);

  const releases = useMemo(() => data?.releases ?? [], [data]);
  const fresh = useMemo(() => newForYou(releases), [releases]);
  const freshIds = useMemo(() => new Set(fresh.map((i) => i.feature.id)), [fresh]);
  const { featured, previous } = useMemo(() => splitReleases(releases), [releases]);
  const results = useMemo(() => (debounced ? searchFeatures(releases, debounced) : []), [releases, debounced]);

  const cardProps = { readOnly, canLaunchTour, visibleDocIds, tracker };
  const searching = debounced.length > 0;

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

      <div role="search" className="relative mt-4">
        <label htmlFor="whats-new-search" className="sr-only">
          Search updates, features or releases
        </label>
        <span aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2" style={{ color: "var(--dt-text-muted)" }}>
          <WhatsNewIcon name="search" size={16} />
        </span>
        <input
          id="whats-new-search"
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") setQuery("");
          }}
          placeholder="Search updates, features or releases..."
          autoComplete="off"
          className="dt-control w-full [&::-webkit-search-cancel-button]:appearance-none"
          // Inline so it wins over .dt-control's own padding-inline: room for the icon and Clear.
          style={{ paddingLeft: "2.25rem", paddingRight: "4.5rem" }}
          aria-controls="whats-new-results"
        />
        {query && (
          <button
            type="button"
            onClick={() => setQuery("")}
            className="absolute right-2 top-1/2 -translate-y-1/2 rounded-md px-2 py-1 text-xs font-medium hover:bg-[var(--dt-surface-50)]"
            style={{ color: "var(--dt-text-secondary)" }}
          >
            Clear
          </button>
        )}
      </div>

      {readOnly && (
        <p
          className="mt-4 rounded-md border px-3 py-2 text-sm"
          style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)", color: "var(--dt-text-secondary)" }}
        >
          You&apos;re viewing the updates available to the person you&apos;re viewing as. Nothing is marked as read.
        </p>
      )}

      <div className="mt-6" id="whats-new-results">
        {loading && !data ? (
          <div className="space-y-4" aria-busy="true" aria-label="Loading updates">
            <SkeletonCard className="h-48" />
            <SkeletonCard className="h-24" />
          </div>
        ) : error && !data ? (
          <ErrorState message="We couldn't load the latest updates right now." onRetry={() => void refetch()} />
        ) : searching ? (
          <SearchResults query={debounced} results={results} {...cardProps} />
        ) : !featured ? (
          <EmptyState title="No updates to show yet" subtitle="New features for you will appear here when they're released." />
        ) : (
          <>
            {fresh.length > 0 && <NewForYou items={fresh} unread={unreadCount} {...cardProps} />}
            <div className={fresh.length > 0 ? "mt-10" : ""}>
              <FeaturedRelease release={featured} hiddenIds={freshIds} {...cardProps} />
            </div>
            {previous.length > 0 && (
              <section aria-labelledby="whats-new-previous" className="mt-10">
                <h2 id="whats-new-previous" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                  Previous releases
                </h2>
                <div className="mt-3 space-y-3">
                  {previous.map((r) => (
                    <PreviousRelease key={r.id} release={r} hiddenIds={freshIds} {...cardProps} />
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

function NewForYou({ items, unread, ...ctx }: { items: FeatureItem[]; unread: number } & CardContext) {
  return (
    <section
      aria-labelledby="whats-new-for-you"
      data-testid="whats-new-for-you"
      className="overflow-hidden rounded-2xl border"
      style={{ borderColor: "rgba(241, 89, 42, 0.35)", background: "var(--dt-surface-white)", boxShadow: "var(--dt-shadow-card)" }}
    >
      <div className="h-1.5" style={{ background: "var(--dt-gradient-brand)" }} aria-hidden="true" />
      <div className="px-5 py-6 sm:px-8 sm:py-7">
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="whats-new-for-you" className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            New for You
          </h2>
          {unread > 0 && (
            <span
              className="rounded-full px-2 py-0.5 text-xs font-semibold"
              style={{ background: "var(--dt-status-danger-bg)", color: "var(--dt-brand-orange)" }}
            >
              {unread} unread
            </span>
          )}
        </div>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Updates you haven&apos;t seen yet, newest first.
        </p>
        <ul className="mt-5 grid gap-4 sm:grid-cols-2">
          {items.map(({ feature, release }) => (
            <li key={feature.id}>
              <FeatureCard feature={feature} release={release} prominent {...ctx} />
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}

function SearchResults({ query, results, ...ctx }: { query: string; results: FeatureItem[] } & CardContext) {
  return (
    <section aria-labelledby="whats-new-search-results" data-testid="whats-new-search-results">
      <h2 id="whats-new-search-results" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Search results
      </h2>
      <p className="mt-1 text-sm" role="status" style={{ color: "var(--dt-text-muted)" }}>
        {results.length === 0
          ? `No updates match "${query}".`
          : `${results.length} ${results.length === 1 ? "update matches" : "updates match"} "${query}".`}
      </p>
      {results.length === 0 ? (
        <div className="mt-4">
          <EmptyState title="No matching updates" subtitle="Try a feature name, an area such as Leave, or a version like 2.20." />
        </div>
      ) : (
        <ul className="mt-4 grid gap-3 sm:grid-cols-2">
          {results.map(({ feature, release }) => (
            <li key={feature.id}>
              {/* Search results never acknowledge anything. */}
              <FeatureCard feature={feature} release={release} query={query} trackReads={false} {...ctx} />
            </li>
          ))}
        </ul>
      )}
    </section>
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

function FeaturedRelease({
  release,
  hiddenIds,
  ...ctx
}: { release: WhatsNewRelease; hiddenIds: ReadonlySet<string> } & CardContext) {
  const shown = release.features.filter((f) => !hiddenIds.has(f.id));
  const inNewForYou = release.features.length - shown.length;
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
        {inNewForYou > 0 && (
          <p className="mt-4 text-sm" style={{ color: "var(--dt-text-muted)" }}>
            {shown.length === 0
              ? "This release's updates are shown in New for You above."
              : `${inNewForYou} more ${inNewForYou === 1 ? "update is" : "updates are"} shown in New for You above.`}
          </p>
        )}
        {shown.length > 0 && (
          <ul className="mt-6 grid gap-4 sm:grid-cols-2">
            {shown.map((f) => (
              <li key={f.id}>
                <FeatureCard feature={f} prominent {...ctx} />
              </li>
            ))}
          </ul>
        )}
      </div>
    </section>
  );
}

function PreviousRelease({
  release,
  hiddenIds,
  ...ctx
}: { release: WhatsNewRelease; hiddenIds: ReadonlySet<string> } & CardContext) {
  // Unread cards live in New for You; history starts collapsed so expanding
  // it is a deliberate choice, and only cards then actually on screen count.
  const shown = release.features.filter((f) => !hiddenIds.has(f.id));
  const inNewForYou = release.features.length - shown.length;
  return (
    <details
      className="group rounded-xl border"
      style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-white)" }}
    >
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 sm:px-5">
        <span className="min-w-0">
          <span className="block text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {release.title}
          </span>
          <ReleaseMeta release={release} />
        </span>
        <span className="flex shrink-0 items-center gap-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {inNewForYou > 0 && <NewPill />}
          {release.features.length} {release.features.length === 1 ? "update" : "updates"}
          <span aria-hidden="true" className="transition-transform group-open:rotate-90">
            ›
          </span>
        </span>
      </summary>
      <div className="border-t px-4 py-4 sm:px-5" style={{ borderColor: "var(--dt-border-base)" }}>
        {inNewForYou > 0 && (
          <p className="mb-3 text-sm" style={{ color: "var(--dt-text-muted)" }}>
            {inNewForYou} {inNewForYou === 1 ? "update" : "updates"} from this release {inNewForYou === 1 ? "is" : "are"} shown in New for You above.
          </p>
        )}
        {shown.length > 0 && (
          <ul className="grid gap-3 sm:grid-cols-2">
            {shown.map((f) => (
              <li key={f.id}>
                <FeatureCard feature={f} {...ctx} />
              </li>
            ))}
          </ul>
        )}
      </div>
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

function Highlighted({ text, query }: { text: string; query?: string }) {
  if (!query) return <>{text}</>;
  return (
    <>
      {highlightSegments(text, query).map((seg, i) =>
        seg.match ? (
          <mark key={i} className="rounded-sm px-0.5" style={{ background: "var(--dt-status-danger-bg)", color: "inherit" }}>
            {seg.text}
          </mark>
        ) : (
          <span key={i}>{seg.text}</span>
        ),
      )}
    </>
  );
}

function FeatureCard({
  feature,
  release,
  query,
  trackReads = true,
  prominent = false,
  readOnly,
  canLaunchTour,
  visibleDocIds,
  tracker,
}: {
  feature: WhatsNewFeature;
  /** When set, the card shows which release it belongs to (New for You, search). */
  release?: WhatsNewRelease;
  query?: string;
  trackReads?: boolean;
  prominent?: boolean;
} & CardContext) {
  const router = useRouter();
  const { replay } = useTourRuntime();
  const ref = useRef<HTMLDivElement>(null);
  const actions = resolveFeatureActions(feature, canLaunchTour, visibleDocIds);

  useEffect(() => {
    const el = ref.current;
    if (!el || !tracker || !trackReads || readOnly || !feature.is_new || typeof IntersectionObserver === "undefined") return;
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
  }, [tracker, trackReads, readOnly, feature.id, feature.is_new]);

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
              <Highlighted text={CATEGORY_LABEL[feature.category] ?? feature.category} query={query} />
            </span>
            {feature.is_new && <NewPill />}
          </div>
          <h3 className="mt-0.5 text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            <Highlighted text={feature.title} query={query} />
          </h3>
          <p className="mt-1 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
            <Highlighted text={feature.description} query={query} />
          </p>
          {release && (
            <p className="mt-1.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
              <Highlighted text={release.title} query={query} /> <span aria-hidden="true">·</span> v
              <Highlighted text={release.version} query={query} />
              {formatReleaseDate(release.released_on) && <> · {formatReleaseDate(release.released_on)}</>}
            </p>
          )}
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
