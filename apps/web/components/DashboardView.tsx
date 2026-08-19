"use client";

import { useEffect, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type Dashboard, type Me } from "@/lib/api";
import { AuthErrorState } from "./AuthErrorState";

export function DashboardView() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const [heroIndex, setHeroIndex] = useState(0);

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
  }, [headers, authLoading]);

  if (authLoading || loading) {
    return <div className="mx-auto max-w-6xl px-6 py-10 text-sm text-slate-500">Loading dashboard…</div>;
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
      <div className="mx-auto max-w-6xl px-6 py-10">
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
      </div>
    );
  }

  const heroItems = dashboard?.hero ?? [];
  const heroItem = heroItems[heroIndex] ?? heroItems[0];

  return (
    <div className="mx-auto max-w-6xl px-6 py-6 sm:py-10">
      <div className="relative overflow-hidden rounded-xl p-6 text-white sm:p-8" style={{ background: "var(--dt-gradient-brand)" }}>
        <p className="text-sm uppercase tracking-wide opacity-90">Dijital Team</p>
        <h1 className="mt-1 text-xl font-bold sm:text-2xl">{heroItem?.title ?? "Welcome to the Customer Portal"}</h1>
        <p className="mt-2 max-w-xl text-white/90">
          {heroItem?.subtitle ?? "Your announcements and updates will appear here."}
        </p>

        {heroItems.length > 1 && (
          <div className="mt-4 flex gap-2" role="tablist" aria-label="Select featured announcement">
            {heroItems.map((item, index) => (
              <button
                key={item.id}
                type="button"
                role="tab"
                aria-selected={index === heroIndex}
                aria-label={`Go to slide ${index + 1}`}
                onClick={() => setHeroIndex(index)}
                className="h-2 w-2 rounded-full"
                style={{ background: index === heroIndex ? "#fff" : "rgba(255,255,255,0.4)" }}
              />
            ))}
          </div>
        )}
      </div>

      {me && (
        <section className="mt-6 grid grid-cols-1 gap-3 sm:mt-8 sm:grid-cols-2" aria-label="Your access summary">
          <div className="rounded-lg border p-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <p className="text-2xl font-bold" style={{ color: "var(--dt-text-primary)" }}>
              {me.visible_client_count}
            </p>
            <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
              {me.is_portal_admin ? "Total clients" : "Client(s) you have access to"}
            </p>
          </div>
          <div className="rounded-lg border p-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <p className="text-2xl font-bold" style={{ color: "var(--dt-text-primary)" }}>
              {me.visible_employee_count}
            </p>
            <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
              {me.is_portal_admin ? "Total employees" : "Employee(s) visible to you"}
            </p>
          </div>
        </section>
      )}

      <section className="mt-6 sm:mt-8" aria-label="News and updates">
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          News &amp; updates
        </h2>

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
              <article key={item.id} className="rounded-lg border p-4" style={{ borderColor: "var(--dt-border-base)" }}>
                <h3 className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                  {item.title}
                </h3>
                {item.subtitle && (
                  <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
                    {item.subtitle}
                  </p>
                )}
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
