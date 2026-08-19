"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type Announcement, type Dashboard, type Me } from "@/lib/api";
import { usePrefersReducedMotion } from "@/lib/usePrefersReducedMotion";
import { AuthErrorState } from "./AuthErrorState";
import { AuthenticatedImage } from "./ui/AuthenticatedImage";
import { EmptyState, ErrorState } from "./ui/EmptyState";
import { SkeletonBlock, SkeletonCard } from "./ui/Skeleton";

const HERO_ROTATE_MS = 8000;
// Editorial composition thresholds (UAT Round 3 §3 dashboard redesign):
// news[0] is always the dominant lead story; the next few are compact
// supporting stories; anything beyond that is a title+date-only rail
// entry. Never padded with placeholders - a short list simply omits the
// slots it doesn't have content for.
const MAX_SUPPORTING_STORIES = 3;

export function DashboardView() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const [heroIndex, setHeroIndex] = useState(0);
  const [heroPaused, setHeroPaused] = useState(false);
  const [reloadKey, setReloadKey] = useState(0);
  const reducedMotion = usePrefersReducedMotion();

  useEffect(() => {
    if (authLoading) return;

    let cancelled = false;

    if (!headers) {
      Promise.resolve().then(() => {
        if (!cancelled) setLoading(false);
      });
      return () => {
        cancelled = true;
      };
    }

    setLoading(true);
    setError(null);
    setAuthError(null);
    Promise.all([api.getDashboard(headers), api.getMe(headers)])
      .then(([dashboardData, meData]) => {
        if (cancelled) return;
        setDashboard(dashboardData);
        setMe(meData);
        setError(null);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(err);
        } else {
          setError(err instanceof ApiError ? err.message : "Could not load the dashboard");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [headers, authLoading, reloadKey]);

  const heroItems = dashboard?.hero ?? [];

  // Auto-rotate every 8s, matching legacy (dt.dashboard.js) - paused on
  // hover/focus and when the tab is hidden, resumed otherwise. Disabled
  // entirely under prefers-reduced-motion (UAT Round 3 §3) - manual
  // prev/next/dot navigation remains fully available either way.
  useEffect(() => {
    if (heroItems.length <= 1 || heroPaused || reducedMotion) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      setHeroIndex((i) => (i + 1) % heroItems.length);
    }, HERO_ROTATE_MS);
    return () => window.clearInterval(timer);
  }, [heroItems.length, heroPaused, reducedMotion]);

  useEffect(() => {
    setHeroIndex(0);
  }, [heroItems.length]);

  if (authLoading || loading) {
    return (
      <div className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
        <SkeletonBlock className="h-52 w-full rounded-xl sm:h-64" />
        <div className="mt-6 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <SkeletonCard />
          <SkeletonCard />
          <SkeletonCard />
        </div>
      </div>
    );
  }

  if (authError) {
    return (
      <AuthErrorState
        errorCode={authError.errorCode}
        message={authError.message}
        mode={mode}
        onSignOutDev={mode === "dev" ? () => selectDevIdentity(null) : undefined}
      />
    );
  }

  if (error) {
    return (
      <div className="mx-auto max-w-[1400px] px-4 py-10 sm:px-6 lg:px-8">
        <ErrorState message={error} onRetry={() => setReloadKey((k) => k + 1)} />
      </div>
    );
  }

  const heroItem = heroItems[heroIndex] ?? heroItems[0];
  const firstName = me?.display_name?.trim().split(/\s+/)[0];

  return (
    <div className="mx-auto max-w-[1400px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      {firstName && (
        <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Welcome back, <span style={{ color: "var(--dt-text-primary)", fontWeight: 600 }}>{firstName}</span>
        </p>
      )}

      <div
        className="relative mt-2 min-h-[19rem] overflow-hidden rounded-xl text-white shadow-lg sm:min-h-[24rem]"
        style={{ background: heroItem?.image_url ? undefined : "var(--dt-gradient-brand)" }}
        onMouseEnter={() => setHeroPaused(true)}
        onMouseLeave={() => setHeroPaused(false)}
        onFocus={() => setHeroPaused(true)}
        onBlur={() => setHeroPaused(false)}
        role="region"
        aria-roledescription="carousel"
        aria-label="Featured announcements"
      >
        <div key={heroItem?.id ?? heroIndex} className={reducedMotion ? undefined : "dt-fade-in"}>
          {heroItem?.image_url && (
            <AuthenticatedImage
              src={heroItem.image_url}
              alt=""
              className="absolute inset-0 h-full w-full object-cover"
            />
          )}
        </div>
        <div
          className="relative flex min-h-[19rem] flex-col justify-end p-6 sm:min-h-[24rem] sm:p-10"
          style={
            heroItem?.image_url
              ? { background: "linear-gradient(to top, rgba(2,6,23,.86), rgba(2,6,23,.32) 60%, rgba(2,6,23,.05))" }
              : undefined
          }
        >
          <div key={`${heroItem?.id ?? heroIndex}-text`} className={reducedMotion ? undefined : "dt-fade-in"}>
            <p className="text-sm font-semibold uppercase tracking-wide opacity-90">Dijital Team</p>
            <h1 className="mt-2 max-w-3xl text-2xl font-bold leading-tight sm:text-4xl">
              {heroItem?.title ?? "Welcome to the Customer Portal"}
            </h1>
            <p className="mt-3 max-w-xl text-base text-white/90 sm:text-lg">
              {heroItem?.subtitle ?? "Your announcements and updates will appear here."}
            </p>
            {heroItem?.cta_label && heroItem.cta_url && (
              <a
                href={heroItem.cta_url}
                target="_blank"
                rel="noreferrer"
                className="mt-5 inline-flex items-center gap-1 rounded-full border border-white/70 bg-white/15 px-4 py-2 text-xs font-bold uppercase tracking-wide backdrop-blur-sm hover:bg-white/25"
              >
                {heroItem.cta_label} <span aria-hidden="true">↗</span>
              </a>
            )}
          </div>

          {heroItems.length > 1 && (
            <div className="mt-5 flex items-center gap-3">
              <button
                type="button"
                aria-label="Previous announcement"
                onClick={() => setHeroIndex((i) => (i - 1 + heroItems.length) % heroItems.length)}
                className="flex h-8 w-8 items-center justify-center rounded-full bg-black/30 text-lg hover:bg-black/50"
              >
                ‹
              </button>
              <div className="flex gap-2" role="tablist" aria-label="Select featured announcement">
                {heroItems.map((item, index) => (
                  <button
                    key={item.id}
                    type="button"
                    role="tab"
                    aria-selected={index === heroIndex}
                    aria-label={`Go to slide ${index + 1}`}
                    onClick={() => setHeroIndex(index)}
                    className="h-2 rounded-full transition-all"
                    style={{
                      width: index === heroIndex ? "1.5rem" : "0.5rem",
                      background: index === heroIndex ? "#fff" : "rgba(255,255,255,0.45)",
                    }}
                  />
                ))}
              </div>
              <button
                type="button"
                aria-label="Next announcement"
                onClick={() => setHeroIndex((i) => (i + 1) % heroItems.length)}
                className="flex h-8 w-8 items-center justify-center rounded-full bg-black/30 text-lg hover:bg-black/50"
              >
                ›
              </button>
            </div>
          )}
        </div>
      </div>

      {me && (
        <section className="mt-6 grid grid-cols-1 gap-3 sm:mt-8 sm:grid-cols-3" aria-label="Your access summary">
          {clientCountCardLabel(me) && (
            <SummaryCard value={me.visible_client_count} label={clientCountCardLabel(me)!} icon="🏢" />
          )}
          <Link href="/staff" className="block">
            <SummaryCard
              value={me.visible_employee_count}
              label={me.is_portal_admin ? "Active Team Members" : "Active Team Members in Your Scope"}
              icon="👥"
              action="View Assigned Staff →"
            />
          </Link>
          <Link href="/leave" className="block">
            <SummaryCard value="Leave" label="Balances &amp; request history" icon="🏖️" action="View Leave →" isLink />
          </Link>
        </section>
      )}

      <section className="mt-6 sm:mt-8" aria-label="News and updates">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            News &amp; updates
          </h2>
          {dashboard && dashboard.news.length > 0 && (
            <span className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
              {dashboard.news.length} item{dashboard.news.length === 1 ? "" : "s"}
            </span>
          )}
        </div>

        {!dashboard || dashboard.news.length === 0 ? (
          <div className="mt-3">
            <EmptyState
              title="No news right now."
              subtitle="When admin posts updates, they will appear here."
            />
          </div>
        ) : (
          <NewsEditorialGrid news={dashboard.news} reducedMotion={reducedMotion} />
        )}
      </section>
    </div>
  );
}

function formatNewsDate(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

/**
 * Editorial News & Updates composition (UAT Round 3 §3 dashboard
 * redesign, primary deliverable) - a dominant lead story, a few
 * supporting image-led stories, and a right-side Latest rail on wide
 * screens, matching the legacy benchmark's hierarchy. Adapts to the
 * actual item count rather than padding with placeholders: 1 item is
 * lead-only, a handful is lead+supporting with no rail, many items get
 * the full lead/supporting/rail composition.
 */
function NewsEditorialGrid({ news, reducedMotion }: { news: Announcement[]; reducedMotion: boolean }) {
  const [lead, ...rest] = news;
  const supporting = rest.slice(0, MAX_SUPPORTING_STORIES);
  const rail = rest.slice(MAX_SUPPORTING_STORIES);

  return (
    <div className="mt-3 grid grid-cols-1 gap-6 lg:grid-cols-12">
      <div className={`grid grid-cols-1 gap-4 ${rail.length > 0 ? "lg:col-span-8" : "lg:col-span-12"}`}>
        <NewsLead item={lead} reducedMotion={reducedMotion} />
        {supporting.length > 0 && (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {supporting.map((item, i) => (
              <NewsSupporting key={item.id} item={item} reducedMotion={reducedMotion} delayMs={(i + 1) * 40} />
            ))}
          </div>
        )}
      </div>
      {rail.length > 0 && <NewsLatestRail items={rail} reducedMotion={reducedMotion} />}
    </div>
  );
}

function NewsLead({ item, reducedMotion }: { item: Announcement; reducedMotion: boolean }) {
  return (
    <article className={`dt-card overflow-hidden ${reducedMotion ? "" : "dt-rise-in"}`}>
      <div className="sm:flex">
        {item.image_url && (
          <AuthenticatedImage
            src={item.image_url}
            alt={item.alt_text || ""}
            className="h-48 w-full object-cover sm:h-auto sm:w-2/5"
          />
        )}
        <div className="flex-1 p-5 sm:p-6">
          <p className="text-xs font-medium uppercase tracking-wide" style={{ color: "var(--dt-brand-orange)" }}>
            {formatNewsDate(item.published_at)}
          </p>
          <h3 className="mt-1 text-xl font-bold leading-snug sm:text-2xl" style={{ color: "var(--dt-text-primary)" }}>
            {item.title}
          </h3>
          {item.subtitle && (
            <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
              {item.subtitle}
            </p>
          )}
          {item.cta_label && item.cta_url && (
            <a
              href={item.cta_url}
              target="_blank"
              rel="noreferrer"
              className="mt-3 inline-block text-sm font-semibold"
              style={{ color: "var(--dt-brand-orange)" }}
            >
              {item.cta_label} →
            </a>
          )}
        </div>
      </div>
    </article>
  );
}

function NewsSupporting({
  item,
  reducedMotion,
  delayMs,
}: {
  item: Announcement;
  reducedMotion: boolean;
  delayMs: number;
}) {
  return (
    <article
      className={`dt-card overflow-hidden transition-shadow hover:shadow-md ${reducedMotion ? "" : "dt-rise-in"}`}
      style={reducedMotion ? undefined : { animationDelay: `${delayMs}ms` }}
    >
      {item.image_url && (
        <AuthenticatedImage src={item.image_url} alt={item.alt_text || ""} className="h-32 w-full object-cover" />
      )}
      <div className="p-4">
        <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {formatNewsDate(item.published_at)}
        </p>
        <h3 className="mt-1 font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          {item.title}
        </h3>
        {item.subtitle && (
          <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
            {item.subtitle}
          </p>
        )}
        {item.cta_label && item.cta_url && (
          <a
            href={item.cta_url}
            target="_blank"
            rel="noreferrer"
            className="mt-2 inline-block text-sm font-medium"
            style={{ color: "var(--dt-brand-orange)" }}
          >
            {item.cta_label} →
          </a>
        )}
      </div>
    </article>
  );
}

function NewsLatestRail({ items, reducedMotion }: { items: Announcement[]; reducedMotion: boolean }) {
  return (
    <aside className="lg:col-span-4" aria-label="Latest news">
      <div className={`dt-card p-4 ${reducedMotion ? "" : "dt-fade-in"}`}>
        <h3 className="text-sm font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-secondary)" }}>
          Latest
        </h3>
        <ul className="mt-3 space-y-3">
          {items.map((item) => (
            <li key={item.id} className="border-t pt-3 first:border-t-0 first:pt-0" style={{ borderColor: "var(--dt-border-base)" }}>
              {item.cta_url ? (
                <a href={item.cta_url} target="_blank" rel="noreferrer" className="block hover:underline">
                  <p className="text-sm font-medium" style={{ color: "var(--dt-text-primary)" }}>
                    {item.title}
                  </p>
                </a>
              ) : (
                <p className="text-sm font-medium" style={{ color: "var(--dt-text-primary)" }}>
                  {item.title}
                </p>
              )}
              <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                {formatNewsDate(item.published_at)}
              </p>
            </li>
          ))}
        </ul>
      </div>
    </aside>
  );
}

/**
 * Label bucket is role-derived (me.client_scope_kind), never cardinality-
 * derived - a Client Manager with several relationships still gets the
 * "client" wording, never "Assigned Clients" (which is Diji CS-only).
 * Returns null when the card adds no value (a single-client "client"-kind
 * user, or a Diji BP employee-kind user with no client relationships at
 * all) rather than a redundant "1 total client" card.
 */
function clientCountCardLabel(me: Me): string | null {
  switch (me.client_scope_kind) {
    case "all":
      return "Total clients";
    case "assigned":
      return "Assigned Clients";
    case "employee":
      return null;
    case "client":
    default:
      return me.visible_client_count === 1 ? null : "Client(s) you have access to";
  }
}

function SummaryCard({
  value,
  label,
  icon,
  action,
  isLink,
}: {
  value: number | string;
  label: string;
  icon: string;
  action?: string;
  isLink?: boolean;
}) {
  return (
    <div className={`dt-card p-4 ${isLink ? "cursor-pointer transition-shadow hover:shadow-md" : ""}`}>
      <div className="flex items-center justify-between">
        <p className="text-2xl font-bold" style={{ color: "var(--dt-text-primary)" }}>
          {value}
        </p>
        <span aria-hidden="true" className="text-xl">
          {icon}
        </span>
      </div>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        {label}
      </p>
      {action && (
        <p className="mt-2 text-xs font-medium" style={{ color: "var(--dt-brand-orange)" }}>
          {action}
        </p>
      )}
    </div>
  );
}

