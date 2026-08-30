"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useAuthContext } from "@/lib/AuthContext";
import { useMe } from "@/lib/MeContext";
import { api, ApiError, type Announcement, type Dashboard, type Me } from "@/lib/api";
import { usePrefersReducedMotion } from "@/lib/usePrefersReducedMotion";
import { richTextToPlain } from "@/lib/richText";
import { AuthErrorState } from "./AuthErrorState";
import { AuthenticatedImage } from "./ui/AuthenticatedImage";
import { RichText } from "./ui/RichText";
import { EmptyState, ErrorState } from "./ui/EmptyState";
import { SkeletonBlock, SkeletonCard } from "./ui/Skeleton";

const HERO_ROTATE_MS = 8000;

// Screen-scoped "alive" treatment (Dynamic 555 design behaviour,
// Diji's own light/orange identity - mirrors StaffTable.tsx's
// STAFF_UI_STYLES / LeaveView.tsx's LEAVE_UI_STYLES). Data calls,
// calculations, role rules and interaction state remain unchanged.
const DASHBOARD_UI_STYLES = `
  .dashboard-alive { position: relative; }

  .dashboard-alive::before {
    content: "";
    position: absolute;
    z-index: -1;
    top: -3rem;
    right: -8rem;
    width: 28rem;
    height: 28rem;
    border-radius: 999px;
    pointer-events: none;
    background: radial-gradient(circle, rgba(249,115,22,.10), rgba(251,191,36,.035) 42%, transparent 70%);
    filter: blur(2px);
  }

  .dashboard-alive .dash-welcome {
    display: flex;
    align-items: center;
    gap: .48rem;
    margin-bottom: .5rem;
    font-size: .76rem;
    font-weight: 650;
    letter-spacing: .035em;
  }

  .dashboard-alive .dash-welcome::before {
    content: "";
    width: 1.6rem;
    height: 2px;
    border-radius: 999px;
    background: linear-gradient(90deg, #c81e1e, #f97316, #fbbf24);
  }

  .dashboard-alive .dash-hero {
    position: relative;
    isolation: isolate;
    min-height: 15rem;
    border: 1px solid rgba(255,255,255,.22);
    border-radius: 1.2rem;
    box-shadow: 0 18px 42px rgba(69, 26, 3, .16);
  }

  .dashboard-alive .dash-hero::after {
    content: "";
    position: absolute;
    z-index: 3;
    inset: 0;
    pointer-events: none;
    background: linear-gradient(105deg, transparent 18%, rgba(255,255,255,.14) 42%, transparent 64%);
    transform: translateX(-120%);
    animation: dash-sheen 11s ease-in-out infinite;
  }

  .dashboard-alive .dash-hero-content { min-height: 15rem; }

  .dashboard-alive .dash-hero-copy {
    position: relative;
    z-index: 4;
    max-width: 45rem;
    padding: .88rem 1rem;
    border: 1px solid rgba(255,255,255,.12);
    border-radius: .95rem;
    background: linear-gradient(135deg, rgba(15,23,42,.34), rgba(15,23,42,.14));
    backdrop-filter: blur(7px);
    -webkit-backdrop-filter: blur(7px);
    box-shadow: 0 12px 30px rgba(2,6,23,.18);
  }

  .dashboard-alive .dash-hero-control {
    position: relative;
    z-index: 5;
    transition: transform 160ms ease, background 160ms ease, box-shadow 160ms ease;
  }
  .dashboard-alive .dash-hero-control:hover { transform: translateY(-2px); box-shadow: 0 8px 18px rgba(2,6,23,.22); }

  .dashboard-alive .dash-hero-dot {
    position: relative;
    overflow: hidden;
  }
  .dashboard-alive .dash-hero-dot[aria-selected="true"]::after {
    content: "";
    position: absolute;
    inset: 0;
    border-radius: inherit;
    background: linear-gradient(90deg, rgba(255,255,255,.35), #fff);
    transform-origin: left;
    animation: dash-progress 8s linear both;
  }

  .dashboard-alive .dash-hero-decor {
    position: absolute;
    inset: 0;
    overflow: hidden;
    pointer-events: none;
  }
  .dashboard-alive .dash-hero-ring {
    position: absolute;
    top: -18%;
    right: -8%;
    width: 22rem;
    height: 22rem;
    border-radius: 999px;
    border: 1px dashed rgba(255,255,255,.22);
    animation: dash-spin 34s linear infinite;
  }
  .dashboard-alive .dash-hero-ring::before {
    content: "";
    position: absolute;
    inset: 2.5rem;
    border-radius: 999px;
    border: 1px dashed rgba(255,255,255,.16);
  }
  .dashboard-alive .dash-hero-glow {
    position: absolute;
    left: -6rem;
    bottom: -6rem;
    width: 18rem;
    height: 18rem;
    border-radius: 999px;
    background: radial-gradient(circle, rgba(255,255,255,.16), transparent 70%);
    animation: dash-drift 16s ease-in-out infinite;
  }

  .dashboard-alive .dash-kicker-dot {
    display: inline-block;
    width: .4rem;
    height: .4rem;
    margin-right: .4rem;
    border-radius: 999px;
    background: #fff;
    box-shadow: 0 0 0 0 rgba(255,255,255,.5);
    animation: dash-pulse 2.4s ease-out infinite;
    vertical-align: middle;
  }

  .dashboard-alive .dash-summary-card {
    position: relative;
    overflow: hidden;
    transition: transform 180ms ease, box-shadow 180ms ease, border-color 180ms ease;
    animation: dash-rise 520ms both;
  }
  .dashboard-alive .dash-summary-band {
    position: relative;
    margin-top: 1rem;
    padding: .65rem;
    border: 1px solid rgba(249,115,22,.11);
    border-radius: 1rem;
    background: linear-gradient(120deg, rgba(255,255,255,.94), rgba(255,247,237,.72));
    box-shadow: 0 10px 28px rgba(88,40,14,.045);
  }
  .dashboard-alive .dash-summary-track { min-width: 0; }
  .dashboard-alive .dash-summary-card {
    min-height: 5.35rem;
    padding: .78rem 1rem !important;
    border-radius: .8rem;
    box-shadow: none;
    background: rgba(255,255,255,.82);
  }
  .dashboard-alive .dash-summary-card:hover { background: #fff; }
  .dashboard-alive .dash-summary-icon {
    display: grid;
    place-items: center;
    width: 2rem;
    height: 2rem;
    border-radius: .72rem;
    background: color-mix(in srgb, var(--card-accent, #f97316) 12%, white);
    border: 1px solid color-mix(in srgb, var(--card-accent, #f97316) 25%, white);
  }
  .dashboard-alive .dash-summary-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 16px 36px rgba(88, 40, 14, .09);
  }
  .dashboard-alive .dash-summary-card::after {
    content: "";
    position: absolute;
    right: -1rem;
    bottom: -1.25rem;
    width: 3.4rem;
    height: 3.4rem;
    border-radius: 999px;
    border: 1px solid color-mix(in srgb, var(--card-accent, #f97316) 30%, transparent);
  }

  .dashboard-alive .dash-section-title {
    position: relative;
    padding-left: .6rem;
  }
  .dashboard-alive .dash-section-title::before {
    content: "";
    position: absolute;
    left: 0;
    top: .1rem;
    bottom: .1rem;
    width: 3px;
    border-radius: 999px;
    background: linear-gradient(180deg, #f97316, #fbbf24);
  }

  .dashboard-alive .dt-card { transition: box-shadow 200ms ease, border-color 200ms ease, transform 200ms ease; }

  .dashboard-alive .dash-news-shell {
    position: relative;
    overflow: hidden;
    margin-top: 1.1rem;
    padding: 1rem;
    border: 1px solid rgba(226,232,240,.92);
    border-radius: 1.15rem;
    background:
      radial-gradient(circle at 94% 0%, rgba(251,191,36,.12), transparent 18rem),
      linear-gradient(145deg, rgba(255,255,255,.98), rgba(255,251,247,.94));
    box-shadow: 0 16px 42px rgba(15,23,42,.055);
  }
  .dashboard-alive .dash-news-shell::before {
    content: "";
    position: absolute;
    top: -5rem;
    right: -5rem;
    width: 11rem;
    height: 11rem;
    border: 1px dashed rgba(249,115,22,.15);
    border-radius: 999px;
    pointer-events: none;
    animation: dash-spin 42s linear infinite;
  }
  .dashboard-alive .dash-news-header { position: relative; z-index: 2; }
  .dashboard-alive .dash-news-eyebrow {
    margin-bottom: .18rem;
    color: #c2410c;
    font-size: .66rem;
    font-weight: 800;
    letter-spacing: .14em;
    text-transform: uppercase;
  }
  .dashboard-alive .dash-news-count {
    display: inline-flex;
    align-items: center;
    gap: .4rem;
    padding: .32rem .68rem;
    border: 1px solid rgba(249,115,22,.18);
    border-radius: 999px;
    background: rgba(255,247,237,.88);
    color: #9a3412;
    font-size: .72rem;
    font-weight: 750;
  }
  .dashboard-alive .dash-news-count::before {
    content: "";
    width: .42rem;
    height: .42rem;
    border-radius: 999px;
    background: #22c55e;
    box-shadow: 0 0 0 4px rgba(34,197,94,.12);
  }

  .dashboard-alive .dash-news-layout { position: relative; z-index: 2; }
  .dashboard-alive .dash-news-cluster {
    display: grid;
    grid-template-columns: minmax(0, 1.45fr) minmax(17rem, .8fr);
    gap: .8rem;
  }
  .dashboard-alive .dash-news-cluster.dash-news-cluster-solo { grid-template-columns: minmax(0, 1fr); }
  /* Three-up hero row: hero / supporting filmstrip / compact "Latest" list
     - only used when a Latest list is actually present (Task 2). */
  .dashboard-alive .dash-news-cluster.dash-news-cluster-with-latest {
    grid-template-columns: minmax(0, 1.3fr) minmax(14rem, .68fr) minmax(13rem, .6fr);
  }
  .dashboard-alive .dash-news-filmstrip {
    display: grid;
    min-width: 0;
    grid-auto-flow: row;
    gap: .65rem;
  }
  .dashboard-alive .dash-news-filmstrip-1 { grid-template-rows: minmax(0, 1fr); }
  .dashboard-alive .dash-news-filmstrip-2 { grid-template-rows: repeat(2, minmax(0, 1fr)); }
  .dashboard-alive .dash-news-filmstrip-3 { grid-template-rows: repeat(3, minmax(0, 1fr)); }

  .dashboard-alive .dash-news-lead,
  .dashboard-alive .dash-news-support {
    position: relative;
    isolation: isolate;
    overflow: hidden;
    border: 1px solid rgba(255,255,255,.15);
    background: linear-gradient(135deg, #3b1606, #9a3412 46%, #f97316);
    color: #fff;
    box-shadow: 0 14px 34px rgba(69,26,3,.12);
    transition: transform 190ms ease, box-shadow 190ms ease;
  }
  .dashboard-alive .dash-news-lead { min-height: 20rem; border-radius: 1rem; }
  .dashboard-alive .dash-news-support { min-height: 6.2rem; border-radius: .82rem; }
  .dashboard-alive .dash-news-lead:hover,
  .dashboard-alive .dash-news-support:hover { transform: translateY(-3px); box-shadow: 0 19px 42px rgba(69,26,3,.17); }
  .dashboard-alive .dash-news-media {
    position: absolute;
    z-index: -2;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    transition: transform 700ms cubic-bezier(.2,.7,.2,1), filter 400ms ease;
  }
  .dashboard-alive .dash-news-lead:hover .dash-news-media,
  .dashboard-alive .dash-news-support:hover .dash-news-media { transform: scale(1.035); filter: saturate(1.06); }
  .dashboard-alive .dash-news-overlay {
    position: absolute;
    z-index: -1;
    inset: 0;
    background: linear-gradient(to top, rgba(2,6,23,.94), rgba(2,6,23,.58) 42%, rgba(2,6,23,.08) 78%);
  }
  .dashboard-alive .dash-news-body {
    display: flex;
    min-height: inherit;
    flex-direction: column;
    justify-content: flex-end;
    padding: 1.25rem;
  }
  .dashboard-alive .dash-news-date {
    display: inline-flex;
    width: fit-content;
    padding: .28rem .55rem;
    border: 1px solid rgba(255,255,255,.16);
    border-radius: 999px;
    background: rgba(15,23,42,.36);
    color: rgba(255,255,255,.82);
    font-size: .66rem;
    font-weight: 750;
    letter-spacing: .06em;
    text-transform: uppercase;
    backdrop-filter: blur(5px);
  }
  .dashboard-alive .dash-news-summary {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 3;
  }
  .dashboard-alive .dash-news-support .dash-news-summary { -webkit-line-clamp: 2; }
  .dashboard-alive .dash-news-support .dash-news-body { padding: .85rem 1rem; }
  .dashboard-alive .dash-news-link {
    display: inline-flex;
    align-items: center;
    gap: .35rem;
    width: fit-content;
    margin-top: .75rem;
    color: #fff;
    font-size: .76rem;
    font-weight: 800;
  }
  .dashboard-alive .dash-news-link span { transition: transform 160ms ease; }
  .dashboard-alive .dash-news-link:hover span { transform: translate(2px,-2px); }

  .dashboard-alive .dash-news-rail {
    overflow: hidden;
    border-radius: 1rem;
    background: linear-gradient(155deg, #fff, #fffaf5);
  }
  .dashboard-alive .dash-news-rail-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: .9rem 1rem;
    border-bottom: 1px solid rgba(249,115,22,.12);
    background: linear-gradient(90deg, rgba(255,247,237,.9), rgba(255,255,255,.8));
  }
  .dashboard-alive .dash-news-rail-list {
    display: grid;
    grid-auto-flow: column;
    grid-auto-columns: minmax(15rem, 1fr);
    gap: .65rem;
    overflow-x: auto;
    padding: .75rem;
    scroll-padding-inline: .75rem;
    scroll-snap-type: x proximity;
    scrollbar-width: thin;
    scrollbar-color: rgba(249,115,22,.35) transparent;
  }
  .dashboard-alive .dash-news-rail-list::-webkit-scrollbar { height: 5px; }
  .dashboard-alive .dash-news-rail-list::-webkit-scrollbar-thumb { border-radius: 999px; background: rgba(249,115,22,.32); }
  .dashboard-alive .dash-news-rail-item {
    position: relative;
    min-height: 6.2rem;
    padding: .85rem .85rem .8rem 1.5rem;
    border: 1px solid rgba(226,232,240,.9);
    border-radius: .78rem;
    background: rgba(255,255,255,.86);
    scroll-snap-align: start;
    transition: background 160ms ease, transform 160ms ease, border-color 160ms ease;
  }
  .dashboard-alive .dash-news-rail-item::before {
    content: "";
    position: absolute;
    left: .75rem;
    top: 1.15rem;
    width: .42rem;
    height: .42rem;
    border-radius: 999px;
    background: linear-gradient(135deg, #c81e1e, #f97316);
  }
  .dashboard-alive .dash-news-rail-item:hover { transform: translateY(-2px); border-color: rgba(249,115,22,.28); background: #fff; }
  .dashboard-alive .dash-scroll-cue { color: #9a3412; font-size: .68rem; font-weight: 750; }

  /* Compact "Latest" list - the third hero-row column (Task 2), a plain
     vertical title+date list in a bordered card. Distinct from
     .dash-news-rail above (that one is the full-width horizontal-scroll
     fallback, still used when there is no room for a third column at
     all - see the responsive collapse). */
  .dashboard-alive .dash-news-latest-list {
    display: flex;
    height: 100%;
    min-height: 6.2rem;
    flex-direction: column;
    overflow: hidden;
    border-radius: .82rem;
    background: linear-gradient(155deg, #fff, #fffaf5);
    border: 1px solid rgba(226,232,240,.9);
  }
  .dashboard-alive .dash-news-latest-list-head {
    padding: .75rem .9rem .5rem;
  }
  .dashboard-alive .dash-news-latest-list-items {
    display: flex;
    flex: 1;
    flex-direction: column;
    gap: .55rem;
    padding: 0 .9rem .85rem;
    overflow-y: auto;
  }
  .dashboard-alive .dash-news-latest-list-item + .dash-news-latest-list-item {
    padding-top: .55rem;
    border-top: 1px solid rgba(226,232,240,.7);
  }

  /* Image-led grid for everything beyond hero+supporting+latest-list
     (Task 2) - reuses the same visual card treatment as
     .dash-news-support, just laid out as a responsive grid instead of a
     single-column filmstrip. */
  .dashboard-alive .dash-news-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(13rem, 1fr));
    gap: .8rem;
  }
  .dashboard-alive .dash-news-grid .dash-news-support { min-height: 10rem; }

  @keyframes dash-spin { to { transform: rotate(360deg); } }
  @keyframes dash-drift {
    0%, 100% { transform: translate(0, 0); }
    50% { transform: translate(1.2rem, -0.8rem); }
  }
  @keyframes dash-pulse { 70%, 100% { box-shadow: 0 0 0 8px rgba(255,255,255,0); } }
  @keyframes dash-rise { from { opacity: 0; transform: translateY(12px); } to { opacity: 1; transform: none; } }
  @keyframes dash-sheen { 0%, 72% { transform: translateX(-120%); } 90%, 100% { transform: translateX(120%); } }
  @keyframes dash-progress { from { transform: scaleX(0); } to { transform: scaleX(1); } }

  @media (min-width: 640px) {
    .dashboard-alive .dash-hero,
    .dashboard-alive .dash-hero-content { min-height: 18rem; }
  }
  @media (max-width: 1023px) {
    .dashboard-alive .dash-news-cluster,
    .dashboard-alive .dash-news-cluster.dash-news-cluster-with-latest { grid-template-columns: minmax(0, 1fr); }
    .dashboard-alive .dash-news-filmstrip {
      grid-auto-flow: column;
      grid-auto-columns: minmax(15rem, 72vw);
      grid-template-rows: none !important;
      overflow-x: auto;
      padding: .1rem .05rem .45rem;
      scroll-snap-type: x mandatory;
      scrollbar-width: thin;
      scrollbar-color: rgba(249,115,22,.35) transparent;
    }
    .dashboard-alive .dash-news-support { min-height: 10rem; scroll-snap-align: start; }
  }
  @media (max-width: 639px) {
    .dashboard-alive .dash-news-shell { padding: .75rem; }
    .dashboard-alive .dash-news-lead { min-height: 17rem; }
    .dashboard-alive .dash-summary-track {
      display: grid;
      grid-auto-flow: column;
      grid-auto-columns: minmax(15rem, 84vw);
      grid-template-columns: none;
      overflow-x: auto;
      padding-bottom: .35rem;
      scroll-snap-type: x mandatory;
      scrollbar-width: thin;
    }
    .dashboard-alive .dash-summary-track > * { scroll-snap-align: start; }
    .dashboard-alive .dash-news-support { min-height: 10.5rem; }
  }

  @media (prefers-reduced-motion: reduce) {
    .dashboard-alive *, .dashboard-alive *::before, .dashboard-alive *::after {
      animation-duration: .01ms !important;
      animation-iteration-count: 1 !important;
      transition-duration: .01ms !important;
    }
  }
`;
// Editorial composition thresholds (Dev/UAT dashboard parity, Task 2):
// news[0] is always the dominant lead story; the next two are compact
// image-led supporting stories beside it; the two after that are a
// compact title+date "Latest" list in a third column; anything beyond
// that renders as a grid of image-led cards below. Never padded with
// placeholders - a short list simply omits the slots it doesn't have
// content for.
const MAX_SUPPORTING_STORIES = 2;
const MAX_LATEST_LIST_ITEMS = 2;

export function DashboardView() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();
  const { me } = useMe();
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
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
    api
      .getDashboard(headers)
      .then((dashboardData) => {
        if (cancelled) return;
        setDashboard(dashboardData);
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
      <div className="mx-auto max-w-[1400px] px-4 py-4 sm:px-6 sm:py-5 lg:px-8">
        <SkeletonBlock className="h-60 w-full rounded-xl sm:h-72" />
        <div className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-3">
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
    <div className="dashboard-alive mx-auto max-w-[1400px] px-4 py-4 sm:px-6 sm:py-5 lg:px-8">
      <style>{DASHBOARD_UI_STYLES}</style>
      {firstName && (
        <p className="dash-welcome" style={{ color: "var(--dt-text-muted)" }}>
          Welcome back, <span style={{ color: "var(--dt-text-primary)", fontWeight: 600 }}>{firstName}</span>
        </p>
      )}

      <div
        className="dash-hero mt-1 overflow-hidden text-white"
        style={{ background: heroItem?.image_url ? undefined : "var(--dt-gradient-brand)" }}
        onMouseEnter={() => setHeroPaused(true)}
        onMouseLeave={() => setHeroPaused(false)}
        onFocus={() => setHeroPaused(true)}
        onBlur={() => setHeroPaused(false)}
        role="region"
        aria-roledescription="carousel"
        aria-label="Featured announcements"
      >
        <div className="dash-hero-decor" aria-hidden="true">
          <div className="dash-hero-ring" />
          <div className="dash-hero-glow" />
        </div>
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
          className="dash-hero-content relative flex flex-col justify-end p-4 sm:p-6"
          style={
            heroItem?.image_url
              ? { background: "linear-gradient(to top, rgba(2,6,23,.86), rgba(2,6,23,.32) 60%, rgba(2,6,23,.05))" }
              : undefined
          }
        >
          <div key={`${heroItem?.id ?? heroIndex}-text`} className={`dash-hero-copy ${reducedMotion ? "" : "dt-fade-in"}`}>
            <p className="text-xs font-semibold uppercase tracking-[.13em] opacity-90">
              {!reducedMotion && <span className="dash-kicker-dot" aria-hidden="true" />}
              Dijital Team
            </p>
            {heroItem ? (
              <RichText
                as="h1"
                html={heroItem.title}
                className="dt-rich mt-1.5 max-w-3xl text-xl font-bold leading-tight sm:text-3xl"
              />
            ) : (
              <h1 className="mt-1.5 max-w-3xl text-xl font-bold leading-tight sm:text-3xl">
                Welcome to the Customer Portal
              </h1>
            )}
            {heroItem ? (
              heroItem.subtitle && (
                <RichText
                  as="p"
                  html={heroItem.subtitle}
                  className="dt-rich mt-2 max-w-xl text-sm leading-relaxed text-white/90 sm:text-base"
                />
              )
            ) : (
              <p className="mt-2 max-w-xl text-sm leading-relaxed text-white/90 sm:text-base">
                Your announcements and updates will appear here.
              </p>
            )}
            {heroItem?.cta_label && heroItem.cta_url && (
              <a
                href={heroItem.cta_url}
                target="_blank"
                rel="noreferrer"
                className="mt-3 inline-flex items-center gap-1 rounded-full border border-white/70 bg-white/15 px-3.5 py-1.5 text-[11px] font-bold uppercase tracking-wide backdrop-blur-sm hover:bg-white/25"
              >
                {heroItem.cta_label} <span aria-hidden="true">↗</span>
              </a>
            )}
          </div>

          {heroItems.length > 1 && (
            <div className="mt-3 flex items-center gap-2.5">
              <button
                type="button"
                aria-label="Previous announcement"
                onClick={() => setHeroIndex((i) => (i - 1 + heroItems.length) % heroItems.length)}
                className="dash-hero-control flex h-7 w-7 items-center justify-center rounded-full bg-black/30 text-base hover:bg-black/50"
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
                    className="dash-hero-dot h-1.5 rounded-full transition-all"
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
                className="dash-hero-control flex h-7 w-7 items-center justify-center rounded-full bg-black/30 text-base hover:bg-black/50"
              >
                ›
              </button>
            </div>
          )}
        </div>
      </div>

      {me && (
        <section className="dash-summary-band" aria-label="Your access summary">
          <div className="dash-summary-track grid grid-cols-1 gap-2 sm:grid-cols-3">
          {clientCountCardLabel(me) && (
            <SummaryCard value={clientCountCardValue(me)} label={clientCountCardLabel(me)!} icon="🏢" accent="#f97316" delayIndex={0} />
          )}
          <Link href="/staff" className="block">
            <SummaryCard
              value={me.visible_employee_count}
              label={me.is_portal_admin ? "Active Team Members" : "Active Team Members in Your Scope"}
              icon="👥"
              action="View Assigned Staff →"
              accent="#fbbf24"
              delayIndex={1}
            />
          </Link>
          <Link href="/leave" className="block">
            <SummaryCard
              value="Leave"
              label="Balances &amp; request history"
              icon="🏖️"
              action="View Leave →"
              isLink
              accent="#fb7185"
              delayIndex={2}
            />
          </Link>
          </div>
        </section>
      )}

      <section className="dash-news-shell" aria-label="News and updates">
        <div className="dash-news-header flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="dash-news-eyebrow">Inside Dijital Team</p>
            <h2 className="dash-section-title text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
              News &amp; updates
            </h2>
            <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>The latest announcements, stories and portal updates.</p>
          </div>
          {dashboard && dashboard.news.length > 0 && (
            <span className="dash-news-count">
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
 * Editorial News & Updates composition (Dev/UAT dashboard parity, Task 2)
 * - a dominant lead story, up to two supporting image-led stories beside
 * it, a compact "Latest" title+date list in a third column, and anything
 * left over rendered as an image-led grid below - combining strong
 * editorial hierarchy with compact discovery and full-item visibility (no
 * items are ever demoted to a text-only rail once there's room to show
 * them as cards). Adapts to the actual item count rather than padding
 * with placeholders: 1 item is lead-only, a handful is lead+supporting
 * with no third column, many items get the full lead/supporting/latest/
 * grid composition. On narrow viewports the three-column hero row
 * collapses to one column (see the max-width: 1023px rule) and every
 * section simply stacks vertically in the same order.
 */
function NewsEditorialGrid({ news, reducedMotion }: { news: Announcement[]; reducedMotion: boolean }) {
  const [lead, ...rest] = news;
  const supporting = rest.slice(0, MAX_SUPPORTING_STORIES);
  const afterSupporting = rest.slice(MAX_SUPPORTING_STORIES);
  const latestList = afterSupporting.slice(0, MAX_LATEST_LIST_ITEMS);
  const grid = afterSupporting.slice(MAX_LATEST_LIST_ITEMS);

  const clusterClass = [
    "dash-news-cluster",
    supporting.length === 0 && latestList.length === 0 ? "dash-news-cluster-solo" : "",
    latestList.length > 0 ? "dash-news-cluster-with-latest" : "",
  ].filter(Boolean).join(" ");

  return (
    <div className="dash-news-layout mt-4 space-y-3">
      <div className={clusterClass}>
        <NewsLead item={lead} reducedMotion={reducedMotion} />
        {supporting.length > 0 && (
          <div className={`dash-news-filmstrip dash-news-filmstrip-${supporting.length}`} aria-label="More top stories">
            {supporting.map((item, i) => (
              <NewsSupporting key={item.id} item={item} reducedMotion={reducedMotion} delayMs={(i + 1) * 40} />
            ))}
          </div>
        )}
        {latestList.length > 0 && <NewsLatestList items={latestList} />}
      </div>
      {grid.length > 0 && (
        <div className="dash-news-grid" aria-label="More stories">
          {grid.map((item, i) => (
            <NewsSupporting key={item.id} item={item} reducedMotion={reducedMotion} delayMs={(i + 1) * 40} />
          ))}
        </div>
      )}
    </div>
  );
}

function NewsLead({ item, reducedMotion }: { item: Announcement; reducedMotion: boolean }) {
  return (
    <article className={`dash-news-lead ${reducedMotion ? "" : "dt-rise-in"}`}>
      {item.image_url && <AuthenticatedImage src={item.image_url} alt={item.alt_text || ""} className="dash-news-media" />}
      <div className="dash-news-overlay" aria-hidden="true" />
      <div className="dash-news-body">
          <p className="dash-news-date">
            {formatNewsDate(item.published_at)}
          </p>
          <RichText
            as="h3"
            html={item.title}
            className="dt-rich mt-2 max-w-3xl text-2xl font-bold leading-tight text-white sm:text-3xl"
          />
          {item.subtitle && (
            <RichText
              as="p"
              html={item.subtitle}
              className="dt-rich dash-news-summary mt-2 max-w-2xl text-sm leading-relaxed text-white/80"
            />
          )}
          {item.cta_label && item.cta_url && (
            <a
              href={item.cta_url}
              target="_blank"
              rel="noreferrer"
              className="dash-news-link"
            >
              {item.cta_label} <span aria-hidden="true">↗</span>
            </a>
          )}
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
      className={`dash-news-support ${reducedMotion ? "" : "dt-rise-in"}`}
      style={reducedMotion ? undefined : { animationDelay: `${delayMs}ms` }}
    >
      {item.image_url && <AuthenticatedImage src={item.image_url} alt={item.alt_text || ""} className="dash-news-media" />}
      <div className="dash-news-overlay" aria-hidden="true" />
      <div className="dash-news-body">
        <p className="dash-news-date">
          {formatNewsDate(item.published_at)}
        </p>
        <RichText
          as="h3"
          html={item.title}
          className="dt-rich mt-2 text-base font-semibold leading-snug text-white"
        />
        {item.subtitle && (
          <RichText
            as="p"
            html={item.subtitle}
            className="dt-rich dash-news-summary mt-1 text-xs leading-relaxed text-white/75"
          />
        )}
        {item.cta_label && item.cta_url && (
          <a
            href={item.cta_url}
            target="_blank"
            rel="noreferrer"
            className="dash-news-link"
          >
            {item.cta_label} <span aria-hidden="true">↗</span>
          </a>
        )}
      </div>
    </article>
  );
}

/**
 * The third hero-row column (Task 2) - a compact, plain-text (never rich
 * HTML - these are quick-scan title+date rows, not editorial copy)
 * title+date list for the 1-2 stories that don't earn a full image card.
 * Every remaining item beyond this always gets a real image card in
 * NewsEditorialGrid's .dash-news-grid below, never demoted further.
 */
function NewsLatestList({ items }: { items: Announcement[] }) {
  return (
    <aside aria-label="Latest news" className="dash-news-latest-list">
      <div className="dash-news-latest-list-head">
        <h3 className="text-sm font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-secondary)" }}>Latest</h3>
      </div>
      <ul className="dash-news-latest-list-items">
        {items.map((item) => (
          <li key={item.id} className="dash-news-latest-list-item">
            {item.cta_url ? (
              <a href={item.cta_url} target="_blank" rel="noreferrer" className="block hover:underline">
                <p className="text-sm font-medium" style={{ color: "var(--dt-text-primary)" }}>
                  {richTextToPlain(item.title)}
                </p>
              </a>
            ) : (
              <p className="text-sm font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {richTextToPlain(item.title)}
              </p>
            )}
            <p className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
              {formatNewsDate(item.published_at)}
            </p>
          </li>
        ))}
      </ul>
    </aside>
  );
}

/**
 * Label bucket is role-derived (me.client_scope_kind), never cardinality-
 * derived - a Client Manager with several relationships still gets the
 * "client" wording, never "Assigned Clients" (which is Diji CS-only).
 * Returns null when the card adds no value (a single-client "client"-kind
 * user) rather than a redundant "1 total client" card. A Business Partner
 * ("employee" kind) always gets a card - even a distinct-represented-
 * client count of 0 is shown explicitly (an empty state, never a hidden
 * card) since visible_client_count alone would always read 0 for a BP by
 * design (see me.represented_client_count's own docstring).
 */
function clientCountCardLabel(me: Me): string | null {
  switch (me.client_scope_kind) {
    case "all":
      return "Total clients";
    case "assigned":
      return "Assigned Clients";
    case "employee":
      return "Represented Clients";
    case "client":
    default:
      return me.visible_client_count === 1 ? null : "Client(s) you have access to";
  }
}

/**
 * The count shown by the Total Clients card - visible_client_count for
 * every direct-relationship role, but represented_client_count (distinct
 * CURRENT clients among the BP's own scoped employees - contextual only,
 * never an authorization grant) for a Business Partner, whose
 * visible_client_count is always 0 by design.
 */
function clientCountCardValue(me: Me): number {
  return me.client_scope_kind === "employee" ? me.represented_client_count : me.visible_client_count;
}

function SummaryCard({
  value,
  label,
  icon,
  action,
  isLink,
  accent,
  delayIndex = 0,
}: {
  value: number | string;
  label: string;
  icon: string;
  action?: string;
  isLink?: boolean;
  accent?: string;
  delayIndex?: number;
}) {
  return (
    <div
      className={`dt-card dash-summary-card ${isLink ? "cursor-pointer" : ""}`}
      style={{ "--card-accent": accent ?? "#f97316", animationDelay: `${delayIndex * 60}ms` } as React.CSSProperties}
    >
      <div className="flex items-center justify-between">
        <p className="text-2xl font-bold" style={{ color: "var(--dt-text-primary)" }}>
          {value}
        </p>
        <span aria-hidden="true" className="dash-summary-icon text-base">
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

