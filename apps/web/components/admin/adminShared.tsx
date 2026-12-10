"use client";

import { useMemo, useState } from "react";

import {
  type AuthHeaders,
  api,
  ApiError,
  ASSIGNABLE_ROLES,
  roleLabel,
  type AdminUser,
  type PortalAnnouncementAdmin,
  type ViewAsCandidate,
} from "@/lib/api";
import { isRichTextEmpty, richTextToPlain } from "@/lib/richText";

import { AuthenticatedImage } from "../ui/AuthenticatedImage";
import { type ComboboxOption } from "../ui/Combobox";
import { RichText } from "../ui/RichText";
import { InlineLoader } from "./InlineLoader";

export const ASSIGNMENT_TYPES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS"];
export const MANAGER_SCOPES = ["CLIENT_WIDE", "TEAM_SCOPED"];
// DIJI_BP intentionally excluded - a preassignment can only carry a client_id_hint,
// but a Business Partner relationship targets an employee.
export const PREASSIGNMENT_ROLES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS"];

export const selectCls = "dt-control";
export const primaryBtnCls =
  "admin-primary-btn dt-btn text-white disabled:opacity-40 bg-[var(--dt-brand-red)]";
// Compact row-action confirmation button (table rows need a tighter footprint
// than the full-width form-submit primaryBtnCls above). Restrained branded
// treatment via `.dt-btn-branded --strong` (see globals.css) - a low-intensity
// Dijital Team wash, NOT the saturated `admin-primary-btn` gradient, so it does
// not fight the `.admin-alive .admin-primary-btn` !important rule. Geometry
// only here; the surface is owned by the shared class.
export const rowPrimaryBtnCls =
  "dt-btn-branded dt-btn-branded--strong inline-flex items-center justify-center gap-2 rounded-md px-3 py-1 text-xs font-medium disabled:opacity-40";
export const neutralOutlineBtnCls = "rounded-md border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700";
// The same neutral outline, but sized to --dt-control-height so it can sit
// in a filter row next to inputs/selects/comboboxes without being the one
// short element in an `items-end` line (e.g. "Reset filters").
export const filterOutlineBtnCls = "dt-btn border border-slate-300 text-slate-700";
export const destructiveOutlineBtnCls = "rounded-md border border-red-300 px-3 py-1 text-xs font-medium text-red-700";

// Uniform action area for the paired "Manage roles" / "Deactivate" row
// actions in Access & Relationships -> Users (mgmt-ux-viewas item 5). Fixes
// the previously inconsistent widths/heights: "Manage roles" carried its own
// one-off className (dt-btn-branded + ad hoc geometry) while
// Deactivate/Activate used neutralOutlineBtnCls/destructiveOutlineBtnCls,
// which have no explicit height and no shared min-width, so the two buttons
// visually mismatched whenever their labels differed in length. Functionality
// and permission checks (canManageFunctionRoles / canManage in
// UsersSection.tsx) are completely untouched - only geometry/layout classes
// live here.
//
// `userRowActionBtnCls` is composed onto each button alongside its own
// color treatment (the branded gradient for Manage roles, the destructive/
// neutral outline for Deactivate/Activate) so destructive styling for
// Deactivate is fully preserved. `w-full sm:w-[8.75rem]` makes both buttons
// equal width, stacked full-width on narrow screens and a fixed, matching
// width side by side once there is room - the parent `userRowActionsCls`
// below controls the side-by-side/stacked switch itself.
export const userRowActionBtnCls =
  "inline-flex h-8 w-full shrink-0 items-center justify-center whitespace-nowrap rounded-md px-3 text-xs font-medium transition-colors disabled:opacity-40 disabled:cursor-not-allowed sm:w-[8.75rem]";
// Wraps just the action buttons (not the loaders/retry/error text that sit
// alongside them) - column + full width below the sm breakpoint (equal-width
// stack, per spec), row + auto width at/above it (aligned side by side).
export const userRowActionsCls = "flex w-full flex-col gap-2 sm:w-auto sm:flex-row sm:items-center";

/**
 * Derived display status (Scheduled/Live/Expired/Inactive) - never
 * stored, computed from is_active + start/end date vs today, so there's
 * no second source of truth that could drift from the actual scheduling
 * fields (matches the Dashboard's own eligibility rule in
 * app/repositories/announcements.py). No separate "Draft" state exists -
 * the model has no draft/published/archived field (a deliberate scope
 * decision to avoid a redundant second status alongside is_active/dates,
 * see docs/releases/DELIVERY_STATUS.md); an admin creates an announcement already
 * either active or inactive.
 */
/**
 * Short, human-readable summary of a user's current ACTIVE client
 * relationship(s) - used to annotate the Impersonation target picker so
 * an admin can deliberately choose "a Client Manager", "a Diji CS
 * user", etc. rather than guessing from an email address alone. Never
 * a source of truth for anything - purely a display label built from
 * the same `relationships` list already rendered elsewhere on this
 * page; the actual effective scope is always computed server-side when
 * the view-as session starts. Business Partner visibility is derived (see
 * per-employee table not bulk-loaded on this page, so they're
 * deliberately not summarized here (see the section's own description).
 */
/**
 * The single shared option-builder for every admin user picker (grant
 * relationship, Impersonation target, and any future one) - UAT §7:
 * display name as the primary line, email as a muted
 * secondary line (never email-only when a real display name exists),
 * and searchable by both name and email, case-insensitive/whitespace-
 * tolerant (Combobox's own filtering already lowercases and trims).
 * `extra`, when supplied, appends a short role/relationship context
 * string onto the sublabel line (e.g. Impersonation's role summary)
 * without overcrowding the primary line.
 */
export function userPickerOptions(users: AdminUser[], extra?: (userId: string) => string): ComboboxOption[] {
  return users.map((u) => {
    const hasName = Boolean(u.display_name && u.display_name.trim() && u.display_name !== u.email);
    const context = extra?.(u.id);
    const sublabel = [hasName ? u.email : null, context].filter(Boolean).join(" · ");
    return {
      value: u.id,
      label: hasName ? u.display_name : u.email,
      sublabel: sublabel || undefined,
      searchText: `${u.display_name} ${u.email}`,
    };
  });
}

export const ROLE_BADGE_LABELS: Record<string, string> = {
  BUSINESS_PARTNER: "Business Partner",
  CLIENT_MANAGER: "Client Manager",
  CLIENT_USER: "Client User",
  DIJI_CS: "Diji CS",
  PORTAL_ADMIN: "Portal Admin",
};

// Short, role-picker help text distinguishing the two client-facing,
// non-admin relationship types (mgmt-ux-viewas item 2 - investigated
// whether Client User is redundant with a client-wide Client Manager:
// both currently resolve to the identical client-wide data scope in
// compute_scope(), by deliberate, documented design - see
// docs/architecture/ROLE_RELATIONSHIP_ARCHITECTURE.md's role table - a Client User is
// intentionally a client-wide, non-manager contact, not a narrower or
// broader variant of Client Manager. This was preserved unchanged; only
// the admin-facing copy was added so the distinction reads as intentional
// rather than apparently redundant).
export const ASSIGNMENT_TYPE_HELP: Record<string, string> = {
  CLIENT_USER:
    "A client-side contact with read access across the whole client - never a manager, and cannot be narrowed to a specific team.",
  CLIENT_MANAGER:
    "A client-side manager. Choose Client-wide for the whole client, or Team-scoped to limit them to specific employees.",
  DIJI_CS: "An internal Dijital Team Customer Success contact, scoped to this client like Client User.",
};

export const INELIGIBLE_REASON_LABELS: Record<string, string> = {
  blank_or_malformed_email: "invalid email",
  ambiguous_identity: "email matches more than one identity",
  portal_admin_preview_unsupported: "Portal Admin preview is not supported before first login",
  no_effective_scope: "no eligible Business Partner, Client Manager, or pre-assigned access",
  inactive: "account is deactivated",
  quarantined: "identity is currently quarantined",
};

export function ineligibleReasonLabel(reason: string | null): string {
  if (!reason) return "not eligible";
  return INELIGIBLE_REASON_LABELS[reason] ?? reason;
}

/**
 * Task 5 - builds Combobox options from the pre-login View-As candidates
 * union (GET /admin/view-as/candidates): already-provisioned users AND
 * never-logged-in Business Partner/Client Manager/pre-assigned identities,
 * in one searchable list. Role badges and a "Not signed in yet" marker are
 * folded into the sublabel (Combobox has no per-option badge slot); an
 * ineligible candidate stays selectable (so its reason can be shown / the
 * picker never looks broken) but the submit button is disabled for it -
 * see the ineligible-reason message rendered under the field.
 */
export function viewAsCandidateOptions(candidates: ViewAsCandidate[]): ComboboxOption[] {
  return candidates.map((c) => {
    const hasName = Boolean(c.display_name && c.display_name.trim() && c.display_name !== c.email_normalized);
    const roleBadges = c.roles.map((r) => ROLE_BADGE_LABELS[r] ?? r).join(" + ");
    const parts = [
      hasName ? c.email_normalized : null,
      roleBadges || null,
      c.has_logged_in ? null : "Not signed in yet",
      c.eligible ? null : `Not eligible (${ineligibleReasonLabel(c.ineligible_reason)})`,
    ].filter(Boolean);
    return {
      value: c.email_normalized,
      label: hasName ? c.display_name! : c.email_normalized,
      sublabel: parts.join(" · ") || undefined,
      searchText: `${c.display_name ?? ""} ${c.email_normalized} ${c.roles.join(" ")}`,
    };
  });
}

export function announcementStatus(a: PortalAnnouncementAdmin): "Scheduled" | "Live" | "Expired" | "Inactive" {
  if (!a.is_active) return "Inactive";
  const today = new Date().toISOString().slice(0, 10);
  if (a.start_date && a.start_date > today) return "Scheduled";
  if (a.end_date && a.end_date < today) return "Expired";
  return "Live";
}

export function announcementStatusBadgeCls(status: ReturnType<typeof announcementStatus>): string {
  const base = "inline-block rounded-full px-2 py-0.5 text-xs font-medium";
  switch (status) {
    case "Live":
      return `${base} bg-green-100 text-green-800`;
    case "Scheduled":
      return `${base} bg-blue-100 text-blue-800`;
    case "Expired":
      return `${base} bg-slate-200 text-slate-600`;
    case "Inactive":
      return `${base} bg-amber-100 text-amber-800`;
    default:
      return `${base} bg-slate-100 text-slate-500`;
  }
}

export type AnnouncementStatus = ReturnType<typeof announcementStatus>;
export type AnnSortKey = "sort_order" | "title" | "display_area" | "status" | "start_date" | "end_date";

/**
 * Dashboard-content table: the hero/news announcements with sortable
 * headers, a text search (title + subtitle, markup stripped), and
 * area/status filters. Read-only presentation of what the API returns -
 * every mutation still goes through the parent's handlers.
 */
/**
 * `server` (optional) turns this into a server-driven table: search /
 * area / status filters, column sort and pagination all round-trip to the
 * API via a useServerTable handle, and the row list is `server.rows`.
 * Without it, the table keeps its self-contained client-side behaviour
 * (used by the adminShared unit test).
 */
type AnnouncementsServerHandle = {
  rows: PortalAnnouncementAdmin[];
  loading: boolean;
  page: number;
  totalPages: number;
  totalCount: number | null;
  q: string;
  sort: string | null;
  dir: "asc" | "desc";
  filters: Record<string, string>;
  setQ: (v: string) => void;
  setPage: (p: number) => void;
  setFilter: (k: string, v: string) => void;
  clearFilters: () => void;
  toggleSort: (col: string, opts?: { firstDir?: "asc" | "desc" }) => void;
};

export function AnnouncementsTable({
  announcements,
  statusOf,
  statusBadgeCls,
  onEdit,
  onToggleActive,
  onDelete,
  server,
  Pagination: PaginationCmp,
}: {
  announcements: PortalAnnouncementAdmin[];
  statusOf: (a: PortalAnnouncementAdmin) => AnnouncementStatus;
  statusBadgeCls: (s: AnnouncementStatus) => string;
  onEdit: (a: PortalAnnouncementAdmin) => void;
  onToggleActive: (a: PortalAnnouncementAdmin) => void;
  onDelete: (a: PortalAnnouncementAdmin) => void;
  server?: AnnouncementsServerHandle;
  Pagination?: (props: { page: number; totalPages: number; onChange: (p: number) => void }) => React.ReactNode;
}) {
  const [query, setQuery] = useState("");
  const [area, setArea] = useState<"All" | "Hero" | "News">("All");
  const [statusFilter, setStatusFilter] = useState<"All" | AnnouncementStatus>("All");
  const [sortKey, setSortKey] = useState<AnnSortKey>("sort_order");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  // Map the client status enum ("Live") to the server's ("active") and back.
  const STATUS_TO_SERVER: Record<string, string> = {
    Live: "active",
    Scheduled: "scheduled",
    Expired: "expired",
    Inactive: "inactive",
  };
  const STATUS_FROM_SERVER: Record<string, "All" | AnnouncementStatus> = {
    "": "All",
    active: "Live",
    scheduled: "Scheduled",
    expired: "Expired",
    inactive: "Inactive",
  };

  const effQuery = server ? server.q : query;
  const effArea = server ? ((server.filters.display_area || "All") as "All" | "Hero" | "News") : area;
  const effStatus = server ? STATUS_FROM_SERVER[server.filters.status ?? ""] ?? "All" : statusFilter;
  const effSortKey = (server ? server.sort ?? "sort_order" : sortKey) as AnnSortKey;
  const effSortDir = server ? server.dir : sortDir;

  const setQ = (v: string) => (server ? server.setQ(v) : setQuery(v));
  const setAreaFilter = (v: "All" | "Hero" | "News") =>
    server ? server.setFilter("display_area", v === "All" ? "" : v) : setArea(v);
  const setStatus = (v: "All" | AnnouncementStatus) =>
    server ? server.setFilter("status", v === "All" ? "" : STATUS_TO_SERVER[v] ?? "") : setStatusFilter(v);

  function toggleSort(k: AnnSortKey) {
    if (server) {
      server.toggleSort(k, { firstDir: "asc" });
      return;
    }
    if (k === sortKey) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(k);
      setSortDir("asc");
    }
  }

  const filtersActive = server
    ? Boolean(server.q) || Object.values(server.filters).some(Boolean)
    : query.trim() !== "" || area !== "All" || statusFilter !== "All";

  const clientVisible = useMemo(() => {
    const q = query.trim().toLowerCase();
    const rows = announcements.filter((a) => {
      if (area !== "All" && a.display_area !== area) return false;
      if (statusFilter !== "All" && statusOf(a) !== statusFilter) return false;
      if (q) {
        const hay = `${richTextToPlain(a.title)} ${richTextToPlain(a.subtitle)}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    const dir = sortDir === "asc" ? 1 : -1;
    const keyOf = (a: PortalAnnouncementAdmin): string | number => {
      switch (sortKey) {
        case "sort_order":
          return a.sort_order;
        case "title":
          return richTextToPlain(a.title).toLowerCase();
        case "display_area":
          return a.display_area.toLowerCase();
        case "status":
          return statusOf(a);
        case "start_date":
          return a.start_date ?? "";
        case "end_date":
          return a.end_date ?? "";
      }
    };
    return [...rows].sort((a, b) => {
      const va = keyOf(a);
      const vb = keyOf(b);
      if (va < vb) return -dir;
      if (va > vb) return dir;
      return 0;
    });
  }, [announcements, query, area, statusFilter, sortKey, sortDir, statusOf]);

  const visible = server ? server.rows : clientVisible;

  const th = (label: string, key: AnnSortKey, extra?: string) => (
    <th className={`px-3 py-2 whitespace-nowrap ${extra ?? ""}`}>
      <button
        type="button"
        onClick={() => toggleSort(key)}
        className="inline-flex items-center gap-1 font-semibold hover:underline"
      >
        {label}
        <span aria-hidden="true" className="text-[10px]" style={{ color: "var(--dt-text-muted)" }}>
          {effSortKey === key ? (effSortDir === "asc" ? "▲" : "▼") : "↕"}
        </span>
      </button>
    </th>
  );

  const selectCls = "dt-control";
  const selectStyle = { borderColor: "var(--dt-border-medium)" } as const;

  return (
    <div className="mt-4">
      <div className="flex flex-wrap items-end gap-3">
        <div>
          <label htmlFor="ann-search" className="dt-control-label">
            Search title / subtitle
          </label>
          <input
            id="ann-search"
            value={effQuery}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search…"
            className={`${selectCls} w-56`}
            style={selectStyle}
          />
        </div>
        <div>
          <label htmlFor="ann-area" className="dt-control-label">
            Area
          </label>
          <select
            id="ann-area"
            value={effArea}
            onChange={(e) => setAreaFilter(e.target.value as "All" | "Hero" | "News")}
            className={selectCls}
            style={selectStyle}
          >
            <option>All</option>
            <option>Hero</option>
            <option>News</option>
          </select>
        </div>
        <div>
          <label htmlFor="ann-status" className="dt-control-label">
            Status
          </label>
          <select
            id="ann-status"
            value={effStatus}
            onChange={(e) => setStatus(e.target.value as "All" | AnnouncementStatus)}
            className={selectCls}
            style={selectStyle}
          >
            <option>All</option>
            <option>Live</option>
            <option>Scheduled</option>
            <option>Expired</option>
            <option>Inactive</option>
          </select>
        </div>
        {filtersActive && (
          <button
            type="button"
            onClick={() => {
              if (server) {
                server.clearFilters();
              } else {
                setQuery("");
                setArea("All");
                setStatusFilter("All");
              }
            }}
            className={filterOutlineBtnCls}
          >
            Clear filters
          </button>
        )}
        <span className="ml-auto text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {server
            ? `${server.totalCount ?? "…"} total${server.loading ? " · loading…" : ""}`
            : `${visible.length} of ${announcements.length}`}
        </span>
      </div>

      <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              {th("Order", "sort_order")}
              <th className="px-3 py-2 whitespace-nowrap font-semibold">Image</th>
              {th("Title", "title")}
              <th className="px-3 py-2 whitespace-nowrap font-semibold">Subtitle</th>
              {th("Area", "display_area")}
              {th("Status", "status")}
              {th("Start", "start_date")}
              {th("End", "end_date")}
              <th className="px-3 py-2" />
            </tr>
          </thead>
          <tbody>
            {visible.length === 0 ? (
              <tr>
                <td colSpan={9} className="px-3 py-4 text-center text-slate-500">
                  {server?.loading
                    ? "Loading…"
                    : (server ? server.totalCount === 0 : announcements.length === 0)
                      ? "No announcements yet."
                      : "No announcements match the current filters."}
                </td>
              </tr>
            ) : (
              visible.map((a) => (
                <tr key={a.id} className="border-t align-top" style={{ borderColor: "var(--dt-border-base)" }}>
                  <td className="px-3 py-2 tabular-nums">{a.sort_order}</td>
                  <td className="px-3 py-2">
                    {a.image_url ? (
                      <AuthenticatedImage
                        src={a.image_url}
                        alt=""
                        className="h-9 w-14 rounded border object-cover"
                      />
                    ) : (
                      <span style={{ color: "var(--dt-text-placeholder)" }}>—</span>
                    )}
                  </td>
                  <td className="px-3 py-2">
                    <RichText
                      as="div"
                      html={a.title}
                      className="dt-rich dt-rich-clamp max-w-[16rem] font-medium"
                    />
                  </td>
                  <td className="px-3 py-2">
                    {isRichTextEmpty(a.subtitle) ? (
                      <span style={{ color: "var(--dt-text-placeholder)" }}>—</span>
                    ) : (
                      <RichText as="div" html={a.subtitle} className="dt-rich dt-rich-clamp max-w-[18rem]" />
                    )}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{a.display_area}</td>
                  <td className="px-3 py-2">
                    <span className={statusBadgeCls(statusOf(a))}>{statusOf(a)}</span>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap tabular-nums" style={{ color: a.start_date ? undefined : "var(--dt-text-placeholder)" }}>
                    {a.start_date ?? "—"}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap tabular-nums" style={{ color: a.end_date ? undefined : "var(--dt-text-placeholder)" }}>
                    {a.end_date ?? "—"}
                  </td>
                  <td className="px-3 py-2">
                    <div className="flex flex-wrap gap-2 whitespace-nowrap">
                      <button type="button" onClick={() => onEdit(a)} className="text-blue-700 underline">
                        Edit
                      </button>
                      <button type="button" onClick={() => onToggleActive(a)} className="text-blue-700 underline">
                        {a.is_active ? "Deactivate" : "Activate"}
                      </button>
                      <button type="button" onClick={() => onDelete(a)} className="text-red-700 underline">
                        Delete
                      </button>
                    </div>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>
      {server && PaginationCmp && (
        <div className="mt-3">
          {PaginationCmp({ page: server.page, totalPages: server.totalPages, onChange: server.setPage })}
        </div>
      )}
    </div>
  );
}

/**
 * Friendly labels for the sync/audit-timeline mode, status and source
 * enums - shared by the Data Synchronization and Audit Log tabs (UAT
 * remediation: scheduled BambooHR syncs are now visible in both, and
 * both need the exact same "DRY_RUN" -> "Dry Run" / "scheduled" ->
 * "Scheduled" mapping, never the raw backend enum string).
 */
export function friendlyMode(mode: string | null | undefined): string {
  if (mode === "DRY_RUN") return "Dry Run";
  if (mode === "LIVE") return "Live";
  return "—";
}

export function friendlyStatus(status: string | null | undefined): string {
  if (status === "SUCCESS") return "Success";
  if (status === "FAILED") return "Failed";
  if (status === "RUNNING") return "Running";
  return "—";
}

export function friendlySource(source: string | null | undefined): string {
  if (source === "scheduled") return "Scheduled";
  if (source === "manual") return "Manual";
  return "—";
}

export function statusBadgeCls(status: string | null | undefined): string {
  const base = "inline-block rounded-full px-2 py-0.5 text-xs font-medium";
  if (status === "SUCCESS") return `${base} bg-green-100 text-green-800`;
  if (status === "FAILED") return `${base} bg-red-100 text-red-800`;
  if (status === "RUNNING") return `${base} bg-blue-100 text-blue-800`;
  return `${base} bg-slate-100 text-slate-500`;
}

/**
 * A dismissible notification banner (used for the Management action-error
 * banner, e.g. a blocked invitation recipient). The X only clears the
 * displayed message via `onDismiss` - it never retries the action or mutates
 * any other state, and a later error can set the message again and render
 * normally. The close control is a small, keyboard-focusable button with a
 * visible focus ring; the message text has right padding so it never sits
 * under the button.
 */
export function DismissibleNotice({
  children,
  onDismiss,
  tone = "danger",
}: {
  children: React.ReactNode;
  onDismiss: () => void;
  tone?: "danger" | "info";
}) {
  const toneCls =
    tone === "danger"
      ? "border-red-200 bg-red-50 text-red-800"
      : "border-amber-200 bg-amber-50 text-amber-900";
  return (
    <div role="alert" className={`relative rounded-lg border p-3 pr-10 text-sm ${toneCls}`}>
      {children}
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss notification"
        className="absolute right-1.5 top-1.5 inline-flex h-6 w-6 items-center justify-center rounded-md text-current/70 outline-none transition hover:bg-black/5 hover:text-current focus-visible:ring-2 focus-visible:ring-current focus-visible:ring-offset-1"
      >
        <svg aria-hidden="true" viewBox="0 0 16 16" width="12" height="12" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
          <path d="m4 4 8 8M12 4l-8 8" />
        </svg>
      </button>
    </div>
  );
}

/**
 * The one visual component for a synchronization / operation result. Used by
 * the Data Synchronization history table AND the Audit Log "Sync & Operations"
 * view so the two always look identical. Quiet, professional, token-driven -
 * a pale ground, a subtle same-hue border, dark readable text, and a small
 * shape icon so the state is legible without relying on colour alone. It is
 * not interactive and never looks clickable. Unknown / pending / empty
 * statuses fall back to a neutral "—"-style badge.
 */
type StatusTone = "success" | "danger" | "neutral";

function statusTone(status: string | null | undefined): { tone: StatusTone; label: string } {
  const s = (status ?? "").toString().trim().toUpperCase();
  if (s === "SUCCESS" || s === "SUCCEEDED" || s === "OK") return { tone: "success", label: "Success" };
  if (s === "FAILED" || s === "FAILURE" || s === "ERROR") return { tone: "danger", label: "Failed" };
  if (s === "RUNNING" || s === "IN_PROGRESS") return { tone: "neutral", label: "Running" };
  if (s === "PENDING" || s === "QUEUED") return { tone: "neutral", label: "Pending" };
  if (!s) return { tone: "neutral", label: "—" };
  // Unknown but non-empty: show it verbatim (title-cased) rather than hide it.
  return { tone: "neutral", label: s.charAt(0) + s.slice(1).toLowerCase() };
}

export function SyncStatusBadge({
  status,
  className = "",
}: {
  status: string | null | undefined;
  className?: string;
}) {
  const { tone, label } = statusTone(status);
  const palette: Record<StatusTone, { bg: string; border: string; text: string }> = {
    success: {
      bg: "var(--dt-status-success-bg)",
      border: "var(--dt-status-success-border)",
      text: "var(--dt-status-success-text)",
    },
    danger: {
      bg: "var(--dt-status-danger-bg)",
      border: "var(--dt-status-danger-border)",
      text: "var(--dt-status-danger-text)",
    },
    neutral: {
      bg: "var(--dt-status-neutral-bg)",
      border: "var(--dt-status-neutral-border)",
      text: "var(--dt-status-neutral-text)",
    },
  };
  const p = palette[tone];
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${className}`}
      style={{ background: p.bg, borderColor: p.border, color: p.text }}
    >
      {tone === "success" && (
        <svg aria-hidden="true" viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M13 4.5 6.5 11 3 7.5" />
        </svg>
      )}
      {tone === "danger" && (
        <svg aria-hidden="true" viewBox="0 0 16 16" width="11" height="11" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
          <path d="M8 4.5v4.2M8 11.4h.01" />
          <path d="M8 1.6 1 14h14L8 1.6Z" />
        </svg>
      )}
      {label}
    </span>
  );
}

export function formatDurationSeconds(totalSeconds: number | null | undefined): string {
  if (totalSeconds === null || totalSeconds === undefined || !Number.isFinite(totalSeconds)) return "—";
  const seconds = Math.round(totalSeconds);
  const minutes = Math.floor(seconds / 60);
  const remainderSeconds = seconds % 60;
  return minutes > 0 ? `${minutes}m ${remainderSeconds}s` : `${remainderSeconds}s`;
}

/**
 * Distinguishes a real admin's action from an automatic BambooHR
 * scheduler run in the Audit Log actor column - never overrides
 * actor_label (which the backend already sets correctly, e.g. "System —
 * BambooHR Scheduler" for scheduled entries), only styles it.
 */
export function ActorLabel({ actorType, label }: { actorType: "user" | "system"; label: string }) {
  if (actorType === "system") {
    return (
      <span className="inline-flex items-center gap-1.5">
        <span
          className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
          style={{ background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)", border: "1px solid var(--dt-border-base)" }}
        >
          System
        </span>
        <span style={{ color: "var(--dt-text-secondary)" }}>{label}</span>
      </span>
    );
  }
  return <span style={{ color: "var(--dt-text-primary)" }}>{label}</span>;
}

/*
 * Label + control pair. The label uses the shared `.dt-control-label`
 * (which owns the 0.25rem gap under it) so every field in a row puts its
 * control on the same baseline - previously this rendered a bare
 * `block text-xs` with no bottom margin while the Audit "Actor" field
 * hand-rolled its own label with `mb-1`, leaving the two a few pixels
 * out of step even once their heights matched.
 *
 * `className` lets a caller give the field a grid/flex width without
 * wrapping it in another div.
 */
export function Field({
  label,
  children,
  className,
}: {
  label: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <label className="dt-control-label">{label}</label>
      {children}
    </div>
  );
}

export const ASSIGNABLE_ROLE_KEYS: readonly string[] = ASSIGNABLE_ROLES.map((r) => r.key);

// One-line "what this role is for" text under each checkbox in the editor -
// enough context to pick correctly without leaving the row.
export const ROLE_EDITOR_HINTS: Record<string, string> = {
  org_wide_viewer:
    "Manager-equivalent read of every external client. No Management access.",
  portal_content_editor: "Manage the Dashboard hero carousel and news content.",
  portal_operations_manager:
    "Monitor and trigger BambooHR sync; view the operational audit log.",
  portal_administrator: "Full portal administration. Every permission, unrestricted data.",
  portal_super_administrator:
    "Portal Administrator plus Back of House visibility and Team Member Leave Approval for every client.",
};

// Short phrases describing what each role grants, for the editor's live
// "effective access" summary. Mirrors the backend's fixed, rarely-changing
// role -> permission catalogue (app/models/rbac.py's ROLE_PERMISSIONS) - a
// small, deliberate frontend duplication of stable facts, same pattern
// ROLE_EDITOR_HINTS above already uses. Portal Administrator implies every
// other role's grants, so it short-circuits the summary on its own.
export const ROLE_ACCESS_SUMMARY: Record<string, string> = {
  org_wide_viewer: "read of every external client (no personal detail)",
  portal_content_editor: "Dashboard content management",
  portal_operations_manager: "BambooHR sync + operational audit log",
  portal_administrator: "full portal administration - every permission, unrestricted data",
  portal_super_administrator:
    "full portal administration plus Back of House visibility and leave approval for every client",
};

/** Live "what would checking these roles actually grant" summary - computed
 *  from the draft selection, before Save, so an admin sees the consequence of
 *  a change before committing it. Never a stored fact - purely derived. */
export function effectiveAccessSummary(selected: Set<string>): string {
  if (selected.size === 0) return "Baseline Portal User access only (Dashboard, Assigned Team, Leave, Calendar).";
  if (selected.has("portal_super_administrator")) return `Grants: ${ROLE_ACCESS_SUMMARY.portal_super_administrator}.`;
  if (selected.has("portal_administrator")) return `Grants: ${ROLE_ACCESS_SUMMARY.portal_administrator}.`;
  const parts = ASSIGNABLE_ROLE_KEYS.filter((k) => selected.has(k) && k !== "portal_administrator" && k !== "portal_super_administrator").map(
    (k) => ROLE_ACCESS_SUMMARY[k],
  );
  return `Grants: ${parts.join(" · ")} (plus baseline Portal User access).`;
}

/** The assignable function-role keys a user currently holds (portal_administrator
 *  included whenever is_portal_admin is set - the backend already folds that in). */
export function assignedRoleKeys(u: AdminUser): string[] {
  return (u.roles ?? []).filter((k) => ASSIGNABLE_ROLE_KEYS.includes(k));
}

export function isEffectiveAdmin(u: AdminUser): boolean {
  const roles = u.roles ?? [];
  return u.is_portal_admin || roles.includes("portal_administrator") || roles.includes("portal_super_administrator");
}

/** Count of users who would still be an active Portal Administrator - by
 *  either signal. Used only to pre-disable the last-admin case in the UI;
 *  the backend 409 remains authoritative. */
export function activeAdminCount(users: AdminUser[]): number {
  return users.filter((u) => u.is_active && isEffectiveAdmin(u)).length;
}

/** Compact, readable role badges for the Users table's "Assigned roles"
 *  column. Empty roles renders the implicit baseline persona label. */
export function RoleBadges({ roles }: { roles: string[] }) {
  const keys = roles.filter((k) => ASSIGNABLE_ROLE_KEYS.includes(k));
  if (keys.length === 0) {
    return <span className="text-xs text-slate-400">Portal User</span>;
  }
  // Canonical order (broadest first), not the server's alphabetical sort.
  const ordered = ASSIGNABLE_ROLE_KEYS.filter((k) => keys.includes(k));
  return (
    <span className="flex flex-wrap gap-1">
      {ordered.map((k) => {
        const isAdmin = k === "portal_administrator";
        return (
          <span
            key={k}
            className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
            style={
              isAdmin
                ? { background: "#fde9d9", color: "#9a3412", border: "1px solid #f8c9a4" }
                : {
                    background: "var(--dt-surface-100)",
                    color: "var(--dt-text-secondary)",
                    border: "1px solid var(--dt-border-base)",
                  }
            }
          >
            {roleLabel(k)}
          </span>
        );
      })}
    </span>
  );
}

// "Access basis" chip labels + short explanations (plan §10.1). The
// server sends the raw tokens on AdminUser.access_basis; the Users table
// renders these compact, de-duplicated chips (max 3 + "+N") so an admin
// can see *why* a person has portal access at a glance.
export const ACCESS_BASIS_LABELS: Record<string, { label: string; hint: string }> = {
  baseline: { label: "Portal User", hint: "Baseline access every active portal user has." },
  portal_admin_flag: {
    label: "Portal Admin (legacy flag)",
    hint: "Holds the legacy is_portal_admin flag with no stored portal_administrator role row.",
  },
  direct_grant: { label: "Direct grant", hint: "Has one or more per-user permission grants." },
  portal_relationship: {
    label: "Client relationship",
    hint: "An admin-granted (PORTAL) client relationship is active.",
  },
  client_manager: { label: "Client Manager", hint: "Holds an active Client Manager relationship." },
  derived_cm: { label: "Client Manager (derived)", hint: "Client Manager access derived from BambooHR." },
  derived_bp: { label: "Business Partner (derived)", hint: "Business Partner access derived from BambooHR Reports-To." },
  org_wide: { label: "Organisation-wide", hint: "Holds org_wide_viewer - visibility across all external clients." },
  derived_suppressed: {
    label: "Derived access suppressed",
    hint: "An admin exception is currently blocking one or more derived grants.",
  },
  quarantined: { label: "Quarantined", hint: "Derived-access reconciliation is quarantined for this user." },
};

export function accessBasisLabel(token: string): { label: string; hint: string } {
  if (token.startsWith("role:")) {
    const key = token.slice(5);
    return { label: roleLabel(key), hint: `Holds the ${roleLabel(key)} function role.` };
  }
  return ACCESS_BASIS_LABELS[token] ?? { label: token, hint: "" };
}

/** Compact "Access basis" chips - a batched, sorted list from the server. */
export function AccessBasisChips({ basis, max = 3 }: { basis: string[] | undefined; max?: number }) {
  const tokens = basis ?? [];
  if (tokens.length === 0) return <span className="text-xs text-slate-400">—</span>;
  // "baseline" is on every active user; only lead with it when it's the
  // only thing distinguishing this user (keeps the column signal-dense).
  const ordered = tokens.length > 1 ? tokens.filter((t) => t !== "baseline") : tokens;
  const shown = ordered.slice(0, max);
  const extra = ordered.length - shown.length;
  return (
    <span className="flex flex-wrap gap-1">
      {shown.map((t) => {
        const { label, hint } = accessBasisLabel(t);
        return (
          <span
            key={t}
            title={hint}
            className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
            style={{
              background: "var(--dt-surface-100)",
              color: "var(--dt-text-secondary)",
              border: "1px solid var(--dt-border-base)",
            }}
          >
            {label}
          </span>
        );
      })}
      {extra > 0 && (
        <span
          title={ordered.slice(max).map((t) => accessBasisLabel(t).label).join(", ")}
          className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
          style={{ background: "var(--dt-surface-50)", color: "var(--dt-text-muted)" }}
        >
          +{extra}
        </span>
      )}
    </span>
  );
}

/**
 * A sortable column header cell. Click to sort by `col`; clicking the
 * active column flips direction. Keeps the arrow glyph and aria-sort in
 * sync so the control is screen-reader legible.
 */
export function SortableTh({
  col,
  label,
  sort,
  dir,
  onSort,
  className,
  firstDir = "asc",
}: {
  col: string;
  label: string;
  sort: string | null;
  dir: "asc" | "desc";
  onSort: (col: string, opts?: { firstDir?: "asc" | "desc" }) => void;
  className?: string;
  firstDir?: "asc" | "desc";
}) {
  const active = sort === col;
  return (
    <th className={className ?? "px-4 py-2 whitespace-nowrap"} aria-sort={active ? (dir === "asc" ? "ascending" : "descending") : "none"}>
      <button
        type="button"
        onClick={() => onSort(col, { firstDir })}
        className="inline-flex items-center gap-1 font-medium hover:underline"
      >
        {label}
        <span aria-hidden="true" className="text-xs" style={{ opacity: active ? 1 : 0.3 }}>
          {active ? (dir === "asc" ? "▲" : "▼") : "▲▼"}
        </span>
      </button>
    </th>
  );
}

/**
 * Role-first reverse lookup ("who currently holds this role") - the
 * complement to the user-first table above. Reads only the already-fetched
 * `users` array (every user's `roles` is already on that response, PR #21) -
 * no additional API call. Portal Administrator gets the same warm-orange
 * accent already used for its badge (RoleBadges above), not a new colour
 * system, so privilege is signalled the same way everywhere in this view.
 */
export function ByRoleView({
  users,
  canManage,
  onManageAccess,
}: {
  users: AdminUser[];
  canManage: boolean;
  onManageAccess: (userId: string) => void;
}) {
  const [expandedRole, setExpandedRole] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [activeOnly, setActiveOnly] = useState(false);

  const holdersByRole = new Map(
    ASSIGNABLE_ROLES.map((r) => [r.key, users.filter((u) => (u.roles ?? []).includes(r.key))]),
  );
  const expandedHolders = expandedRole ? holdersByRole.get(expandedRole) ?? [] : [];
  const visibleHolders = expandedHolders.filter((u) => {
    if (activeOnly && !u.is_active) return false;
    const term = search.trim().toLowerCase();
    if (!term) return true;
    return u.email.toLowerCase().includes(term) || (u.display_name ?? "").toLowerCase().includes(term);
  });

  return (
    <div className="mt-4">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {ASSIGNABLE_ROLES.map((r) => {
          const isAdmin = r.key === "portal_administrator";
          const count = holdersByRole.get(r.key)?.length ?? 0;
          return (
            <div
              key={r.key}
              className="rounded-lg border p-3"
              style={
                isAdmin
                  ? { background: "#fde9d9", borderColor: "#f8c9a4" }
                  : { borderColor: "var(--dt-border-base)" }
              }
            >
              <h4 className="font-semibold" style={{ color: isAdmin ? "#9a3412" : "var(--dt-text-primary)" }}>
                {r.label}
              </h4>
              <p className="mt-1 text-xs" style={{ color: isAdmin ? "#9a3412" : "var(--dt-text-muted)" }}>
                {ROLE_EDITOR_HINTS[r.key]}
              </p>
              <p className="mt-2 text-sm font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {count} user{count === 1 ? "" : "s"}
              </p>
              <button
                type="button"
                onClick={() => {
                  setExpandedRole((cur) => (cur === r.key ? null : r.key));
                  setSearch("");
                  setActiveOnly(false);
                }}
                aria-expanded={expandedRole === r.key}
                className={`mt-2 ${neutralOutlineBtnCls}`}
              >
                {expandedRole === r.key ? "Hide assignments" : "View assignments"}
              </button>
            </div>
          );
        })}
      </div>

      {expandedRole && (
        <div className="mt-4 rounded-lg border p-3" style={{ borderColor: "var(--dt-border-base)" }}>
          <h3 className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            {ASSIGNABLE_ROLES.find((r) => r.key === expandedRole)?.label} — assigned users
          </h3>
          <div className="mt-2 flex flex-wrap items-end gap-3">
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search within this role's users…"
              aria-label="Search within this role's assignments"
              className="w-64 dt-control"
              style={{ borderColor: "var(--dt-border-medium)" }}
            />
            <label className="flex items-center gap-1.5 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
              <input type="checkbox" checked={activeOnly} onChange={(e) => setActiveOnly(e.target.checked)} />
              Active only
            </label>
          </div>
          <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
            <table className="w-full text-left text-sm">
              <thead style={{ background: "var(--dt-surface-50)" }}>
                <tr>
                  {["Email", "Name", "Active", ""].map((h) => (
                    <th key={h} className="px-4 py-2 whitespace-nowrap">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {visibleHolders.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-4 py-4 text-center text-slate-500">
                      No users match.
                    </td>
                  </tr>
                ) : (
                  visibleHolders.map((u) => (
                    <tr key={u.id} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                      <td className="px-4 py-2">{u.email}</td>
                      <td className="px-4 py-2">{u.display_name || "—"}</td>
                      <td className="px-4 py-2">{u.is_active ? "Active" : "Deactivated"}</td>
                      <td className="px-4 py-2">
                        {canManage && !u.is_protected && (
                          <button
                            type="button"
                            onClick={() => onManageAccess(u.id)}
                            className={neutralOutlineBtnCls}
                          >
                            Manage access
                          </button>
                        )}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

/**
 * Per-user function-role editor (replaces the old detached user+role+Grant/
 * Revoke panel). All four assignable roles as checkboxes, preselected from
 * the user's current roles. One "Save roles" applies only the checked/
 * unchecked differences via the existing grant/revoke APIs; unchanged roles
 * are never called. Portal-Administrator only (backend enforces it too).
 *
 * The Portal Administrator checkbox drives BOTH admin signals in lock-step
 * during the is_portal_admin compatibility window: granting adds the
 * portal_administrator role row; revoking removes that row AND clears the
 * legacy boolean, so unchecking it always actually removes admin access.
 *
 * Backend safeguards (protected owner, self-demotion, last active admin,
 * inactive user, invalid key) stay authoritative - this only pre-disables
 * the cases it can see, and always shows the real persisted state on
 * partial failure rather than an optimistic guess.
 */
export function UserRoleEditor({
  user,
  allUsers,
  currentUserId,
  headers,
  onClose,
  onChanged,
  onSavingChange,
}: {
  user: AdminUser;
  allUsers: AdminUser[];
  currentUserId: string | null | undefined;
  headers: AuthHeaders;
  onClose: () => void;
  /**
   * Called with the authoritative updated user (from the mutation response -
   * effective roles, fresh access_basis, flags) and the assignable-role set
   * that was submitted, so the caller can apply the row immediately AND drive a
   * bounded reconciliation against the expected set.
   */
  onChanged: (user: AdminUser, expectedAssignableRoles: string[]) => void;
  onSavingChange?: (saving: boolean) => void;
}) {
  // Mount-time snapshot of the persisted roles; maintained thereafter only
  // by this editor's own save outcomes (never resynced from props mid-edit,
  // so an in-progress selection can't be clobbered by a background refresh).
  const [baseline, setBaseline] = useState<Set<string>>(() => new Set(assignedRoleKeys(user)));
  const [draft, setDraft] = useState<Set<string>>(() => new Set(assignedRoleKeys(user)));
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<{ kind: "success" | "warning" | "error"; text: string } | null>(
    null,
  );

  const dirty = ASSIGNABLE_ROLE_KEYS.some((k) => baseline.has(k) !== draft.has(k));
  const isSelf = currentUserId === user.id;
  const otherActiveAdmins = activeAdminCount(allUsers) - (isEffectiveAdmin(user) && user.is_active ? 1 : 0);

  function toggle(key: string) {
    setNotice(null);
    setDraft((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  /** Why a given checkbox is locked, or null if it is editable. */
  function lockReason(key: string): string | null {
    const held = baseline.has(key);
    if (key === "portal_administrator") {
      if (held && isSelf) return "You cannot remove your own Portal Administrator role.";
      if (held && otherActiveAdmins < 1) return "At least one active Portal Administrator must remain.";
    }
    if (!held && !user.is_active) return "Inactive users cannot be granted a role.";
    return null;
  }

  async function save() {
    const toGrant = ASSIGNABLE_ROLE_KEYS.filter((k) => draft.has(k) && !baseline.has(k));
    const toRevoke = ASSIGNABLE_ROLE_KEYS.filter((k) => !draft.has(k) && baseline.has(k));
    if (toGrant.length === 0 && toRevoke.length === 0) return;

    setSaving(true);
    onSavingChange?.(true);
    setNotice(null);
    try {
      // One transaction: set the assignable roles to exactly the drafted set.
      // The backend diffs, writes one audit event per delta, and applies the
      // protected-owner / self-demote / last-admin guards to a
      // portal_administrator removal.
      const desired = ASSIGNABLE_ROLE_KEYS.filter((k) => draft.has(k));
      // The PUT returns the full authoritative AdminUser (effective roles,
      // fresh access_basis, flags) - the client applies THIS, not a re-derived
      // guess.
      let authUser = await api.setUserRoles(headers, user.id, desired);
      // Keep the legacy is_portal_admin boolean in step with the role during
      // the compatibility window - only after the role change actually landed.
      // Its response is also a full authoritative AdminUser; when it runs it is
      // the last word.
      const wantsAdmin = draft.has("portal_administrator");
      if (wantsAdmin && !user.is_portal_admin) {
        authUser = await api.setUserPortalAdmin(headers, user.id, true);
      } else if (!wantsAdmin && user.is_portal_admin) {
        authUser = await api.setUserPortalAdmin(headers, user.id, false);
      }
      const persisted = new Set(authUser.roles ?? []);
      const expectedAssignableRoles = [...desired].sort();
      setBaseline(persisted);
      setDraft(new Set(persisted));
      setSaving(false);
      onSavingChange?.(false);
      // Apply the authoritative row BEFORE closing the editor. The editor may
      // then unmount; the row-level reconciliation + "Refreshing access…"
      // status live in UsersSection and are unaffected by that.
      onChanged(authUser, expectedAssignableRoles);
      onClose();
    } catch (e) {
      setSaving(false);
      onSavingChange?.(false);
      const msg = e instanceof ApiError ? e.message : "request failed";
      // Re-sync from the server so the editor shows the real persisted state.
      try {
        const cur = await api.getAdminUserDetail(headers, user.id);
        const curRoles = new Set(assignedRoleKeys(cur));
        setBaseline(curRoles);
        setDraft(curRoles);
      } catch {
        /* keep the drafted selection visible */
      }
      setNotice({
        kind: "error",
        text: `Not applied: ${msg}. The roles above now show the saved state.`,
      });
    }
  }

  function cancel() {
    setDraft(new Set(baseline));
    setNotice(null);
    onClose();
  }

  return (
    <div
      aria-busy={saving}
      // sticky/left-pinned + viewport-bounded so the editor stays fully in
      // view even though its host <td> lives inside the users table's
      // horizontal-scroll container (a narrow screen would otherwise push
      // the right-hand checkboxes past the fold).
      className="sticky left-0 rounded-lg border p-3 text-sm"
      style={{
        borderColor: "var(--dt-border-base)",
        background: "var(--dt-surface-50)",
        maxWidth: "calc(100vw - 2rem)",
        boxShadow: "var(--dt-shadow-md)",
      }}
    >
      <fieldset disabled={saving} className="min-w-0">
        <legend className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Function roles — {user.email}
        </legend>
        <div className="mt-2 grid gap-2 lg:grid-cols-2">
          {ASSIGNABLE_ROLES.map((r) => {
            const locked = lockReason(r.key);
            const checked = draft.has(r.key);
            return (
              <label
                key={r.key}
                className="flex gap-2 rounded-md border p-2"
                style={{
                  borderColor: checked ? "var(--dt-border-medium)" : "var(--dt-border-base)",
                  background: checked ? "var(--dt-surface-0, #fff)" : "transparent",
                  opacity: locked ? 0.6 : 1,
                }}
                title={locked ?? undefined}
              >
                <input
                  type="checkbox"
                  className="mt-0.5"
                  checked={checked}
                  disabled={!!locked}
                  aria-describedby={`role-hint-${user.id}-${r.key}`}
                  onChange={() => toggle(r.key)}
                />
                <span className="min-w-0">
                  <span className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                    {r.label}
                  </span>
                  <span
                    id={`role-hint-${user.id}-${r.key}`}
                    className="block text-xs"
                    style={{ color: "var(--dt-text-muted)" }}
                  >
                    {locked ?? ROLE_EDITOR_HINTS[r.key]}
                  </span>
                </span>
              </label>
            );
          })}
        </div>
      </fieldset>

      <p className="mt-3 text-xs" style={{ color: "var(--dt-text-secondary)" }}>
        {effectiveAccessSummary(draft)}
      </p>

      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button type="button" disabled={saving || !dirty} onClick={save} className={rowPrimaryBtnCls}>
          {saving ? <InlineLoader label="Saving roles…" size="xs" /> : "Save roles"}
        </button>
        <button type="button" onClick={cancel} disabled={saving} className={neutralOutlineBtnCls}>
          Cancel
        </button>
        {dirty && !saving && (
          <span className="text-xs font-medium" style={{ color: "#9a3412" }}>
            Unsaved changes
          </span>
        )}
        {saving && (
          <span className="rounded-full border px-2.5 py-1" style={{ borderColor: "var(--dt-border-base)", background: "white" }}>
            <InlineLoader label={`Updating access for ${user.display_name || user.email}…`} size="xs" />
          </span>
        )}
      </div>
      {notice && (
        <p
          className="mt-2 text-xs"
          role="status"
          style={{
            color:
              notice.kind === "success"
                ? "var(--dt-success, #15803d)"
                : notice.kind === "warning"
                  ? "#9a3412"
                  : "#b91c1c",
          }}
        >
          {notice.text}
        </p>
      )}
    </div>
  );
}

/**
 * Localised, non-fatal error for a single Overview widget: keeps the rest
 * of the page usable, states what failed, and offers a retry. Neutral
 * red-on-white per the admin palette (no blue).
 */
export function WidgetError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div
      role="alert"
      className="mt-2 rounded-md border px-3 py-2 text-sm"
      style={{ borderColor: "#fecaca", background: "#fef2f2", color: "#991b1b" }}
    >
      <p>{message}</p>
      <button type="button" onClick={onRetry} className="mt-1 text-xs font-medium underline">
        Retry
      </button>
    </div>
  );
}

export function Table({
  headers,
  rows,
  emptyMessage,
  renderHeader,
}: {
  headers: string[];
  rows: React.ReactNode[][];
  emptyMessage: string;
  renderHeader?: (header: string, index: number) => React.ReactNode;
}) {
  return (
    <div className="mt-4 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
      <table className="w-full text-left text-sm">
        <thead style={{ background: "var(--dt-surface-50)" }}>
          <tr>
            {headers.map((h, i) => (
              <th key={i} className="px-4 py-2 whitespace-nowrap">
                {renderHeader ? renderHeader(h, i) : h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.length === 0 ? (
            <tr>
              <td colSpan={headers.length} className="px-4 py-4 text-center text-slate-500">
                {emptyMessage}
              </td>
            </tr>
          ) : (
            rows.map((cells, ri) => (
              <tr key={ri} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                {cells.map((cell, ci) => (
                  <td key={ci} className="px-4 py-2">
                    {cell}
                  </td>
                ))}
              </tr>
            ))
          )}
        </tbody>
      </table>
    </div>
  );
}

export const DATA_EXPLORER_PAGE_SIZE = 25;
// Same page size as the Data Explorer above, for one consistent "a page of
// rows is 25" rule across the admin console.
export const USERS_PAGE_SIZE = 25;
