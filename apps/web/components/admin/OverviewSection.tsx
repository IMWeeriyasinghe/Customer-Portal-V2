"use client";

import { type ReactNode, useMemo, useState } from "react";

import {
  hasAnyPermission,
  PERMISSIONS,
  type Me,
  type OverviewSummary,
  type ViewAsSession,
} from "@/lib/api";
import { buildInfo, shaMatches } from "@/lib/config";
import { formatTimestamp } from "@/lib/datetime";

import { SkeletonBlock } from "../ui/Skeleton";

export type AdminCategoryId =
  | "overview" | "access" | "team" | "content" | "sync" | "invitations" | "impersonation" | "audit" | "explorer";

/**
 * Deep-link from an Overview widget to a Management tab, optionally with a
 * filter/sub-view intent. AdminView reflects `target` into the URL query
 * string; each section reads its slice of those params (Phase 4 tables).
 */
export type OverviewGo = (cat: AdminCategoryId, target?: Record<string, string>) => void;

type Ctx = {
  summary: OverviewSummary;
  me: Me;
  viewAs: ViewAsSession | null;
  go: OverviewGo;
  permittedCategories: AdminCategoryId[];
};

type Widget = {
  id: string;
  /** Rendered only when the caller holds ANY of these permissions. */
  requires: readonly string[];
  /** Lower = higher on the page. */
  priority: number;
  span?: "full" | "half";
  /** Return null to render nothing (e.g. the server did not send this block). */
  render: (c: Ctx) => ReactNode;
};

const card = "rounded-2xl border bg-white p-4 shadow-[0_8px_24px_rgba(120,53,15,0.055)] transition-shadow hover:shadow-[0_12px_30px_rgba(120,53,15,0.09)]";
const cardStyle = { borderColor: "#eadfd8", background: "linear-gradient(145deg, #ffffff 0%, #fffdf9 100%)" };
const muted = { color: "var(--dt-text-muted)" };
const primary = { color: "var(--dt-text-primary)" };
// Amber "warn" tone as a token, not a bare hex, for design-system consistency.
const WARN_AMBER = "var(--dt-brand-orange-happy, #fcb040)";

function Dot({ tone }: { tone: "ok" | "warn" | "danger" | "muted" }) {
  const c =
    tone === "ok" ? "var(--dt-brand-green, #056839)"
    : tone === "warn" ? WARN_AMBER
    : tone === "danger" ? "var(--dt-brand-red, #bf1e2e)"
    : "var(--dt-text-muted)";
  return <span aria-hidden className="mr-1.5 inline-block h-2 w-2 rounded-full align-middle" style={{ background: c }} />;
}

/**
 * A KPI stat card with the brand gradient as a top accent. The accent is a
 * gradient *background* on the outer button with a solid inner box - NOT
 * `border-image`, which suppresses `border-radius` and left the old cards
 * square-cornered.
 */
function KpiCard({ label, value, onClick }: { label: string; value: number | string; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="dt-card block w-full rounded-lg p-0 text-left"
      style={{ background: "var(--dt-gradient-brand)", cursor: "pointer" }}
    >
      <span
        className="block rounded-[calc(0.5rem-3px)] p-3"
        style={{ marginTop: "3px", background: "var(--dt-surface-50)" }}
      >
        <span className="block text-xs font-semibold uppercase tracking-wide" style={muted}>
          {label}
        </span>
        <span className="mt-1 block text-2xl font-semibold" style={primary}>
          {value}
        </span>
      </span>
    </button>
  );
}

function RecentActivityCard({ rows, go, canOpenAudit }: {
  rows: NonNullable<OverviewSummary["audit_recent"]>;
  go: OverviewGo;
  canOpenAudit: boolean;
}) {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [direction, setDirection] = useState<"desc" | "asc">("desc");
  const categories = useMemo(
    () => Array.from(new Set(rows.map((row) => row.category).filter(Boolean))).sort(),
    [rows],
  );
  const visible = useMemo(() => {
    const needle = query.trim().toLowerCase();
    return [...rows]
      .filter((row) => !category || row.category === category)
      .filter((row) => !needle || [row.action_label, row.action, row.subject_label, row.target_label, row.actor_label]
        .some((value) => value?.toLowerCase().includes(needle)))
      .sort((a, b) => direction === "desc"
        ? Date.parse(b.created_at) - Date.parse(a.created_at)
        : Date.parse(a.created_at) - Date.parse(b.created_at));
  }, [rows, query, category, direction]);

  return (
    <div className={`${card} overflow-hidden`} style={cardStyle}>
      <div className="flex items-center justify-between gap-3">
        <H3>Recent activity</H3>
        {canOpenAudit && (
          <button type="button" onClick={() => go("audit")} className="cursor-pointer text-xs underline" style={muted}>
            Full Audit Log →
          </button>
        )}
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-[minmax(0,1fr)_auto_auto]">
        <input type="search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search activity…" aria-label="Search recent activity" className="dt-control min-w-0" />
        <select value={category} onChange={(event) => setCategory(event.target.value)} aria-label="Filter recent activity by category" className="dt-control min-w-0">
          <option value="">All activity</option>
          {categories.map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}
        </select>
        <select value={direction} onChange={(event) => setDirection(event.target.value as "asc" | "desc")} aria-label="Sort recent activity" className="dt-control min-w-0">
          <option value="desc">Newest first</option><option value="asc">Oldest first</option>
        </select>
      </div>
      {(query || category) && <button type="button" className="mt-2 cursor-pointer text-xs font-medium underline" onClick={() => { setQuery(""); setCategory(""); }}>Clear filters</button>}
      {visible.length === 0 ? (
        <p className="mt-3 text-sm" style={muted}>No recent activity matches these filters.</p>
      ) : (
        <ul className="mt-3 space-y-1.5 text-sm">
          {visible.slice(0, 8).map((entry) => (
            <li key={entry.id} className="flex items-start justify-between gap-3 rounded-xl border border-slate-100 bg-slate-50/60 px-3 py-2.5 transition-colors hover:border-orange-200 hover:bg-orange-50/40">
              <span className="min-w-0"><span className="block font-medium" style={primary}>{entry.action_label || entry.action || "activity"}{entry.subject_label ? `: ${entry.subject_label}` : ""}</span><span className="block text-xs" style={muted}>{entry.target_label ? `${entry.target_label} · ` : ""}by {entry.actor_label}</span></span>
              <span className="shrink-0 whitespace-nowrap text-xs" style={muted}>{formatTimestamp(entry.created_at)}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** A compact inline-SVG horizontal stacked bar - no charting dependency. */
function StackedBar({ parts }: { parts: { label: string; value: number; color: string }[] }) {
  const shown = parts.filter((p) => p.value > 0);
  const total = shown.reduce((s, p) => s + p.value, 0);
  if (total === 0) {
    return (
      <p className="text-sm" style={muted}>
        Nothing published.
      </p>
    );
  }
  // Precompute cumulative x offsets so nothing is mutated during render.
  const segs: { label: string; color: string; x: number; w: number }[] = [];
  shown.reduce((acc, p) => {
    const w = (p.value / total) * 100;
    segs.push({ label: p.label, color: p.color, x: acc, w });
    return acc + w;
  }, 0);
  return (
    <div>
      <svg
        viewBox="0 0 100 8"
        preserveAspectRatio="none"
        className="h-2.5 w-full overflow-hidden rounded-full"
        role="img"
        aria-label={shown.map((p) => `${p.label}: ${p.value}`).join(", ")}
      >
        {segs.map((s) => (
          <rect key={s.label} x={s.x} y={0} width={s.w} height={8} fill={s.color} />
        ))}
      </svg>
      <ul className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs" style={muted}>
        {shown.map((p) => (
          <li key={p.label} className="flex items-center gap-1">
            <span aria-hidden className="inline-block h-2 w-2 rounded-full" style={{ background: p.color }} />
            {p.label} {p.value}
          </li>
        ))}
      </ul>
    </div>
  );
}

function H3({ children }: { children: ReactNode }) {
  return (
    <p className="text-xs font-semibold uppercase tracking-wide" style={muted}>
      {children}
    </p>
  );
}

// --- widget registry ---------------------------------------------------- #

const WIDGETS: Widget[] = [
  {
    id: "alertsBand",
    requires: [],
    priority: 0,
    span: "full",
    render: ({ summary, go, permittedCategories }) => {
      if (!summary.alerts.length) return null;
      return (
        <ul className="flex flex-col gap-2" aria-label="Operational alerts">
          {summary.alerts.map((a) => {
            const tone =
              a.level === "danger"
                ? { border: "var(--dt-brand-red, #bf1e2e)", bg: "#fef2f2", fg: "#991b1b" }
                : a.level === "warn"
                  ? { border: "#f59e0b", bg: "#fffbeb", fg: "#92400e" }
                  : { border: "var(--dt-border-base)", bg: "var(--dt-surface-50)", fg: "var(--dt-text-secondary)" };
            const target = a.cta_category as AdminCategoryId | null;
            const canGo = target != null && permittedCategories.includes(target);
            return (
              <li
                key={a.code}
                role={a.level === "danger" ? "alert" : "status"}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-sm"
                style={{ borderColor: tone.border, background: tone.bg, color: tone.fg }}
              >
                <span>{a.message}</span>
                {canGo && (
                  <button
                    type="button"
                    onClick={() => go(target)}
                    className="rounded-full border px-2.5 py-0.5 text-xs font-medium"
                    style={{ borderColor: tone.border, color: tone.fg }}
                  >
                    Open →
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      );
    },
  },
  {
    id: "needsAttention",
    requires: [],
    priority: 10,
    span: "full",
    render: ({ summary, go, permittedCategories }) => {
      const items: { label: string; cat: AdminCategoryId }[] = [];
      if (summary.sync && (summary.sync.consecutive_failures >= 2 || summary.sync.last_status === "FAILED"))
        items.push({ label: "The last BambooHR synchronization failed", cat: "sync" });
      if (summary.access && summary.access.pending_preassignments > 0)
        items.push({
          label: `${summary.access.pending_preassignments} pre-assignment(s) awaiting approval`,
          cat: "team",
        });
      if (summary.derived_access && summary.derived_access.quarantined_users > 0)
        items.push({
          label: `${summary.derived_access.quarantined_users} identity(ies) quarantined from derived access`,
          cat: "access",
        });
      if (summary.content && summary.content.expired_still_active > 0)
        items.push({
          label: `${summary.content.expired_still_active} announcement(s) past their end date but still active`,
          cat: "content",
        });
      return (
        <div className={card} style={cardStyle}>
          <H3>Needs attention</H3>
          {items.length === 0 ? (
            <p className="mt-2 text-sm" style={muted}>
              Nothing needs attention.
            </p>
          ) : (
            <ul className="mt-2 space-y-1.5 text-sm">
              {items.map((it) => (
                <li key={it.label} className="flex items-center justify-between gap-3">
                  <span style={{ color: "var(--dt-text-secondary)" }}>{it.label}</span>
                  {permittedCategories.includes(it.cat) && (
                    <button type="button" onClick={() => go(it.cat)} className="shrink-0 text-xs underline" style={muted}>
                      Open →
                    </button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      );
    },
  },
  {
    id: "portalStatus",
    requires: [],
    priority: 20,
    span: "full",
    render: ({ summary }) => {
      const s = summary.status;
      const parity =
        buildInfo.gitSha && s.git_sha
          ? shaMatches(buildInfo.gitSha, s.git_sha) &&
            (!buildInfo.appVersion || buildInfo.appVersion === s.version)
          : null;
      return (
        <dl
          className="flex flex-wrap items-stretch gap-x-6 gap-y-2 rounded-lg border px-4 py-3 text-sm"
          style={cardStyle}
        >
          <div>
            <dt className="text-xs uppercase tracking-wide" style={muted}>Environment</dt>
            <dd className="font-medium" style={primary}>{(s.environment || "—").toUpperCase()}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide" style={muted}>Version</dt>
            <dd className="font-medium" style={primary}>{s.version ? `v${s.version}` : "—"}</dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide" style={muted}>Deployment</dt>
            <dd className="font-medium" style={primary}>
              <Dot tone={parity === null ? "muted" : parity ? "ok" : "danger"} />
              {parity === null ? "unknown" : parity ? "In sync" : "Mismatch"}
              {s.git_sha ? ` · ${s.git_sha.slice(0, 7)}` : ""}
            </dd>
          </div>
          <div>
            <dt className="text-xs uppercase tracking-wide" style={muted}>Migration</dt>
            <dd className="font-mono text-xs" style={{ color: "var(--dt-text-secondary)" }}>{s.migration ?? "—"}</dd>
          </div>
        </dl>
      );
    },
  },
  {
    id: "syncHealth",
    requires: [PERMISSIONS.syncView, PERMISSIONS.syncRun],
    priority: 30,
    span: "half",
    render: ({ summary, go, permittedCategories }) => {
      const sync = summary.sync;
      if (!sync) return null;
      const tone =
        sync.last_status === "SUCCESS" ? "ok"
        : sync.last_status === "FAILED" ? "danger"
        : sync.last_status === "RUNNING" ? "warn" : "muted";
      return (
        <div className={card} style={cardStyle}>
          <div className="flex items-center justify-between">
            <H3>Synchronization health</H3>
            {permittedCategories.includes("sync") && (
              <button type="button" onClick={() => go("sync")} className="text-xs underline" style={muted}>
                Data Synchronization →
              </button>
            )}
          </div>
          <p className="mt-2 font-medium" style={primary}>
            <Dot tone={tone} />
            {sync.last_status ?? "No runs yet"}
            {sync.last_mode ? ` (${sync.last_mode})` : ""}
          </p>
          <ul className="mt-1 space-y-0.5 text-xs" style={muted}>
            {sync.last_completed_at && <li>Completed {formatTimestamp(sync.last_completed_at)}</li>}
            <li>Scheduler {sync.scheduler_enabled ? "enabled" : "disabled"}</li>
            {sync.consecutive_failures > 0 && <li>{sync.consecutive_failures} consecutive failure(s)</li>}
            {Object.entries(sync.last_run_counts).slice(0, 4).map(([k, v]) => (
              <li key={k}>{k}: {v}</li>
            ))}
          </ul>
        </div>
      );
    },
  },
  {
    id: "accessKpis",
    requires: [PERMISSIONS.accessManage],
    priority: 40,
    span: "half",
    render: ({ summary, go }) => {
      const a = summary.access;
      if (!a) return null;
      return (
        <div className={card} style={cardStyle}>
          <H3>Access</H3>
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
            <KpiCard label="Active users" value={a.active_users} onClick={() => go("access", { sub: "byUser" })} />
            <KpiCard label="Active clients" value={a.active_clients} onClick={() => go("access", { sub: "relationships" })} />
            <KpiCard label="Active employees" value={a.active_employees} onClick={() => go("team")} />
            <KpiCard
              label="Pending pre-assignments"
              value={a.pending_preassignments}
              onClick={() => go("team", { sub: "preassignments", status: "PENDING" })}
            />
            {summary.direct_grant_user_count != null && (
              <KpiCard
                label="Users w/ direct grants"
                value={summary.direct_grant_user_count}
                onClick={() => go("access", { sub: "byUser", has_direct_grant: "true" })}
              />
            )}
          </div>
        </div>
      );
    },
  },
  {
    id: "relationshipsByRole",
    requires: [PERMISSIONS.accessManage],
    priority: 45,
    span: "half",
    render: ({ summary }) => {
      const r = summary.access?.relationships_by_role;
      if (!r) return null;
      const rows: [string, number][] = [
        ["Client Users", r.client_user],
        ["Client Managers (client-wide)", r.client_manager_wide],
        ["Client Managers (team-scoped)", r.client_manager_team],
        ["Diji CS", r.diji_cs],
        ["Business Partners", r.business_partner],
      ];
      return (
        <div className={card} style={cardStyle}>
          <H3>Active relationships by role</H3>
          <ul className="mt-2 space-y-1.5 text-sm">
            {rows.map(([label, n]) => (
              <li key={label} className="flex items-center justify-between">
                <span style={{ color: "var(--dt-text-secondary)" }}>{label}</span>
                <span className="font-semibold" style={primary}>{n}</span>
              </li>
            ))}
          </ul>
        </div>
      );
    },
  },
  {
    id: "derivedAccess",
    requires: [PERMISSIONS.derivedAccessView],
    priority: 55,
    span: "half",
    render: ({ summary, go, permittedCategories }) => {
      const d = summary.derived_access;
      if (!d) return null;
      return (
        <div className={card} style={cardStyle}>
          <div className="flex items-center justify-between">
            <H3>Derived access</H3>
            {permittedCategories.includes("access") && (
              <button type="button" onClick={() => go("access")} className="text-xs underline" style={muted}>
                Access →
              </button>
            )}
          </div>
          <p className="mt-2 font-medium" style={primary}>
            <Dot tone={d.phase === "ACTIVE" ? "ok" : d.phase === "PAUSED" ? "warn" : "muted"} />
            {d.display_state}
          </p>
          <ul className="mt-1 space-y-0.5 text-xs" style={muted}>
            <li>{d.active_grants} active grant(s)</li>
            {d.quarantined_users > 0 && <li>{d.quarantined_users} quarantined identity(ies)</li>}
            {d.last_reconcile_at && <li>Last reconcile {formatTimestamp(d.last_reconcile_at)}</li>}
          </ul>
        </div>
      );
    },
  },
  {
    id: "contentSummary",
    requires: [PERMISSIONS.dashboardContentView, PERMISSIONS.dashboardContentManage],
    priority: 40,
    span: "half",
    render: ({ summary, go, permittedCategories }) => {
      const c = summary.content;
      if (!c) return null;
      return (
        <div className={card} style={cardStyle}>
          <div className="flex items-center justify-between">
            <H3>Dashboard content</H3>
            {permittedCategories.includes("content") && (
              <button type="button" onClick={() => go("content")} className="text-xs underline" style={muted}>
                Manage →
              </button>
            )}
          </div>
          <div className="mt-3">
            <StackedBar
              parts={[
                { label: "Active", value: c.active, color: "var(--dt-brand-green, #056839)" },
                { label: "Scheduled", value: c.scheduled, color: "var(--dt-brand-orange, #f1592a)" },
                { label: "Expiring soon", value: c.expiring_soon, color: WARN_AMBER },
                { label: "Expired", value: c.expired, color: "var(--dt-brand-red, #bf1e2e)" },
                { label: "Inactive", value: c.inactive, color: "var(--dt-text-muted)" },
              ]}
            />
          </div>
          <p className="mt-2 text-xs" style={muted}>
            {c.hero_count} hero · {c.news_count} news
          </p>
          {c.needs_attention > 0 && (
            <button
              type="button"
              onClick={() => go("content", { status: "expired" })}
              className="mt-1 text-xs underline"
              style={{ color: "#92400e" }}
            >
              {c.needs_attention} item(s) need attention →
            </button>
          )}
        </div>
      );
    },
  },
  {
    id: "recentActivity",
    requires: [PERMISSIONS.operationalAuditView, PERMISSIONS.securityAuditView],
    priority: 70,
    span: "half",
    render: ({ summary, go, permittedCategories }) => {
      const rows = summary.audit_recent;
      if (!rows) return null;
      return <RecentActivityCard rows={rows} go={go} canOpenAudit={permittedCategories.includes("audit")} />;
    },
  },
  {
    id: "viewAsStatus",
    requires: [PERMISSIONS.impersonationUse],
    priority: 35,
    span: "half",
    render: ({ summary, viewAs, go, permittedCategories }) => {
      if (!summary.impersonation) return null;
      const active = summary.impersonation.active_target_email || viewAs?.target_email || null;
      return (
        <div className={card} style={cardStyle}>
          <div className="flex items-center justify-between">
            <H3>View-As</H3>
            {permittedCategories.includes("impersonation") && (
              <button type="button" onClick={() => go("impersonation")} className="text-xs underline" style={muted}>
                Impersonation →
              </button>
            )}
          </div>
          <p className="mt-2 font-medium" style={primary}>
            <Dot tone={active ? "warn" : "muted"} />
            {active ? `Active — ${active}` : "None active"}
          </p>
        </div>
      );
    },
  },
  {
    id: "invitationsSummary",
    requires: [PERMISSIONS.portalInvitationsManage],
    priority: 40,
    span: "half",
    render: ({ summary, go, permittedCategories }) => {
      const inv = summary.invitations;
      if (!inv) return null;
      const parts = [
        { label: "Ready", value: inv.ready_to_send, color: "var(--dt-text-secondary)" },
        { label: "Submitted", value: inv.submitted, color: "var(--dt-brand-orange, #f1592a)" },
        { label: "Logged in", value: inv.logged_in, color: "var(--dt-brand-green, #056839)" },
        { label: "Failed", value: inv.send_failed, color: "var(--dt-brand-red, #bf1e2e)" },
        { label: "Unmatched", value: inv.entra_unmatched, color: "var(--dt-brand-orange-happy, #fcb040)" },
      ];
      return (
        <div className={card} style={cardStyle}>
          <div className="flex items-center justify-between">
            <H3>Portal Invitations</H3>
            {permittedCategories.includes("invitations") && (
              <button type="button" onClick={() => go("invitations")} className="text-xs underline" style={muted}>
                Invitations →
              </button>
            )}
          </div>
          <p className="mt-2 text-sm" style={primary}>
            <span className="font-semibold">{inv.total}</span> total
          </p>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs">
            {parts.map((p) => (
              <span key={p.label} style={{ color: p.value ? p.color : "var(--dt-text-muted)" }}>
                {p.label}: <strong>{p.value}</strong>
              </span>
            ))}
          </div>
          {inv.needs_attention > 0 && permittedCategories.includes("invitations") && (
            <button
              type="button"
              onClick={() => go("invitations", { status: inv.send_failed > 0 ? "send_failed" : "entra_unmatched" })}
              className="mt-2 text-xs underline"
              style={{ color: "var(--dt-brand-red, #bf1e2e)" }}
            >
              {inv.needs_attention} need attention →
            </button>
          )}
        </div>
      );
    },
  },
  {
    id: "shortcuts",
    requires: [],
    priority: 90,
    span: "full",
    render: ({ me, go, permittedCategories }) => {
      const links: { label: string; cat: AdminCategoryId }[] = [];
      if (permittedCategories.includes("access")) links.push({ label: "Manage Access", cat: "access" });
      if (permittedCategories.includes("team")) links.push({ label: "Team Assignments", cat: "team" });
      if (hasAnyPermission(me, [PERMISSIONS.dashboardContentManage]) && permittedCategories.includes("content"))
        links.push({ label: "New announcement", cat: "content" });
      if (permittedCategories.includes("sync")) links.push({ label: "Data Synchronization", cat: "sync" });
      if (permittedCategories.includes("audit")) links.push({ label: "Audit Log", cat: "audit" });
      if (links.length === 0) return null;
      return (
        <div className="flex flex-wrap gap-2">
          {links.map((l) => (
            <button
              key={l.cat + l.label}
              type="button"
              onClick={() => go(l.cat)}
              className="rounded-full border px-3 py-1 text-xs font-medium transition-colors hover:bg-(--dt-surface-50)"
              style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-secondary)" }}
            >
              {l.label} →
            </button>
          ))}
        </div>
      );
    },
  },
];

// --- section ---------------------------------------------------------- #

export function OverviewSection({
  summary,
  loading,
  error,
  onRetry,
  me,
  viewAs,
  go,
  permittedCategories,
}: {
  summary: OverviewSummary | null;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  me: Me;
  viewAs: ViewAsSession | null;
  go: OverviewGo;
  permittedCategories: AdminCategoryId[];
}) {
  if (loading && !summary) {
    return (
      <div className="mt-3 space-y-3" role="status" aria-live="polite" aria-label="Loading the Management overview">
        <SkeletonBlock className="h-10" />
        <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
          <SkeletonBlock className="h-28" />
          <SkeletonBlock className="h-28" />
          <SkeletonBlock className="h-28" />
          <SkeletonBlock className="h-28" />
        </div>
      </div>
    );
  }
  if (error && !summary) {
    return (
      <div className="mt-3 rounded-lg border px-4 py-3 text-sm" style={cardStyle} role="alert">
        <p style={{ color: "var(--dt-text-secondary)" }}>{error}</p>
        <button type="button" onClick={onRetry} className="mt-2 text-xs underline" style={muted}>
          Retry
        </button>
      </div>
    );
  }
  if (!summary) return null;

  const ctx: Ctx = { summary, me, viewAs, go, permittedCategories };
  const visible = WIDGETS.filter(
    (w) => w.requires.length === 0 || hasAnyPermission(me, w.requires),
  ).sort((a, b) => a.priority - b.priority);

  const fulls = visible.filter((w) => w.span !== "half");
  const halves = visible.filter((w) => w.span === "half");

  return (
    <div className="admin-alive mt-4 space-y-4 rounded-[1.25rem] bg-[radial-gradient(circle_at_top_right,rgba(252,176,64,.10),transparent_30%)]">
      {fulls.map((w) => {
        const node = w.render(ctx);
        return node ? <div key={w.id}>{node}</div> : null;
      })}
      {halves.length > 0 && (
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
          {halves.map((w) => {
            const node = w.render(ctx);
            return node ? <div key={w.id}>{node}</div> : null;
          })}
        </div>
      )}
    </div>
  );
}
