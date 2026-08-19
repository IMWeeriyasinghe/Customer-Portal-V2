"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type Dashboard, type Me } from "@/lib/api";
import { AuthErrorState } from "./AuthErrorState";
import { ErrorState } from "./ui/EmptyState";
import { SkeletonBlock, SkeletonCard } from "./ui/Skeleton";

const HERO_ROTATE_MS = 8000;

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
  // hover/focus and when the tab is hidden, resumed otherwise.
  useEffect(() => {
    if (heroItems.length <= 1 || heroPaused) return;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      setHeroIndex((i) => (i + 1) % heroItems.length);
    }, HERO_ROTATE_MS);
    return () => window.clearInterval(timer);
  }, [heroItems.length, heroPaused]);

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
        className="relative mt-2 overflow-hidden rounded-xl text-white shadow-lg"
        style={{ background: heroItem?.image_url ? undefined : "var(--dt-gradient-brand)" }}
        onMouseEnter={() => setHeroPaused(true)}
        onMouseLeave={() => setHeroPaused(false)}
        onFocus={() => setHeroPaused(true)}
        onBlur={() => setHeroPaused(false)}
        role="region"
        aria-roledescription="carousel"
        aria-label="Featured announcements"
      >
        {heroItem?.image_url && (
          // eslint-disable-next-line @next/next/no-img-element -- announcement images are admin-supplied runtime URLs
          <img src={heroItem.image_url} alt="" className="absolute inset-0 h-full w-full object-cover" aria-hidden="true" />
        )}
        <div
          className="relative p-6 sm:p-8"
          style={
            heroItem?.image_url
              ? { background: "linear-gradient(to top, rgba(2,6,23,.82), rgba(2,6,23,.28) 60%, rgba(2,6,23,.05))" }
              : undefined
          }
        >
          <p className="text-sm uppercase tracking-wide opacity-90">Dijital Team</p>
          <h1 className="mt-1 text-xl font-bold sm:text-2xl">{heroItem?.title ?? "Welcome to the Customer Portal"}</h1>
          <p className="mt-2 max-w-xl text-white/90">
            {heroItem?.subtitle ?? "Your announcements and updates will appear here."}
          </p>
          {heroItem?.cta_label && heroItem.cta_url && (
            <a
              href={heroItem.cta_url}
              target="_blank"
              rel="noreferrer"
              className="mt-4 inline-flex items-center gap-1 rounded-full border border-white/70 bg-white/15 px-4 py-1.5 text-xs font-bold uppercase tracking-wide backdrop-blur-sm hover:bg-white/25"
            >
              {heroItem.cta_label} <span aria-hidden="true">↗</span>
            </a>
          )}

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
          <SummaryCard
            value={me.visible_client_count}
            label={me.is_portal_admin ? "Total clients" : "Client(s) you have access to"}
            icon="🏢"
          />
          <Link href="/staff" className="block">
            <SummaryCard
              value={me.visible_employee_count}
              label={me.is_portal_admin ? "Total employees" : "Employee(s) visible to you"}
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
          <div
            className="mt-3 rounded-lg border border-dashed p-6 text-center text-sm"
            style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-muted)" }}
          >
            No news right now. When admin posts updates, they will appear here.
          </div>
        ) : (
          <div className="mt-3 grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {dashboard.news.map((item) => (
              <article
                key={item.id}
                className="dt-card overflow-hidden transition-shadow hover:shadow-md"
              >
                {item.image_url && (
                  // eslint-disable-next-line @next/next/no-img-element -- announcement images are admin-supplied runtime URLs
                  <img src={item.image_url} alt="" className="h-32 w-full object-cover" />
                )}
                <div className="p-4">
                  <h3 className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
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
            ))}
          </div>
        )}
      </section>
    </div>
  );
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

