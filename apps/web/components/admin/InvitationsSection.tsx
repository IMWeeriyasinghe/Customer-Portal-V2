"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  api,
  ApiError,
  type AuthHeaders,
  type DeliveryControls,
  type Invitation,
  type InvitationCandidate,
  type InvitationPreview,
  type MailHealth,
} from "@/lib/api";
import { useServerTable, type ServerTableQuery } from "@/lib/useServerTable";

import { Pagination } from "../ui/Pagination";
import { neutralOutlineBtnCls, selectCls, SortableTh } from "./adminShared";
import { DeliveryControlsPanel } from "./DeliveryControlsPanel";
import { InlineLoader } from "./InlineLoader";

const CAND_PAGE_SIZE = 25;

const INV_STATUSES = [
  "not_sent",
  "ready_to_send",
  "entra_unmatched",
  "submitted",
  "send_failed",
  "retried",
  "welcome_submitted",
  "first_login_completed",
  "access_disabled",
  "revoked",
];

const STATUS_LABEL: Record<string, string> = {
  not_sent: "Not sent",
  ready_to_send: "Ready to send",
  entra_unmatched: "Entra unmatched",
  submitted: "Recorded",
  send_failed: "Send failed",
  retried: "Recorded (resend)",
  welcome_submitted: "Welcome submitted",
  first_login_completed: "Logged in",
  access_disabled: "Access disabled",
  revoked: "Revoked",
};

// "not_synced" (2.13.0) must never read the same as "none" - it means the
// directory has never successfully synced, not that we checked and found
// nothing. See app/services/entra_directory.py's module docstring.
const ENTRA_MATCH_LABEL: Record<string, string> = {
  oid: "Matched by ID",
  email: "Matched by email",
  not_synced: "Not checked",
  none: "None",
};

function entraMatchTone(s: string): string {
  if (s === "oid" || s === "email") return "var(--dt-brand-green, #056839)";
  if (s === "not_synced") return "var(--dt-text-muted)";
  return "var(--dt-text-secondary)";
}

function statusTone(s: string): string {
  if (s === "send_failed") return "var(--dt-brand-red, #bf1e2e)";
  if (s === "entra_unmatched") return "var(--dt-brand-orange-happy, #fcb040)";
  if (s === "first_login_completed") return "var(--dt-brand-green, #056839)";
  return "var(--dt-text-secondary)";
}

// The invitation *record* status ("submitted"/"retried") only means an
// attempt was recorded - it is not proof an email was sent. `delivery_status`
// is the authoritative field for that; this is its own label/tone map, shown
// as a separate "Delivery" column so the two axes are never conflated.
const DELIVERY_LABEL: Record<string, string> = {
  not_attempted: "Not attempted",
  blocked: "Blocked by policy",
  disabled: "Not sent — delivery disabled",
  sent: "Sent",
  failed: "Failed",
};

function deliveryTone(s: string): string {
  if (s === "sent") return "var(--dt-brand-green, #056839)";
  if (s === "failed" || s === "blocked") return "var(--dt-brand-red, #bf1e2e)";
  if (s === "disabled") return "var(--dt-brand-orange-happy, #fcb040)";
  return "var(--dt-text-secondary)";
}

/**
 * Truncates a long error/status message for the invitations table without
 * cutting mid-word (e.g. the policy service's "...not currently approved for
 * portal invitations." reads as a garbled "...portal inv" when hard-sliced at
 * a fixed character count). Breaks at the last whitespace before the limit
 * and appends an ellipsis; the untruncated text is always still available via
 * the row's `title` tooltip.
 */
/**
 * Round 6 Entra sync-status redesign. A single compact circular info
 * affordance replaces both the old inline "Last refreshed: <date>" text
 * (which permanently ate horizontal space in the filter row, crowding
 * Role/Signed in/Entra match/Invitation) and the result-only popover -
 * this one icon now covers every state (never synced / running /
 * successful / failed), not just the post-refresh result. Deliberately
 * a circle-"i" glyph, not an eye - an eye semantically reads as
 * "view/visibility", which this isn't; it's status information. Opens
 * on hover, keyboard focus, AND click/tap (never hover-only, so it
 * works identically on touch devices) - see onMouseEnter/onFocus/
 * onClick below. Business wording throughout ("Entra matching" /
 * "synced"), never raw technical phrasing like "directory check".
 */
function EntraDirectoryInfo({
  state,
  lastSuccessAt,
  summary,
  error,
}: {
  state: "never" | "running" | "success" | "failed";
  lastSuccessAt: string | null;
  summary: { checked: number; created: number; updated: number; removed: number } | null;
  error: string | null;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDocPointer = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const isError = state === "failed";
  const iconStyle =
    isError
      ? { borderColor: "#f3b4b4", color: "#b42318", background: "#fef3f2" }
      : state === "running"
        ? { borderColor: "var(--dt-brand-orange-happy)", color: "var(--dt-brand-orange)", background: "#fff7ed" }
        : { borderColor: "var(--dt-border-medium)", color: "var(--dt-text-muted)", background: "var(--dt-surface-white)" };

  return (
    <div
      ref={rootRef}
      className="relative inline-flex"
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        onFocus={() => setOpen(true)}
        aria-label="Entra matching sync status"
        aria-expanded={open}
        className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full border text-[11px] font-semibold leading-none focus-visible:outline-2"
        style={iconStyle}
      >
        {isError ? "!" : "i"}
      </button>
      {open && (
        <div
          role="tooltip"
          className="absolute right-0 top-full z-20 mt-1.5 w-64 rounded-lg border px-3.5 py-3 text-xs shadow-xl"
          style={{
            background: "var(--dt-surface-white)",
            borderColor: isError ? "#f3b4b4" : "var(--dt-border-medium)",
            boxShadow: "0 8px 24px -8px rgba(15, 23, 42, 0.22), 0 2px 6px -2px rgba(15, 23, 42, 0.12)",
            color: isError ? "#b42318" : "var(--dt-text-secondary)",
          }}
        >
          <p className="font-semibold" style={{ color: isError ? "#b42318" : "var(--dt-text-primary)" }}>
            Entra matching
          </p>
          {state === "never" && <p className="mt-1">Has not completed a successful sync yet.</p>}
          {state === "running" && <p className="mt-1">Syncing Entra directory…</p>}
          {state === "failed" && <p className="mt-1">Last sync failed{error ? `: ${error}` : "."}</p>}
          {state === "success" && (
            <>
              <p className="mt-1">Last synced: {lastSuccessAt ? new Date(lastSuccessAt).toLocaleString() : "—"}</p>
              <p className="mt-0.5" style={{ color: "var(--dt-text-muted)" }}>
                Automatic sync runs daily.
              </p>
              {summary && (
                <p className="mt-1.5">
                  {summary.checked} directory identities checked
                  {(summary.created > 0 || summary.updated > 0 || summary.removed > 0) && (
                    <> · {summary.created} new · {summary.updated} updated · {summary.removed} removed</>
                  )}
                </p>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

function truncateMessage(text: string, max = 140): string {
  if (text.length <= max) return text;
  const cut = text.slice(0, max);
  const lastSpace = cut.lastIndexOf(" ");
  return `${(lastSpace > 40 ? cut.slice(0, lastSpace) : cut).trimEnd()}…`;
}

export function InvitationsSection({
  hidden,
  activeSubsection = "eligible",
  showDeliveryControlsTab = true,
  onOpenDeliveryControls,
  headers,
  onError,
  bumpOverview,
}: {
  hidden: boolean;
  activeSubsection?: "eligible" | "history" | "controls";
  // Production has no Delivery Controls workflow (no allowlist gates there) -
  // this is the trusted, backend-environment-derived answer computed by the
  // caller (AdminView), never a client build variable. Defaults to true so
  // this component behaves exactly as before when used standalone (tests).
  showDeliveryControlsTab?: boolean;
  onOpenDeliveryControls?: () => void;
  headers: AuthHeaders;
  onError: (message: string | null) => void;
  bumpOverview: () => void;
}) {
  const [health, setHealth] = useState<MailHealth | null>(null);
  const [controls, setControls] = useState<DeliveryControls | null>(null);
  const [candidates, setCandidates] = useState<InvitationCandidate[]>([]);
  const [candQuery, setCandQuery] = useState("");
  const [candLoading, setCandLoading] = useState(false);
  const [candRole, setCandRole] = useState("");
  const [candSignin, setCandSignin] = useState("");
  const [candEntra, setCandEntra] = useState("");
  const [candState, setCandState] = useState("");
  const [candSort, setCandSort] = useState<"name" | "email" | "signin" | "entra" | "state">("name");
  const [candDir, setCandDir] = useState<"asc" | "desc">("asc");
  const [candPage, setCandPage] = useState(1);
  const [directoryRefreshing, setDirectoryRefreshing] = useState(false);
  const [directorySummary, setDirectorySummary] = useState<
    { checked: number; created: number; updated: number; removed: number } | null
  >(null);
  const [directoryError, setDirectoryError] = useState<string | null>(null);
  const [directoryLastSuccessAt, setDirectoryLastSuccessAt] = useState<string | null>(null);
  const [preview, setPreview] = useState<InvitationPreview | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  // A per-row non-error note (e.g. "reopened but still Entra-unmatched").
  const [note, setNote] = useState<{ id: string; text: string } | null>(null);
  // Production is the only environment where MAIL_INVITATION_POLICY doesn't
  // gate on an allowlist, so a Send/Resend/Reopen there is immediately a real
  // external email - it gets a dedicated confirmation dialog instead of the
  // generic window.confirm the other environments use.
  const [prodConfirm, setProdConfirm] = useState<{
    inv: Invitation;
    action: "send" | "resend" | "reopen";
  } | null>(null);
  const isProduction = health?.environment?.toLowerCase() === "prod";

  const fetcher = useCallback(
    (q: ServerTableQuery) =>
      api.listInvitationsPaged(headers, {
        q: q.q || undefined,
        page: q.page,
        pageSize: q.pageSize,
        sort: q.sort,
        dir: q.dir,
        status: q.filters.status || undefined,
        cohort: q.filters.cohort || undefined,
      }),
    [headers],
  );
  const table = useServerTable<Invitation>({
    urlKey: "inv",
    fetcher,
    enabled: !hidden,
    defaultSort: { col: "created_at", dir: "desc" },
    filterKeys: ["status", "cohort"],
  });

  useEffect(() => {
    if (hidden || !headers) return;
    api.getMailHealth(headers).then(setHealth).catch(() => setHealth(null));
  }, [hidden, headers]);

  // Only needed to tell an admin, on the Eligible Recipients tab, that a
  // recipient isn't yet approved for delivery - Production has no allowlist
  // to check against, so this is skipped there entirely.
  useEffect(() => {
    if (hidden || !headers || !showDeliveryControlsTab) return;
    api.getInvitationDeliveryControls(headers).then(setControls).catch(() => setControls(null));
  }, [hidden, headers, showDeliveryControlsTab]);

  const approvedEmails = useMemo(
    () => new Set((controls?.entries ?? []).filter((e) => e.enabled).map((e) => e.normalized_email)),
    [controls],
  );

  const loadCandidates = useCallback(() => {
    if (!headers) return;
    setCandLoading(true);
    api
      .listInvitationCandidates(headers, { q: candQuery || undefined })
      .then(setCandidates)
      .catch((e) => onError(e instanceof ApiError ? e.message : "Could not load recipients"))
      .finally(() => setCandLoading(false));
  }, [headers, candQuery, onError]);

  useEffect(() => {
    if (hidden) return;
    const t = setTimeout(loadCandidates, 300);
    return () => clearTimeout(t);
  }, [hidden, loadCandidates]);

  const loadDirectoryStatus = useCallback(() => {
    if (!headers) return;
    api
      .getEntraDirectoryStatus(headers)
      .then((s) => setDirectoryLastSuccessAt(s.last_success_at))
      .catch(() => setDirectoryLastSuccessAt(null));
  }, [headers]);

  useEffect(() => {
    if (hidden) return;
    loadDirectoryStatus();
  }, [hidden, loadDirectoryStatus]);

  const refreshDirectory = useCallback(() => {
    if (!headers) return;
    setDirectoryRefreshing(true);
    setDirectorySummary(null);
    setDirectoryError(null);
    api
      .refreshEntraDirectory(headers)
      .then((r) => {
        if (!r.synced) {
          setDirectoryError(
            r.permission_denied
              ? "Permission not yet granted."
              : (r.error ?? "Unknown error.").slice(0, 200),
          );
          return;
        }
        setDirectorySummary({
          checked: r.users_retrieved,
          created: r.created,
          updated: r.updated,
          removed: r.removed,
        });
        loadCandidates();
        loadDirectoryStatus();
        bumpOverview();
      })
      .catch((e) => onError(e instanceof ApiError ? e.message : "Could not refresh the Entra directory"))
      .finally(() => setDirectoryRefreshing(false));
  }, [headers, onError, loadCandidates, loadDirectoryStatus, bumpOverview]);

  const invitedEmails = useMemo(
    () => new Set(table.rows.map((r) => r.email_normalized)),
    [table.rows],
  );

  const candidateRoles = useMemo(
    () => Array.from(new Set(candidates.flatMap((candidate) => candidate.roles))).sort(),
    [candidates],
  );
  const visibleCandidates = useMemo(() => {
    const rows = candidates.filter((candidate) => {
      if (candRole && !candidate.roles.includes(candRole)) return false;
      if (candSignin && String(candidate.has_logged_in) !== candSignin) return false;
      if (candEntra && candidate.entra_match !== candEntra) return false;
      if (candState && candidate.invitation_state !== candState) return false;
      return true;
    });
    return [...rows].sort((a, b) => {
      const av = candSort === "name" ? (a.display_name || a.email) : candSort === "email" ? a.email : candSort === "signin" ? String(a.has_logged_in) : candSort === "entra" ? a.entra_match : a.invitation_state;
      const bv = candSort === "name" ? (b.display_name || b.email) : candSort === "email" ? b.email : candSort === "signin" ? String(b.has_logged_in) : candSort === "entra" ? b.entra_match : b.invitation_state;
      const result = av.localeCompare(bv, undefined, { sensitivity: "base" });
      return candDir === "asc" ? result : -result;
    });
  }, [candidates, candRole, candSignin, candEntra, candState, candSort, candDir]);

  const candTotalPages = Math.max(1, Math.ceil(visibleCandidates.length / CAND_PAGE_SIZE));
  const candPageClamped = Math.min(candPage, candTotalPages);
  const pagedCandidates = useMemo(
    () => visibleCandidates.slice((candPageClamped - 1) * CAND_PAGE_SIZE, candPageClamped * CAND_PAGE_SIZE),
    [visibleCandidates, candPageClamped],
  );
  // Any change to the query / filters / sort resets to the first page.
  useEffect(() => {
    setCandPage(1);
  }, [candQuery, candRole, candSignin, candEntra, candState, candSort, candDir]);

  const candidateHeader = (label: string, key?: typeof candSort) => (
    <th className="px-4 py-2 whitespace-nowrap">
      {key ? <button type="button" className="inline-flex cursor-pointer items-center gap-1 font-semibold hover:text-orange-700" onClick={() => { if (candSort === key) setCandDir((v) => v === "asc" ? "desc" : "asc"); else { setCandSort(key); setCandDir("asc"); } }} aria-label={`Sort recipients by ${label}`}>{label}<span aria-hidden className="text-[10px]" style={{ opacity: candSort === key ? 1 : .35 }}>{candSort === key ? (candDir === "asc" ? "▲" : "▼") : "▲▼"}</span></button> : label}
    </th>
  );

  async function run<T>(id: string, fn: () => Promise<T>, after?: (v: T) => void) {
    setBusyId(id);
    onError(null);
    try {
      const v = await fn();
      after?.(v);
      bumpOverview();
    } catch (e) {
      onError(e instanceof ApiError ? e.message : "Action failed");
    } finally {
      setBusyId(null);
    }
  }

/**
   * Runs the actual send/resend/reopen API call. Shared by the direct
   * (non-Production) button path and the Production confirmation dialog, so
   * there is exactly one place that ever invokes these endpoints.
   */
  function performSend(inv: Invitation, action: "send" | "resend" | "reopen") {
    if (action === "send") {
      run(inv.id, () => api.sendInvitation(headers, inv.id), (v) => table.mutateRow((x) => x.id === v.id, () => v));
    } else if (action === "resend") {
      run(
        inv.id,
        () => api.resendInvitation(headers, inv.id, true),
        (v) => table.mutateRow((x) => x.id === v.id, () => v),
      );
    } else {
      reopenAndResend(inv);
    }
  }

  /**
   * Reopen a revoked invitation into a valid sendable state (and, by default,
   * send it). On a 409 - another admin may have already reopened/changed it -
   * re-sync just that row from the server so the button reflects reality.
   */
  async function reopenAndResend(inv: Invitation) {
    if (busyId) return;
    setBusyId(inv.id);
    setNote(null);
    onError(null);
    try {
      const v = await api.reopenInvitation(headers, inv.id);
      table.mutateRow((x) => x.id === v.id, () => v);
      loadCandidates();
      bumpOverview();
      if (v.status === "entra_unmatched") {
        setNote({
          id: v.id,
          text:
            "Reopened - an Entra match is required before this invitation can be sent. Use “Entra B2B invite”.",
        });
      }
    } catch (e) {
      onError(e instanceof ApiError ? e.message : "Action failed");
      if (e instanceof ApiError && e.status === 409) {
        try {
          const fresh = await api.getInvitation(headers, inv.id);
          table.mutateRow((x) => x.id === fresh.id, () => fresh);
        } catch {
          loadCandidates();
        }
      }
    } finally {
      setBusyId(null);
    }
  }

  const anyFilter = Boolean(table.q) || Object.values(table.filters).some(Boolean);

  return (
    <section id="admin-invitations" hidden={hidden} role="tabpanel" aria-labelledby="admin-tab-invitations">
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Portal Invitations
      </h2>
      <p className="mt-1 max-w-2xl text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Invite people to the portal and track rollout. Sending uses the configured mail transport - in Dev the
        null / no-send transport writes to a dev outbox and emails nobody.
      </p>

      {health && (
        <div
          className="mt-3 inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs font-semibold"
          style={
            health.delivery_enabled
              ? { background: "#eaf5ee", borderColor: "#bfe0cb", color: "#075c34" }
              : { background: "#fff7ed", borderColor: "#f4d3bb", color: "#8c4e21" }
          }
          role="status"
        >
          {health.delivery_label ?? (health.sends_email ? "Delivery enabled" : "Delivery disabled")}
        </div>
      )}

      {health && (
        <details className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          <summary className="cursor-pointer select-none font-medium">Technical details (administrators)</summary>
          <div
            className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 rounded-lg border p-3"
            style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}
          >
            <span>
              <strong>Transport:</strong> {health.transport} {health.sends_email ? "(sends email)" : "(no-send)"}
            </span>
            <span>
              <strong>Policy:</strong> {health.invitation_policy ?? "(unset)"}
            </span>
            <span>
              <strong>Allowlist:</strong>{" "}
              {health.allowlist_enforced === false
                ? "disabled"
                : (health.allowlist ?? []).join(", ") || "empty (nothing can be sent live)"}
            </span>
            {health.shared_mailbox && (
              <span>
                <strong>Mailbox:</strong> {health.shared_mailbox}
              </span>
            )}
            {health.note && <span>{health.note}</span>}
          </div>
        </details>
      )}

      <div hidden={activeSubsection !== "eligible"}>
      {/* ---- Eligible recipients ---- */}
      <h3 id="admin-invitation-candidates" className="mt-6 scroll-mt-28 text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Eligible recipients
      </h3>
      <div className="mt-2 flex flex-wrap items-end gap-3">
        <input
          type="search"
          value={candQuery}
          onChange={(e) => setCandQuery(e.target.value)}
          placeholder="Search by name or email…"
          aria-label="Search recipients"
          className="w-72 dt-control"
        />
        <button type="button" onClick={loadCandidates} className={neutralOutlineBtnCls}>
          Refresh
        </button>
        <div className="flex flex-wrap items-center gap-1.5 relative" data-tour="invitations-refresh-directory">
          <button
            type="button"
            onClick={refreshDirectory}
            disabled={directoryRefreshing}
            className={neutralOutlineBtnCls}
            title="Check Microsoft Entra for current Signed-in/eligible identities"
          >
            {directoryRefreshing ? "Checking Entra directory…" : "Refresh directory"}
          </button>
          <EntraDirectoryInfo
            state={
              directoryRefreshing
                ? "running"
                : directoryError
                  ? "failed"
                  : directoryLastSuccessAt || directorySummary
                    ? "success"
                    : "never"
            }
            lastSuccessAt={directoryLastSuccessAt}
            summary={directorySummary}
            error={directoryError}
          />
        </div>
        {candLoading && <InlineLoader label="Loading eligible recipients…" size="xs" />}
      </div>
      <div className="mt-2 flex flex-wrap items-end gap-3" data-tour="invitations-filter-row">
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>Role
          <select value={candRole} onChange={(e) => setCandRole(e.target.value)} className={`${selectCls} mt-0.5 block`}>
            <option value="">Any</option>{candidateRoles.map((role) => <option key={role} value={role}>{role}</option>)}
          </select>
        </label>
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>Signed in
          <select value={candSignin} onChange={(e) => setCandSignin(e.target.value)} className={`${selectCls} mt-0.5 block`}>
            <option value="">Any</option><option value="true">Yes</option><option value="false">No</option>
          </select>
        </label>
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }} data-tour="invitations-entra-match-filter">Entra match
          <select value={candEntra} onChange={(e) => setCandEntra(e.target.value)} className={`${selectCls} mt-0.5 block`}>
            <option value="">Any</option><option value="oid">Matched by ID</option><option value="email">Matched by email</option><option value="not_synced">Not checked</option><option value="none">None</option>
          </select>
        </label>
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>Invitation
          <select value={candState} onChange={(e) => setCandState(e.target.value)} className={`${selectCls} mt-0.5 block`}>
            <option value="">Any</option>{INV_STATUSES.map((status) => <option key={status} value={status}>{STATUS_LABEL[status]}</option>)}
          </select>
        </label>
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>Sort
          <select value={candSort} onChange={(e) => setCandSort(e.target.value as typeof candSort)} className={`${selectCls} mt-0.5 block`}>
            <option value="name">Name</option><option value="email">Email</option><option value="signin">Signed in</option><option value="entra">Entra match</option><option value="state">Invitation state</option>
          </select>
        </label>
        <button
          type="button"
          onClick={() => { setCandQuery(""); setCandRole(""); setCandSignin(""); setCandEntra(""); setCandState(""); setCandSort("name"); }}
          disabled={!candQuery && !candRole && !candSignin && !candEntra && !candState && candSort === "name"}
          className={`${neutralOutlineBtnCls} disabled:opacity-50 disabled:cursor-not-allowed`}
        >
          Clear
        </button>
      </div>
      <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
        {visibleCandidates.length} eligible recipient{visibleCandidates.length === 1 ? "" : "s"}
        {visibleCandidates.length > CAND_PAGE_SIZE
          ? ` · showing ${(candPageClamped - 1) * CAND_PAGE_SIZE + 1}–${Math.min(candPageClamped * CAND_PAGE_SIZE, visibleCandidates.length)}`
          : ""}
      </p>
      <div className="mt-3 overflow-x-auto rounded-xl border bg-white shadow-sm" style={{ borderColor: "#eadfd8" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              {candidateHeader("Email", "email")}
              {candidateHeader("Name", "name")}
              {candidateHeader("Roles")}
              {candidateHeader("Signed in?", "signin")}
              {candidateHeader("Entra match", "entra")}
              {candidateHeader("Invitation", "state")}
              {candidateHeader("")}
            </tr>
          </thead>
          <tbody>
            {visibleCandidates.length === 0 && !candLoading ? (
              <tr>
                <td colSpan={7} className="px-4 py-4 text-center text-slate-500">
                  No eligible recipients match.
                </td>
              </tr>
            ) : (
              pagedCandidates.map((c) => {
                const already = invitedEmails.has(c.email) || Boolean(c.invitation_state);
                // Dev/UAT only: a recipient can be perfectly eligible for the
                // portal but not yet on the delivery allowlist, so a later
                // Send will be blocked. Surface that now, before the admin
                // wonders why nothing arrived - not as an error, since
                // nothing has failed yet.
                const notApprovedForDelivery =
                  showDeliveryControlsTab &&
                  !already &&
                  controls !== null &&
                  !approvedEmails.has(c.email.trim().toLowerCase());
                return (
                  <tr key={c.email} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                    <td className="px-4 py-2">{c.email}</td>
                    <td className="px-4 py-2">{c.display_name || "—"}</td>
                    <td className="px-4 py-2 text-xs">{c.roles.join(", ") || "—"}</td>
                    <td className="px-4 py-2">{c.has_logged_in ? "Yes" : "No"}</td>
                    <td className="px-4 py-2 text-xs" style={{ color: entraMatchTone(c.entra_match) }}>
                      {ENTRA_MATCH_LABEL[c.entra_match] ?? c.entra_match}
                    </td>
                    <td className="px-4 py-2 text-xs">
                      {c.invitation_state ? STATUS_LABEL[c.invitation_state] ?? c.invitation_state : "—"}
                    </td>
                    <td className="px-4 py-2">
                      {already ? (
                        <span className="text-xs text-slate-400">already invited</span>
                      ) : (
                        <div className="flex flex-col items-start gap-1">
                          <button
                            type="button"
                            disabled={busyId === c.email}
                            onClick={() =>
                              run(
                                c.email,
                                () => api.createInvitation(headers, { email: c.email }),
                                () => {
                                  table.reload();
                                  loadCandidates();
                                },
                              )
                            }
                            className="rounded-lg border border-orange-200 bg-orange-50 px-2.5 py-1.5 text-xs font-semibold text-orange-800 hover:bg-orange-100"
                          >
                            {busyId === c.email ? "Adding…" : "Add invitation"}
                          </button>
                          {notApprovedForDelivery && (
                            <span className="text-[11px]" style={{ color: "var(--dt-text-muted)" }}>
                              Not yet approved for delivery.{" "}
                              <button
                                type="button"
                                onClick={onOpenDeliveryControls}
                                className="underline"
                              >
                                Open Delivery Controls
                              </button>
                            </span>
                          )}
                        </div>
                      )}
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
      {visibleCandidates.length > CAND_PAGE_SIZE && (
        <div className="mt-3">
          <Pagination page={candPageClamped} totalPages={candTotalPages} onChange={setCandPage} />
        </div>
      )}

      </div>

      <div hidden={activeSubsection !== "history"}>
      {/* ---- Invitations ---- */}
      <h3 id="admin-invitation-history" className="mt-6 scroll-mt-28 text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Invitations
      </h3>
      <div className="mt-2 flex flex-wrap items-end gap-3">
        <input
          type="search"
          value={table.q}
          onChange={(e) => table.setQ(e.target.value)}
          placeholder="Search by email…"
          aria-label="Search invitations"
          className="w-64 dt-control"
        />
        <label className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          Status
          <select
            value={table.filters.status ?? ""}
            onChange={(e) => table.setFilter("status", e.target.value)}
            className={`${selectCls} mt-0.5 block`}
          >
            <option value="">Any</option>
            {INV_STATUSES.map((s) => (
              <option key={s} value={s}>
                {STATUS_LABEL[s] ?? s}
              </option>
            ))}
          </select>
        </label>
        {anyFilter && (
          <button type="button" onClick={table.clearFilters} className={neutralOutlineBtnCls}>
            Clear
          </button>
        )}
      </div>

      <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
        {table.totalCount ?? "…"} invitation{table.totalCount === 1 ? "" : "s"}
          {table.loading ? " · refreshing" : ""}
        </p>
        {table.loading && <InlineLoader label="Loading invitations…" size="xs" className="mt-2" />}

      <div className="mt-3 overflow-x-auto rounded-xl border bg-white shadow-sm" style={{ borderColor: "#eadfd8" }}>
        <table className="w-full text-left text-sm">
          <thead style={{ background: "var(--dt-surface-50)" }}>
            <tr>
              <SortableTh col="email" label="Email" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="status" label="Status" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <th className="px-4 py-2 whitespace-nowrap">Delivery</th>
              <SortableTh col="cohort" label="Cohort" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <SortableTh col="sent_at" label="Sent at" sort={table.sort} dir={table.dir} onSort={table.toggleSort} />
              <th className="px-4 py-2 whitespace-nowrap">Attempts</th>
              <th className="px-4 py-2 whitespace-nowrap" />
            </tr>
          </thead>
          <tbody>
            {table.rows.length === 0 && !table.loading ? (
              <tr>
                <td colSpan={7} className="px-4 py-4 text-center text-slate-500">
                  No invitations yet.
                </td>
              </tr>
            ) : (
              table.rows.map((inv) => {
                const busy = busyId === inv.id;
                const canSend = inv.status !== "revoked";
                const isSubmitted = inv.status === "submitted" || inv.status === "retried";
                return (
                  <tr key={inv.id} aria-busy={busy} className="border-t" style={{ borderColor: busy ? "var(--dt-brand-orange-happy, #fcb040)" : "var(--dt-border-base)", background: busy ? "rgba(252,176,64,.06)" : undefined }}>
                    <td className="px-4 py-2">
                      {inv.email}
                      {inv.last_error && (
                        <div className="text-xs text-red-700" title={inv.last_error}>
                          {truncateMessage(inv.last_error)}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-2">
                      <span style={{ color: statusTone(inv.status), fontWeight: 500 }}>
                        {STATUS_LABEL[inv.status] ?? inv.status}
                      </span>
                    </td>
                    <td className="px-4 py-2" title={inv.delivery_reason || undefined}>
                      <span style={{ color: deliveryTone(inv.delivery_status), fontWeight: 500 }}>
                        {DELIVERY_LABEL[inv.delivery_status] ?? inv.delivery_status}
                      </span>
                    </td>
                    <td className="px-4 py-2 text-xs">{inv.cohort || "—"}</td>
                    <td className="px-4 py-2 text-xs">
                      {inv.delivery_status === "sent" && inv.sent_at
                        ? new Date(inv.sent_at).toLocaleString()
                        : "—"}
                    </td>
                    <td className="px-4 py-2 tabular-nums">{inv.send_attempts}</td>
                    <td className="px-4 py-2">
                      <div className="flex flex-wrap gap-2 text-xs">
                        {busy && <InlineLoader label="Updating invitation…" size="xs" />}
                        <button
                          type="button"
                          className="underline"
                          onClick={() => run(inv.id, () => api.previewInvitation(headers, inv.id), setPreview)}
                        >
                          Preview
                        </button>
                        {canSend && !isSubmitted && (
                          <button
                            type="button"
                            disabled={busy}
                            className="text-emerald-700 underline"
                            onClick={() => {
                              if (isProduction) {
                                setProdConfirm({ inv, action: "send" });
                                return;
                              }
                              if (
                                !window.confirm(
                                  `Send the invitation email to ${inv.email} now? Internal test delivery only - this environment never emails a real client.`,
                                )
                              )
                                return;
                              performSend(inv, "send");
                            }}
                          >
                            {busy ? "Sending…" : "Send"}
                          </button>
                        )}
                        {canSend && isSubmitted && (
                          <button
                            type="button"
                            disabled={busy}
                            className="text-emerald-700 underline"
                            onClick={() => {
                              if (isProduction) {
                                setProdConfirm({ inv, action: "resend" });
                                return;
                              }
                              if (
                                !window.confirm(
                                  `Resend the invitation to ${inv.email}? Internal test delivery only - this environment never emails a real client.`,
                                )
                              )
                                return;
                              performSend(inv, "resend");
                            }}
                          >
                            {busy ? "Resending…" : "Resend"}
                          </button>
                        )}
                        {inv.status === "entra_unmatched" && (
                          <button
                            type="button"
                            disabled={busy}
                            className="underline"
                            onClick={() =>
                              run(
                                inv.id,
                                () => api.entraB2bInvite(headers, inv.id),
                                (v) => table.mutateRow((x) => x.id === v.id, () => v),
                              )
                            }
                          >
                            Entra B2B invite
                          </button>
                        )}
                        {inv.status !== "revoked" && (
                          <button
                            type="button"
                            disabled={busy}
                            className="text-red-700 underline"
                            onClick={() => {
                              if (!window.confirm(`Revoke the invitation to ${inv.email}?`)) return;
                              run(
                                inv.id,
                                () => api.revokeInvitation(headers, inv.id),
                                (v) => table.mutateRow((x) => x.id === v.id, () => v),
                              );
                            }}
                          >
                            Revoke
                          </button>
                        )}
                        {inv.status === "revoked" && (
                          <button
                            type="button"
                            disabled={busy}
                            className={neutralOutlineBtnCls}
                            onClick={() => {
                              if (isProduction) {
                                setProdConfirm({ inv, action: "reopen" });
                                return;
                              }
                              if (
                                !window.confirm(
                                  `Reopen and resend the previously revoked invitation to ${inv.email}? The revocation remains in the audit history.`,
                                )
                              )
                                return;
                              performSend(inv, "reopen");
                            }}
                          >
                            {busy ? "Reopening…" : "Reopen and resend"}
                          </button>
                        )}
                        {note?.id === inv.id && (
                          <span className="text-xs" style={{ color: "var(--dt-text-muted)" }} role="status">
                            {note.text}
                          </span>
                        )}
                      </div>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
      <div className="mt-3">
        <Pagination page={table.page} totalPages={table.totalPages} onChange={table.setPage} />
      </div>
      </div>

      {showDeliveryControlsTab && (
        <div hidden={activeSubsection !== "controls"}>
          <DeliveryControlsPanel
            hidden={activeSubsection !== "controls"}
            headers={headers}
            active={activeSubsection === "controls" && showDeliveryControlsTab}
          />
        </div>
      )}

      {preview && (
        <div
          role="dialog"
          aria-label="Invitation email preview"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          onClick={() => setPreview(null)}
        >
          <div
            className="max-h-[85vh] w-full max-w-xl overflow-auto rounded-lg bg-white p-4 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2 flex items-center justify-between">
              <h4 className="text-sm font-semibold">Preview — {preview.recipient_email}</h4>
              <button type="button" onClick={() => setPreview(null)} className="text-sm underline">
                Close
              </button>
            </div>
            {preview.is_non_production && (
              <p
                className="mb-1 rounded border px-2 py-1 text-[11px] font-medium"
                style={{ background: "#fff7ed", borderColor: "#f4d3bb", color: "#8c4e21" }}
              >
                {(preview.environment || "non-production").toUpperCase()} — internal test invitation only
              </p>
            )}
            <p className="text-xs text-slate-500">Subject: {preview.subject}</p>
            {preview.recipient_roles.length > 0 && (
              <p className="text-xs text-slate-500">Roles at send time: {preview.recipient_roles.join(", ")}</p>
            )}
            <div
              className="mt-2 rounded border"
              style={{ borderColor: "var(--dt-border-base)" }}
              // The body is server-rendered sanitised HTML from our own
              // template (inline CSS only, no scripts / external assets).
              dangerouslySetInnerHTML={{ __html: preview.html_body }}
            />
          </div>
        </div>
      )}

      {prodConfirm && (
        <div
          role="dialog"
          aria-label="Production invitation"
          aria-modal="true"
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          onClick={() => setProdConfirm(null)}
        >
          <div
            className="w-full max-w-md rounded-lg bg-white p-5 shadow-xl"
            style={{ border: "1px solid var(--dt-brand-red, #bf1e2e)" }}
            onClick={(e) => e.stopPropagation()}
          >
            <h4 className="text-sm font-bold" style={{ color: "var(--dt-brand-red, #bf1e2e)" }}>
              Production invitation
            </h4>
            <p className="mt-2 text-sm" style={{ color: "var(--dt-text-primary)" }}>
              You are about to send a live Customer Portal invitation to an external recipient.
              Confirm the recipient and organization before continuing.
            </p>
            <dl className="mt-3 space-y-1 rounded-md p-3 text-xs" style={{ background: "var(--dt-surface-50)" }}>
              <div className="flex justify-between gap-3">
                <dt className="font-medium" style={{ color: "var(--dt-text-muted)" }}>Recipient name</dt>
                <dd>{prodConfirm.inv.email.split("@")[0]}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="font-medium" style={{ color: "var(--dt-text-muted)" }}>Recipient email</dt>
                <dd className="break-all text-right">{prodConfirm.inv.email}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="font-medium" style={{ color: "var(--dt-text-muted)" }}>Client / organization</dt>
                <dd>{prodConfirm.inv.cohort || "—"}</dd>
              </div>
              <div className="flex justify-between gap-3">
                <dt className="font-medium" style={{ color: "var(--dt-text-muted)" }}>Production portal URL</dt>
                <dd className="break-all text-right">{health?.portal_url || "https://customerportal.dijitalteam.com"}</dd>
              </div>
            </dl>
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setProdConfirm(null)}
                className={neutralOutlineBtnCls}
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={() => {
                  const { inv, action } = prodConfirm;
                  setProdConfirm(null);
                  performSend(inv, action);
                }}
                className="rounded-lg px-3 py-1.5 text-xs font-semibold text-white"
                style={{ background: "var(--dt-brand-red, #bf1e2e)" }}
              >
                Send live invitation
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
