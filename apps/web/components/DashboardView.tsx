"use client";

import { useEffect, useState } from "react";
import { useAccessToken } from "@/lib/useAccessToken";
import { api, ApiError, type Dashboard } from "@/lib/api";

export function DashboardView() {
  const { token, loading: tokenLoading } = useAccessToken();
  const [dashboard, setDashboard] = useState<Dashboard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (tokenLoading) return;

    let cancelled = false;

    if (!token) {
      Promise.resolve().then(() => {
        if (!cancelled) setLoading(false);
      });
      return () => {
        cancelled = true;
      };
    }

    setLoading(true);
    api
      .getDashboard(token)
      .then((data) => {
        if (cancelled) return;
        setDashboard(data);
        setError(null);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load the dashboard");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [token, tokenLoading]);

  if (tokenLoading || loading) {
    return <div className="mx-auto max-w-6xl px-6 py-10 text-sm text-slate-500">Loading dashboard…</div>;
  }

  if (error) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-10">
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
      </div>
    );
  }

  const heroItem = dashboard?.hero[0];

  return (
    <div className="mx-auto max-w-6xl px-6 py-10">
      <div className="rounded-xl p-8 text-white" style={{ background: "var(--dt-gradient-brand)" }}>
        <p className="text-sm uppercase tracking-wide opacity-90">Dijital Team</p>
        <h1 className="mt-1 text-2xl font-bold">{heroItem?.title ?? "Welcome to the Customer Portal"}</h1>
        <p className="mt-2 max-w-xl text-white/90">
          {heroItem?.subtitle ?? "Your announcements and updates will appear here."}
        </p>
      </div>

      <section className="mt-8" aria-label="News and updates">
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          News &amp; updates
        </h2>

        {!dashboard || dashboard.news.length === 0 ? (
          <div className="mt-3 rounded-lg border border-dashed p-6 text-center text-sm" style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-muted)" }}>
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
