"use client";

import { useEffect, useState } from "react";

import {
  api,
  ApiError,
  auditRoleKey,
  roleLabel,
  type AdminUser,
  type AuditCategory,
  type AuditTimelineEntry,
  type AuditTimelinePage,
  type AuthHeaders,
} from "@/lib/api";
import { formatTimestamp } from "@/lib/datetime";

import {
  ActorLabel,
  Field,
  filterOutlineBtnCls,
  formatDurationSeconds,
  friendlyMode,
  friendlySource,
  friendlyStatus,
  selectCls,
  statusBadgeCls,
  Table,
  WidgetError,
} from "./adminShared";
import { Combobox, type ComboboxOption } from "../ui/Combobox";
import { Pagination } from "../ui/Pagination";

export const AUDIT_CATEGORY_TABS: { key: AuditCategory | "all"; label: string }[] = [
  { key: "all", label: "All Activity" },
  { key: "sessions", label: "Sessions & sign-in" },
  { key: "users_access", label: "Users & Access" },
  { key: "sync_operations", label: "Sync & Operations" },
  { key: "dashboard_content", label: "Dashboard Content" },
];

// Coarser client-side sub-grouping of the Users & Access category's ~33
// action kinds into 7 human labels, purely for the in-tab "Event type"
// filter - not a UI category of its own (see the investigation report
// §2.2/§2.6). Sent to the server as an exact-match `action` filter, so it
// still applies to the caller's FULL authorized history, not just the
// currently-loaded page.
export const USERS_ACCESS_EVENT_TYPES: { label: string; actions: string[] }[] = [
  {
    label: "Role & Permission",
    actions: ["role.granted", "role.revoked", "user.portal_admin_granted", "user.portal_admin_revoked"],
  },
  {
    label: "Access & Relationships",
    actions: [
      "user_client_assignment.grant", "user_client_assignment.revoke",
      "manager_employee_assignment.grant", "manager_employee_assignment.revoke",
    ],
  },
  {
    label: "Preassignments",
    actions: ["preassignment.create", "preassignment.approved", "preassignment.rejected", "preassignment.reopen", "preassignment.convert"],
  },
  { label: "Impersonation", actions: ["view_as.start", "view_as.end", "view_as.expired"] },
  {
    label: "Derived Access",
    actions: [
      "derived_access.create", "derived_access.reactivate", "derived_access.revoke",
      "derived_access.suppress", "derived_access.unsuppress", "derived_access.reconciliation_failed",
      "derived_access_config.activate", "derived_access_config.pause", "derived_access_config.emergency_rollback",
      "derived_access_config.auto_maintenance_enabled", "derived_access_config.auto_maintenance_disabled",
    ],
  },
  {
    label: "Identity & Account",
    actions: ["user.activate", "user.deactivate", "user.owner_protection_enforced", "identity.email_updated", "identity.duplicate_email_detected", "employee.purge"],
  },
  { label: "Data Explorer", actions: ["data_explorer.view"] },
];

/** Short "what kind of access event is this" label for the Users & Access
 *  tab's Role/Access-type column - role.granted/.revoked show the actual
 *  role name (reusing the existing auditRoleKey/roleLabel from PR #21);
 *  everything else shows which USERS_ACCESS_EVENT_TYPES group it belongs
 *  to, falling back to a generic humanized prefix for anything unmapped
 *  (never blank, never a raw action key). */
export function accessTypeLabel(entry: AuditTimelineEntry): string {
  const roleKey = auditRoleKey(entry);
  if (roleKey) return roleLabel(roleKey);
  if (!entry.action) return "—";
  const group = USERS_ACCESS_EVENT_TYPES.find((g) => g.actions.includes(entry.action!));
  if (group) return group.label;
  return entry.action.split(".")[0].replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

export const AUDIT_PAGE_SIZE = 50;

/**
 * Audit History - category tabs (All Activity / Users & Access / Sync &
 * Operations / Dashboard Content) over GET /admin/audit-timeline, replacing
 * the old single always-em-dash-heavy table. Self-contained state/fetch
 * (same pattern as DataExplorerSection below) so it only loads once this
 * tab is open, and re-fetches server-side on every filter/page change -
 * category, actor, date range and search are all applied by the API, never
 * just a client-side slice of an earlier, differently-filtered fetch (see
 * the investigation report §2.5 for why that distinction matters here).
 *
 * The operational_audit.view/security_audit.view permission split is
 * enforced entirely server-side and transparently to this component - it
 * only ever renders whatever rows the API actually returns.
 */
export function AuditHistorySection({
  headers,
  users,
  active,
}: {
  headers: AuthHeaders;
  users: AdminUser[];
  active: boolean;
}) {
  const [tab, setTab] = useState<AuditCategory | "all">("all");
  const [search, setSearch] = useState("");
  const [actorId, setActorId] = useState("");
  // Soft 12-month default searchable window (retention policy). An authorised
  // administrator can widen it by clearing the "From" date - older records are
  // retained and remain accessible, nothing is deleted.
  const [since, setSince] = useState<string>(() => {
    const d = new Date();
    d.setMonth(d.getMonth() - 12);
    return d.toISOString().slice(0, 10);
  });
  const [until, setUntil] = useState("");
  const [sortOrder, setSortOrder] = useState<"desc" | "asc">("desc");
  // Server column sort (plan §10). "timestamp" is the default keyset order;
  // action / actor / category fall back to server-side offset sort.
  const [sortCol, setSortCol] = useState<"timestamp" | "action" | "actor" | "category">("timestamp");
  const [eventType, setEventType] = useState(""); // USERS_ACCESS_EVENT_TYPES label, "" = all
  // Sync & Operations-only, client-side (no server column to filter these
  // cheaply against for both real and synthesized rows in one query).
  const [statusFilter, setStatusFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [modeFilter, setModeFilter] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<AuditTimelinePage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);

  function resetFilters() {
    setSearch("");
    setActorId("");
    setSince("");
    setUntil("");
    setEventType("");
    setStatusFilter("");
    setSourceFilter("");
    setModeFilter("");
    setSortCol("timestamp");
    setSortOrder("desc");
    setPage(1);
  }

  useEffect(() => {
    if (!active || !headers) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    const eventTypeActions = USERS_ACCESS_EVENT_TYPES.find((g) => g.label === eventType)?.actions;
    api
      .listAuditTimeline(headers, {
        category: tab === "all" ? undefined : tab,
        action: tab === "users_access" && eventTypeActions ? eventTypeActions : undefined,
        actor_user_id: actorId || undefined,
        since: since ? new Date(since).toISOString() : undefined,
        until: until ? new Date(until + "T23:59:59").toISOString() : undefined,
        q: search.trim() || undefined,
        sort: sortCol,
        dir: sortOrder,
        page,
        page_size: AUDIT_PAGE_SIZE,
      })
      .then((res) => {
        if (cancelled) return;
        // The server now returns the page already ordered by
        // (sortCol, dir); no client-side re-sort.
        setData(res);
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load the audit history.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [active, headers, tab, search, actorId, since, until, eventType, page, sortCol, sortOrder, retryTick]);

  const visibleEntries = (data?.entries ?? []).filter((e) => {
    if (tab !== "sync_operations") return true;
    if (statusFilter && e.status !== statusFilter) return false;
    if (sourceFilter && e.source !== sourceFilter) return false;
    if (modeFilter && e.mode !== modeFilter) return false;
    return true;
  });

  const hasActiveFilters = !!(search || actorId || since || until || eventType || statusFilter || sourceFilter || modeFilter);
  const totalPages = data ? Math.max(1, Math.ceil(data.total / AUDIT_PAGE_SIZE)) : 1;
  const auditSortKey: Record<string, "timestamp" | "action" | "actor" | "category" | undefined> = {
    When: "timestamp", Actor: "actor", Category: "category", Action: "action",
  };
  const renderAuditHeader = (header: string) => {
    const key = auditSortKey[header];
    if (!key) return header;
    const activeSort = sortCol === key;
    return (
      <button type="button" className="inline-flex cursor-pointer items-center gap-1 font-semibold hover:text-orange-700" aria-label={`Sort by ${header}`} onClick={() => { setPage(1); if (activeSort) setSortOrder((v) => v === "asc" ? "desc" : "asc"); else { setSortCol(key); setSortOrder(key === "timestamp" ? "desc" : "asc"); } }}>
        {header}<span aria-hidden className="text-[10px]" style={{ opacity: activeSort ? 1 : .35 }}>{activeSort ? (sortOrder === "asc" ? "▲" : "▼") : "▲▼"}</span>
      </button>
    );
  };
  const actorOptions: ComboboxOption[] = [
    { value: "", label: "All actors" },
    ...users.map((u) => ({ value: u.id, label: u.display_name || u.email, sublabel: u.email })),
  ];

  function columnsFor(category: AuditCategory | "all"): string[] {
    if (category === "sync_operations") return ["When", "Actor", "Source", "Mode", "Status", "Duration", "Target"];
    if (category === "dashboard_content") return ["When", "Actor", "Action", "Target"];
    if (category === "users_access") return ["When", "Actor", "Action", "Role / Access type", "Target"];
    return ["When", "Actor", "Category", "Action", "Target"];
  }

  function rowFor(entry: AuditTimelineEntry): React.ReactNode[] {
    const when = <span key="ts" className="whitespace-nowrap">{formatTimestamp(entry.timestamp)}</span>;
    const actor = <ActorLabel key="actor" actorType={entry.actor_type} label={entry.actor_label} />;
    const target = entry.target_label ?? (entry.target_type ? `${entry.target_type}:${entry.target_id}` : "—");
    if (tab === "sync_operations") {
      return [
        when,
        actor,
        friendlySource(entry.source),
        entry.mode ? friendlyMode(entry.mode) : "—",
        entry.status ? (
          <span key="status" className={statusBadgeCls(entry.status)}>
            {friendlyStatus(entry.status)}
          </span>
        ) : (
          "—"
        ),
        formatDurationSeconds(entry.duration_seconds),
        target,
      ];
    }
    if (tab === "dashboard_content") {
      return [when, actor, entry.action_label, target];
    }
    if (tab === "users_access") {
      return [when, actor, entry.action_label, accessTypeLabel(entry), target];
    }
    const categoryLabel = AUDIT_CATEGORY_TABS.find((t) => t.key === entry.category)?.label ?? entry.category;
    return [when, actor, categoryLabel, entry.action_label, target];
  }

  return (
    <div>
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Audit history
      </h2>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Every manual admin action alongside automatic BambooHR scheduled synchronization runs.
      </p>

      <div role="tablist" aria-label="Audit history category" className="admin-nav-grid admin-audit-nav-grid mt-3">
        {AUDIT_CATEGORY_TABS.map((t) => {
          const count = data?.category_counts[t.key as AuditCategory];
          const countSuffix = t.key !== "all" && count !== undefined ? ` (${count})` : "";
          return (
            <button
              key={t.key}
              type="button"
              role="tab"
              aria-selected={tab === t.key}
              aria-label={`${t.label}${countSuffix}`}
              onClick={() => {
                setTab(t.key);
                setPage(1);
                if (t.key !== "users_access") setEventType("");
              }}
              className="admin-nav-tab flex items-center justify-center rounded-full px-3 py-1.5 text-sm font-medium"
              style={
                tab === t.key
                  ? { background: "var(--dt-pill-active-bg)", borderColor: "var(--dt-pill-active-border)", border: "1px solid", color: "var(--dt-pill-active-text)" }
                  : { color: "var(--dt-text-secondary)", border: "1px solid transparent" }
              }
            >
              <span className="truncate">
                {t.label}
                {countSuffix}
              </span>
            </button>
          );
        })}
      </div>

      <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
        {since
          ? "Showing the last 12 months by default. Older events are retained per policy — clear the “From” date to search further back."
          : "Searching the full retained history."}
      </p>

      <div className="mt-3 flex flex-wrap items-end gap-3">
        <Field label="Search">
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Action or actor…"
            aria-label="Search audit history"
            className="w-56 dt-control"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </Field>
        {/* Uses the same <Field> wrapper as every other filter in this row
            so the caption sits on the shared baseline (it previously
            hand-rolled a span with its own `mb-1`, putting it a few pixels
            out of step). The Combobox names itself to assistive tech via
            its own `label` prop, so this caption is presentational. */}
        <Field label="Actor">
          <Combobox
            label="Filter by actor"
            value={actorId}
            onChange={(v) => {
              setActorId(v);
              setPage(1);
            }}
            options={actorOptions}
            placeholder="All actors"
          />
        </Field>
        <Field label="Since">
          <input
            type="date"
            value={since}
            onChange={(e) => {
              setSince(e.target.value);
              setPage(1);
            }}
            aria-label="Audit history date range start"
            className="dt-control"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </Field>
        <Field label="Until">
          <input
            type="date"
            value={until}
            onChange={(e) => {
              setUntil(e.target.value);
              setPage(1);
            }}
            aria-label="Audit history date range end"
            className="dt-control"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </Field>
        {tab === "users_access" && (
          <Field label="Event type">
            <Combobox
              label="Filter by event type"
              value={eventType}
              onChange={(v) => {
                setEventType(v);
                setPage(1);
              }}
              options={[
                { value: "", label: "All types" },
                ...USERS_ACCESS_EVENT_TYPES.map((g) => ({ value: g.label, label: g.label })),
              ]}
              placeholder="All types"
            />
          </Field>
        )}
        {tab === "sync_operations" && (
          <>
            <Field label="Status">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by status"
                className={selectCls}
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                <option value="">All statuses</option>
                <option value="RUNNING">Running</option>
                <option value="SUCCESS">Success</option>
                <option value="FAILED">Failed</option>
              </select>
            </Field>
            <Field label="Source">
              <select
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
                aria-label="Filter by source"
                className={selectCls}
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                <option value="">All sources</option>
                <option value="scheduled">Scheduled</option>
                <option value="manual">Manual</option>
              </select>
            </Field>
            <Field label="Mode">
              <select
                value={modeFilter}
                onChange={(e) => setModeFilter(e.target.value)}
                aria-label="Filter by mode"
                className={selectCls}
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                <option value="">All modes</option>
                <option value="LIVE">Live</option>
                <option value="DRY_RUN">Dry run</option>
              </select>
            </Field>
          </>
        )}
        <Field label="Sort by">
          <select
            value={sortCol}
            onChange={(e) => {
              setPage(1);
              setSortCol(e.target.value as "timestamp" | "action" | "actor" | "category");
            }}
            aria-label="Sort column"
            className={selectCls}
            style={{ borderColor: "var(--dt-border-medium)" }}
          >
            <option value="timestamp">Time</option>
            <option value="action">Action</option>
            <option value="actor">Actor</option>
            <option value="category">Category</option>
          </select>
        </Field>
        <Field label="Order">
          <select
            value={sortOrder}
            onChange={(e) => {
              setPage(1);
              setSortOrder(e.target.value as "desc" | "asc");
            }}
            aria-label="Sort order"
            className={selectCls}
            style={{ borderColor: "var(--dt-border-medium)" }}
          >
            <option value="desc">{sortCol === "timestamp" ? "Newest first" : "Descending"}</option>
            <option value="asc">{sortCol === "timestamp" ? "Oldest first" : "Ascending"}</option>
          </select>
        </Field>
        {hasActiveFilters && (
          <button
            type="button"
            onClick={resetFilters}
            className={filterOutlineBtnCls}
          >
            Reset filters
          </button>
        )}
      </div>

      {data && (
        <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {data.total} result{data.total === 1 ? "" : "s"}
        </p>
      )}

      {error && <WidgetError message={error} onRetry={() => setRetryTick((t) => t + 1)} />}
      {loading && !data && <p className="mt-3 text-sm text-slate-500">Loading audit history…</p>}

      {(!loading || data) && !error && (
        <Table headers={columnsFor(tab)} rows={visibleEntries.map(rowFor)} emptyMessage="No audit activity yet." renderHeader={renderAuditHeader} />
      )}

      {data && totalPages > 1 && (
        <div className="mt-3">
          <Pagination page={page} totalPages={totalPages} onChange={setPage} />
        </div>
      )}
    </div>
  );
}

