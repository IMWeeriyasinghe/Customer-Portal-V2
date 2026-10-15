"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useAuthContext } from "@/lib/AuthContext";
import { api, ApiError, type Holiday } from "@/lib/api";
import { AuthErrorState } from "./AuthErrorState";
import { EmptyState, ErrorState } from "./ui/EmptyState";
import { SkeletonBlock } from "./ui/Skeleton";

/**
 * Sri Lanka public-holiday calendar (docs/qa/CALENDAR_PARITY.md). Legacy
 * (dt.calendar.js) fetched a raw ICS feed directly from the browser via a
 * Power Automate URL with a hardcoded live SAS signature - a secret
 * shipped to every visitor. V2 moves that fetch server-side
 * (GET /api/v1/calendar/holidays); the browser only ever sees parsed,
 * filtered JSON. Month-grid view, legend, prev/next/today navigation,
 * an "Upcoming" list with bidirectional cross-highlighting, and a
 * client-side ICS export all reproduce legacy's real UI/workflow from
 * data already loaded for the displayed year - no donut charts or
 * cross-team aggregation exist in legacy's Calendar tab (that's Leave's
 * MI dashboard, a separate module), so none are added here either.
 */

const CATEGORY_COLORS: Record<string, { bg: string; border: string; dot: string }> = {
  poya: { bg: "#fef3c7", border: "#f59e0b", dot: "#f59e0b" },
  independence: { bg: "#dbeafe", border: "#2563eb", dot: "#2563eb" },
  religious: { bg: "#e9d5ff", border: "#9333ea", dot: "#9333ea" },
  newyear: { bg: "#d1fae5", border: "#059669", dot: "#059669" },
  cultural: { bg: "#fed7aa", border: "#ea580c", dot: "#ea580c" },
  christmas: { bg: "#fecaca", border: "#dc2626", dot: "#dc2626" },
  other: { bg: "#e5e7eb", border: "#6b7280", dot: "#6b7280" },
};

const CATEGORY_LABELS: Record<string, string> = {
  poya: "Poya / Vesak",
  independence: "National",
  religious: "Religious",
  newyear: "New Year",
  cultural: "Cultural",
  christmas: "Christmas",
  other: "Other",
};

const DOW_LABELS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// Presentation-only "alive" treatment (mirrors DashboardView/LeaveView/
// StaffTable's scoped style constants). Deliberately does NOT touch the
// month grid, the highlightKey cross-highlight timing, or any cell's
// data/aria content - only a one-time entrance on mount, hover/focus
// polish, and a restrained "today" indicator ring, none of which alter
// reading of the holiday data itself.
const CALENDAR_UI_STYLES = `
  .calendar-alive { position: relative; }

  .calendar-alive .cal-hero {
    position: relative;
    overflow: hidden;
    padding: 1.1rem 1.4rem;
    border: 1px solid rgba(249, 115, 22, .16);
    border-radius: 1.1rem;
    background:
      radial-gradient(circle at 92% 12%, rgba(251, 191, 36, .18), transparent 16rem),
      linear-gradient(120deg, rgba(255,255,255,.97), rgba(255,247,237,.92));
  }
  .calendar-alive .cal-kicker {
    display: inline-flex;
    align-items: center;
    gap: .4rem;
    color: #c2410c;
    font-size: .66rem;
    font-weight: 800;
    letter-spacing: .14em;
    text-transform: uppercase;
  }
  .calendar-alive .cal-kicker-dot {
    width: .42rem;
    height: .42rem;
    border-radius: 999px;
    background: #f97316;
    box-shadow: 0 0 0 0 rgba(249,115,22,.35);
    animation: cal-pulse 2.6s ease-out infinite;
  }

  .calendar-alive .dt-card { animation: cal-rise 500ms both; }
  .calendar-alive .cal-nav-btn { transition: transform 160ms ease, box-shadow 160ms ease, background 160ms ease; }
  .calendar-alive .cal-nav-btn:hover { transform: translateY(-2px); }

  .calendar-alive .cal-cell { transition: transform 140ms ease, box-shadow 140ms ease; }
  .calendar-alive .cal-cell:not(:disabled):hover { box-shadow: 0 4px 12px rgba(88,40,14,.12); }
  .calendar-alive .cal-cell:focus-visible {
    outline: 2px solid #f97316;
    outline-offset: 1px;
  }
  .calendar-alive .cal-today-ring {
    position: absolute;
    inset: -2px;
    border-radius: .5rem;
    border: 1.5px solid #2563eb;
    pointer-events: none;
    animation: cal-today-pulse 2.4s ease-in-out infinite;
  }

  .calendar-alive .cal-list-item { transition: transform 140ms ease, box-shadow 140ms ease; }
  .calendar-alive .cal-list-item:hover { transform: translateX(2px); }

  @keyframes cal-pulse { 70%, 100% { box-shadow: 0 0 0 7px rgba(249,115,22,0); } }
  @keyframes cal-rise { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }
  @keyframes cal-today-pulse {
    0%, 100% { opacity: .55; }
    50% { opacity: 1; }
  }

  @media (prefers-reduced-motion: reduce) {
    .calendar-alive *, .calendar-alive *::before, .calendar-alive *::after {
      animation-duration: .01ms !important;
      animation-iteration-count: 1 !important;
      transition-duration: .01ms !important;
    }
  }
`;

function toDateKey(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

function formatLongDate(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  return d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", year: "numeric" });
}

function formatFetchedAt(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function isWeekend(d: Date): boolean {
  const day = d.getDay();
  return day === 0 || day === 6;
}

/** Builds a Monday-first 6-week grid (42 cells) covering the given month, matching legacy's grid math. */
function buildMonthGrid(year: number, month: number): Date[] {
  const firstOfMonth = new Date(year, month, 1);
  const firstWeekday = (firstOfMonth.getDay() + 6) % 7; // Mon=0..Sun=6
  const start = new Date(year, month, 1 - firstWeekday);
  return Array.from({ length: 42 }, (_, i) => new Date(start.getFullYear(), start.getMonth(), start.getDate() + i));
}

function buildIcsExport(holidays: Holiday[]): string {
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Diji Customer Portal//Calendar//EN"];
  for (const h of holidays) {
    const dateCompact = h.date.replaceAll("-", "");
    const uid = `dt-holiday-${dateCompact}-${h.name.toLowerCase().replaceAll(/[^a-z0-9]+/g, "-")}`;
    lines.push(
      "BEGIN:VEVENT",
      `UID:${uid}`,
      `DTSTART;VALUE=DATE:${dateCompact}`,
      `SUMMARY:${h.name.replaceAll(",", "\\,")}`,
      "END:VEVENT"
    );
  }
  lines.push("END:VCALENDAR");
  return lines.join("\r\n");
}

export function CalendarView() {
  const { headers, loading: authLoading, mode, selectDevIdentity } = useAuthContext();

  const today = useMemo(() => new Date(), []);
  const [viewYear, setViewYear] = useState(today.getFullYear());
  const [viewMonth, setViewMonth] = useState(today.getMonth());

  const [holidays, setHolidays] = useState<Holiday[] | null>(null);
  const [configured, setConfigured] = useState(true);
  const [fetchedAt, setFetchedAt] = useState<string | null>(null);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [highlightKey, setHighlightKey] = useState<string | null>(null);
  const listRefs = useRef<Record<string, HTMLLIElement | null>>({});
  const cellRefs = useRef<Record<string, HTMLButtonElement | null>>({});

  useEffect(() => {
    if (authLoading || !headers) return;
    let cancelled = false;
    setLoading(true);
    setFetchError(null);
    setAuthError(null);
    api
      .getCalendarHolidays(headers, viewYear)
      .then((result) => {
        if (cancelled) return;
        setConfigured(result.configured);
        setHolidays(result.holidays);
        setFetchError(result.error);
        setFetchedAt(result.fetched_at);
      })
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof ApiError && err.status === 401) {
          setAuthError(err);
        } else {
          setFetchError(err instanceof ApiError ? err.message : "Could not load the holiday calendar");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [headers, authLoading, viewYear, reloadKey]);

  const byDate = useMemo(() => {
    const map = new Map<string, Holiday[]>();
    for (const h of holidays ?? []) {
      const list = map.get(h.date) ?? [];
      list.push(h);
      map.set(h.date, list);
    }
    return map;
  }, [holidays]);

  const grid = useMemo(() => buildMonthGrid(viewYear, viewMonth), [viewYear, viewMonth]);
  const monthLabel = new Date(viewYear, viewMonth, 1).toLocaleDateString("en-US", { month: "long", year: "numeric" });
  const todayKey = toDateKey(today);

  function changeMonth(delta: number) {
    let m = viewMonth + delta;
    let y = viewYear;
    if (m < 0) {
      m = 11;
      y -= 1;
    } else if (m > 11) {
      m = 0;
      y += 1;
    }
    setViewMonth(m);
    setViewYear(y);
  }

  function goToday() {
    setViewYear(today.getFullYear());
    setViewMonth(today.getMonth());
  }

  function highlightAndScroll(key: string, refs: React.RefObject<Record<string, HTMLElement | null>>) {
    setHighlightKey(key);
    refs.current[key]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
    window.setTimeout(() => setHighlightKey((cur) => (cur === key ? null : cur)), 1200);
  }

  function onCellClick(date: Date, dayHolidays: Holiday[]) {
    if (dayHolidays.length === 0) return;
    const key = toDateKey(date);
    highlightAndScroll(key, listRefs as unknown as React.RefObject<Record<string, HTMLElement | null>>);
  }

  function onListItemClick(h: Holiday) {
    const d = new Date(`${h.date}T00:00:00`);
    setViewYear(d.getFullYear());
    setViewMonth(d.getMonth());
    highlightAndScroll(h.date, cellRefs as unknown as React.RefObject<Record<string, HTMLElement | null>>);
  }

  function onExport() {
    const yearHolidays = (holidays ?? []).filter((h) => h.date.startsWith(String(viewYear)));
    if (yearHolidays.length === 0) {
      window.alert(`No public holidays found for ${viewYear}`);
      return;
    }
    const ics = buildIcsExport(yearHolidays);
    const blob = new Blob([ics], { type: "text/calendar;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `SriLankaPublicHolidays_${viewYear}.ics`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  }

  if (authLoading) {
    return <div className="mx-auto max-w-[1600px] px-4 py-10 sm:px-6" />;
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

  return (
    <div className="calendar-alive mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <style>{CALENDAR_UI_STYLES}</style>
      <div className="cal-hero">
        <p className="cal-kicker">
          <span className="cal-kicker-dot" aria-hidden="true" /> Working calendar
        </p>
        <h1 className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Sri Lanka Public Holiday Calendar
        </h1>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Showing public holidays configured for the portal&apos;s private-sector working calendar.
        </p>
        {fetchedAt && !loading && !fetchError && (
          <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Loaded from the configured public holiday feed · {formatFetchedAt(fetchedAt)}
          </p>
        )}
      </div>

      {loading ? (
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="lg:col-span-2">
            <SkeletonBlock className="h-96 w-full" />
          </div>
          <SkeletonBlock className="h-64 w-full" />
        </div>
      ) : fetchError ? (
        <div className="mt-4">
          <ErrorState message={fetchError} onRetry={() => setReloadKey((k) => k + 1)} />
        </div>
      ) : !configured ? (
        <div className="mt-6">
          <EmptyState
            title="Public holiday calendar is not configured in this environment."
            subtitle="An administrator needs to set the holiday feed URL in the server configuration."
          />
        </div>
      ) : (
        <div className="mt-4 grid grid-cols-1 gap-4 lg:grid-cols-3">
          <div className="dt-card p-4 lg:col-span-2">
            <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b pb-3 text-xs" style={{ borderColor: "var(--dt-border-base)" }}>
              {Object.entries(CATEGORY_LABELS).map(([key, label]) => (
                <span key={key} className="flex items-center gap-1.5" style={{ color: "var(--dt-text-muted)" }}>
                  <span
                    aria-hidden="true"
                    className="inline-block h-2.5 w-2.5 rounded-full"
                    style={{ background: CATEGORY_COLORS[key].dot }}
                  />
                  {label}
                </span>
              ))}
              <span className="flex items-center gap-1.5" style={{ color: "var(--dt-text-muted)" }}>
                <span aria-hidden="true" className="inline-block h-2.5 w-2.5 rounded-full" style={{ background: "#be123c" }} />
                Weekend
              </span>
            </div>

            <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                {monthLabel}
              </h2>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => changeMonth(-1)}
                  className={navBtnCls}
                  style={{ borderColor: "var(--dt-border-medium)" }}
                  aria-label="Previous month"
                >
                  ← Prev
                </button>
                <button type="button" onClick={goToday} className={primaryBtnCls}>
                  Today
                </button>
                <button
                  type="button"
                  onClick={() => changeMonth(1)}
                  className={navBtnCls}
                  style={{ borderColor: "var(--dt-border-medium)" }}
                  aria-label="Next month"
                >
                  Next →
                </button>
                <button
                  type="button"
                  onClick={() => setReloadKey((k) => k + 1)}
                  className={linkBtnCls}
                  style={{ color: "var(--dt-text-secondary)" }}
                >
                  ↻ Refresh
                </button>
              </div>
            </div>

            <div className="mt-3 grid grid-cols-7 gap-1 text-center text-xs font-semibold" style={{ color: "var(--dt-text-muted)" }}>
              {DOW_LABELS.map((d) => (
                <div key={d} className="py-1">
                  {d}
                </div>
              ))}
            </div>
            <div className="grid grid-cols-7 gap-1">
              {grid.map((date) => {
                const key = toDateKey(date);
                const dayHolidays = byDate.get(key) ?? [];
                const inMonth = date.getMonth() === viewMonth;
                const isToday = key === todayKey;
                const weekend = isWeekend(date);
                const primary = dayHolidays[0];
                return (
                  <button
                    key={key}
                    type="button"
                    ref={(el) => {
                      cellRefs.current[key] = el;
                    }}
                    onClick={() => onCellClick(date, dayHolidays)}
                    disabled={dayHolidays.length === 0}
                    title={dayHolidays.map((h) => h.name).join(", ") || undefined}
                    aria-label={
                      dayHolidays.length > 0
                        ? `${formatLongDate(key)}: ${dayHolidays
                            .map((h) => `${h.name} (${CATEGORY_LABELS[h.category] ?? "Other"})`)
                            .join(", ")}`
                        : formatLongDate(key)
                    }
                    className="cal-cell relative flex h-14 flex-col items-center justify-start rounded-md border p-1 text-xs transition-colors disabled:cursor-default sm:h-16"
                    style={{
                      borderColor: isToday ? "#2563eb" : "var(--dt-border-base)",
                      background: highlightKey === key ? "#fef9c3" : primary ? CATEGORY_COLORS[primary.category]?.bg : weekend ? "#fff1f2" : "white",
                      opacity: inMonth ? 1 : 0.4,
                    }}
                  >
                    {isToday && <span className="cal-today-ring" aria-hidden="true" />}
                    <span className="font-medium" style={{ color: isToday ? "#2563eb" : "var(--dt-text-primary)" }}>
                      {date.getDate()}
                    </span>
                    {dayHolidays.length > 1 && (
                      <span className="absolute right-1 top-1 text-[10px]" style={{ color: "var(--dt-text-muted)" }}>
                        +{dayHolidays.length - 1}
                      </span>
                    )}
                    {dayHolidays.length > 0 && (
                      <span className="mt-auto flex gap-0.5 pb-0.5">
                        {dayHolidays.slice(0, 4).map((h, i) => (
                          <span
                            key={i}
                            aria-hidden="true"
                            className="h-1.5 w-1.5 rounded-full"
                            style={{ background: CATEGORY_COLORS[h.category]?.dot ?? CATEGORY_COLORS.other.dot }}
                          />
                        ))}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="space-y-4">
            <div className="dt-card p-4">
              <h2 className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                Upcoming public holidays
              </h2>
              {(holidays ?? []).length === 0 ? (
                <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
                  No public holidays found for {viewYear}.
                </p>
              ) : (
                <ul className="mt-2 max-h-96 space-y-1.5 overflow-y-auto">
                  {(holidays ?? []).map((h) => (
                    <li
                      key={`${h.date}-${h.name}`}
                      ref={(el) => {
                        listRefs.current[h.date] = el;
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => onListItemClick(h)}
                        className="cal-list-item w-full rounded-md border-l-4 px-3 py-2 text-left text-sm transition-colors"
                        style={{
                          borderLeftColor: CATEGORY_COLORS[h.category]?.border ?? CATEGORY_COLORS.other.border,
                          background: highlightKey === h.date ? "#fef9c3" : CATEGORY_COLORS[h.category]?.bg ?? "var(--dt-surface-50)",
                        }}
                      >
                        <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                          {h.name}
                        </p>
                        <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                          {formatLongDate(h.date)}
                        </p>
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            <div className="dt-card p-4">
              <h2 className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                Export
              </h2>
              <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                Download {viewYear}&apos;s public holidays as an ICS file.
              </p>
              <button type="button" onClick={onExport} className={`${primaryBtnCls} mt-3 w-full`}>
                📅 Download ICS
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const navBtnCls =
  "cal-nav-btn rounded-md border px-3 py-1.5 text-sm font-medium transition-colors hover:bg-[var(--dt-surface-50)]";
const primaryBtnCls = "cal-nav-btn rounded-md px-3 py-1.5 text-sm font-medium text-white bg-[var(--dt-brand-red)]";
const linkBtnCls = "px-2 py-1.5 text-sm underline";
