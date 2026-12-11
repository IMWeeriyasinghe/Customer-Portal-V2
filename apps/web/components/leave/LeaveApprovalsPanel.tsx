"use client";

/**
 * Team Member Leave Approval (v2.28.0) - the "Leave Approvals" tab of /leave.
 *
 * An additional, optional channel: BambooHR's own approval flow is unchanged.
 * The server decides who may act and on which requests; this component only
 * reflects `can_act` / `read_only` from the API. A decision is submitted once
 * (never retried); an unconfirmed outcome is shown as "Confirmation pending"
 * with a "Check status" action that only READS BambooHR.
 */
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useSearchParams } from "next/navigation";
import { useAuthContext } from "@/lib/AuthContext";
import {
  api,
  ApiError,
  type LeaveApprovalDecisionInfo,
  type LeaveApprovalDisplayStatus,
  type LeaveApprovalList,
  type LeaveApprovalRow,
  type LeaveApprovalStatusFilter,
  type Me,
} from "@/lib/api";
import { useMe } from "@/lib/MeContext";
import { notifyLeaveApprovalsChanged } from "@/lib/useLeaveApprovalCount";
import { ApprovalHistoryList, ApprovalSourceCell, ProvenanceDetails, SyntheticBadge } from "./ApprovalProvenance";

export const WRITEBACK_DISABLED_TEXT =
  "BambooHR write-back is disabled in this environment. Decisions cannot be submitted.";
import { EmptyState, ErrorState } from "../ui/EmptyState";
import { Pagination } from "../ui/Pagination";
import { SkeletonBlock } from "../ui/Skeleton";

export const DISPLAY_STATUS_LABEL: Record<LeaveApprovalDisplayStatus, string> = {
  pending_approval: "Pending approval",
  processing: "Processing",
  approved: "Approved",
  rejected: "Rejected",
  cancelled: "Cancelled",
  confirmation_pending: "Confirmation pending",
  submission_failed: "Submission failed",
};

const STATUS_TONE: Record<LeaveApprovalDisplayStatus, "success" | "danger" | "neutral" | "warning"> = {
  pending_approval: "warning",
  processing: "neutral",
  approved: "success",
  rejected: "danger",
  cancelled: "neutral",
  confirmation_pending: "warning",
  submission_failed: "danger",
};

const STATUS_FILTERS: { value: LeaveApprovalStatusFilter; label: string }[] = [
  { value: "pending", label: "Pending" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "cancelled", label: "Cancelled" },
  { value: "all", label: "All" },
];

const NOTE_MAX = 500;

export function ApprovalStatusBadge({ status }: { status: LeaveApprovalDisplayStatus }) {
  const tone = STATUS_TONE[status] ?? "neutral";
  const style =
    tone === "warning"
      ? { background: "rgba(252, 176, 64, .16)", borderColor: "rgba(252, 176, 64, .55)", color: "var(--dt-text-primary)" }
      : {
          background: `var(--dt-status-${tone}-bg)`,
          borderColor: `var(--dt-status-${tone}-border)`,
          color: `var(--dt-status-${tone}-text)`,
        };
  return (
    <span className="inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium" style={style}>
      {DISPLAY_STATUS_LABEL[status] ?? status}
    </span>
  );
}

function formatDate(iso: string | null | undefined): string {
  if (!iso) return "-";
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

function formatAmount(row: LeaveApprovalRow): string {
  const n = Number(row.amount);
  const unit = (row.units || "hours").toLowerCase();
  const singular = unit.endsWith("s") ? unit.slice(0, -1) : unit;
  return `${Number.isInteger(n) ? n : n.toFixed(2)} ${n === 1 ? singular : unit}`;
}

/** Every authorised current client (server-resolved); falls back to the primary. */
export function clientNames(row: LeaveApprovalRow): string[] {
  const list = row.clients && row.clients.length ? row.clients : row.client ? [row.client] : [];
  return list.map((c) => c.name);
}

/** Table label: "-" when none, "Acme" for one, "Acme +1" for several. */
export function clientLabel(row: LeaveApprovalRow): string {
  const names = clientNames(row);
  if (names.length === 0) return "-";
  const first = row.client?.name && names.includes(row.client.name) ? row.client.name : names[0];
  return names.length > 1 ? `${first} +${names.length - 1}` : first;
}

/**
 * Who decided. "In the portal by X" only when the server confirms the actor;
 * a matching BambooHR outcome after an unconfirmed portal submission is
 * never attributed to the portal user.
 */
export function decidedLabel(d: LeaveApprovalDecisionInfo): string {
  if (d.source === "portal") return `In the portal${d.actor_name ? ` by ${d.actor_name}` : ""}`;
  if (d.portal_attempted) return "In BambooHR · actor unconfirmed";
  return "In BambooHR";
}

function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message || "Something went wrong.";
  return "Something went wrong. Please try again.";
}

/** Only Portal Administrators / Super Administrators may manage synthetic
 *  test data; the API enforces the same rule (and refuses during View-As). */
function canManageSynthetic(me: Me | null): boolean {
  const roles = me?.roles ?? [];
  return Boolean(me && !me.viewing_as && (roles.includes("portal_administrator") || roles.includes("portal_super_administrator")));
}

export function LeaveApprovalsPanel() {
  const { headers } = useAuthContext();
  const { me } = useMe();
  const searchParams = useSearchParams();
  const deepLinkId = searchParams.get("request");
  const [syntheticBusy, setSyntheticBusy] = useState(false);

  const [status, setStatus] = useState<LeaveApprovalStatusFilter>("pending");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [leaveType, setLeaveType] = useState("");
  const [clientId, setClientId] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<LeaveApprovalList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [selected, setSelected] = useState<LeaveApprovalRow | null>(null);
  const [notice, setNotice] = useState<{ tone: "success" | "danger" | "neutral"; text: string } | null>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);

  // Debounced search.
  useEffect(() => {
    const t = setTimeout(() => {
      setSearch(q.trim());
      setPage(1);
    }, 300);
    return () => clearTimeout(t);
  }, [q]);

  useEffect(() => {
    if (!headers) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .listLeaveApprovals(headers, {
        status,
        q: search,
        leave_type: leaveType,
        client_id: clientId,
        date_from: dateFrom,
        date_to: dateTo,
        page,
      })
      .then((d) => {
        if (!cancelled) setData(d);
      })
      .catch((err) => {
        if (!cancelled) setError(errorMessage(err));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [headers, status, search, leaveType, clientId, dateFrom, dateTo, page, reloadKey]);

  // Email deep link: /leave?tab=approvals&request=<id> opens that request.
  useEffect(() => {
    if (!headers || !deepLinkId) return;
    let cancelled = false;
    api
      .getLeaveApproval(headers, deepLinkId)
      .then((row) => {
        if (!cancelled) setSelected(row);
      })
      .catch(() => {
        if (!cancelled)
          setNotice({ tone: "neutral", text: "That leave request is no longer available to you." });
      });
    return () => {
      cancelled = true;
    };
  }, [headers, deepLinkId]);

  const refresh = useCallback(() => {
    setReloadKey((k) => k + 1);
    notifyLeaveApprovalsChanged();
  }, []);

  const onUpdated = useCallback(
    (row: LeaveApprovalRow | null, message: { tone: "success" | "danger" | "neutral"; text: string }) => {
      if (row) setSelected(row);
      setNotice(message);
      refresh();
    },
    [refresh],
  );

  const totalPages = data ? Math.max(1, Math.ceil(data.total / data.page_size)) : 1;
  const filtersActive = !!(search || leaveType || clientId || dateFrom || dateTo);

  return (
    <section aria-labelledby="leave-approvals-heading" className="mt-6 space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="leave-approvals-heading" className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Team Member Leave Approval
          </h2>
          <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>
            Approve or reject leave requested by your team members. Decisions are sent to BambooHR as final.
          </p>
        </div>
        <button
          type="button"
          onClick={refresh}
          className="rounded-md border px-3 py-1.5 text-sm font-medium"
          style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
        >
          ↻ Refresh
        </button>
      </div>

      {data && data.writeback_enabled === false && (
        <p
          role="status"
          data-testid="writeback-disabled-banner"
          className="rounded-md border px-3 py-2 text-sm"
          style={{ borderColor: "var(--dt-status-danger-border)", background: "var(--dt-status-danger-bg)", color: "var(--dt-status-danger-text)" }}
        >
          {WRITEBACK_DISABLED_TEXT}
          {data.synthetic_enabled ? " Synthetic test requests can still be decided; BambooHR is not changed." : ""}
        </p>
      )}

      {data?.synthetic_enabled && !data.read_only && canManageSynthetic(me) && (
        <div
          className="flex flex-wrap items-center gap-2 rounded-md border border-dashed px-3 py-2 text-sm"
          data-testid="synthetic-controls"
          style={{ borderColor: "var(--dt-border-default)", color: "var(--dt-text-muted)" }}
        >
          <span>
            Synthetic test data (this environment only). It is labelled everywhere and never changes BambooHR.
          </span>
          <button
            type="button"
            disabled={syntheticBusy || !headers}
            className="rounded-md border px-2.5 py-1 text-xs font-medium disabled:opacity-50"
            style={{ borderColor: "var(--dt-border-default)", color: "var(--dt-text-primary)" }}
            onClick={async () => {
              if (!headers) return;
              setSyntheticBusy(true);
              try {
                const r = await api.seedSyntheticLeaveApprovals(headers);
                setNotice({
                  tone: "success",
                  text: r.created
                    ? `Synthetic test data loaded: ${r.requests} requests for ${r.client_name}.`
                    : `Synthetic test data is already loaded (${r.client_name}).`,
                });
                setPage(1);
                setReloadKey((k) => k + 1);
              } catch (err) {
                setNotice({ tone: "danger", text: errorMessage(err) });
              } finally {
                setSyntheticBusy(false);
              }
            }}
          >
            Load synthetic test data
          </button>
          <button
            type="button"
            disabled={syntheticBusy || !headers}
            className="rounded-md border px-2.5 py-1 text-xs font-medium disabled:opacity-50"
            style={{ borderColor: "var(--dt-border-default)", color: "var(--dt-text-primary)" }}
            onClick={async () => {
              if (!headers) return;
              if (!window.confirm("Remove all synthetic test data from this environment?")) return;
              setSyntheticBusy(true);
              try {
                await api.removeSyntheticLeaveApprovals(headers);
                setNotice({ tone: "neutral", text: "Synthetic test data removed." });
                setPage(1);
                setReloadKey((k) => k + 1);
              } catch (err) {
                setNotice({ tone: "danger", text: errorMessage(err) });
              } finally {
                setSyntheticBusy(false);
              }
            }}
          >
            Remove synthetic test data
          </button>
        </div>
      )}

      {data?.read_only && (
        <p
          role="status"
          className="rounded-md border px-3 py-2 text-sm"
          style={{ borderColor: "var(--dt-status-neutral-border)", background: "var(--dt-status-neutral-bg)", color: "var(--dt-status-neutral-text)" }}
        >
          Read-only while viewing as another user. Decisions are not available.
        </p>
      )}

      {notice && (
        <div
          role={notice.tone === "danger" ? "alert" : "status"}
          className="flex items-start justify-between gap-3 rounded-md border px-3 py-2 text-sm"
          style={{
            borderColor: `var(--dt-status-${notice.tone}-border)`,
            background: `var(--dt-status-${notice.tone}-bg)`,
            color: `var(--dt-status-${notice.tone}-text)`,
          }}
        >
          <span>{notice.text}</span>
          <button type="button" onClick={() => setNotice(null)} aria-label="Dismiss message" className="font-semibold">
            ×
          </button>
        </div>
      )}

      {/* Summary chips double as quick status filters. */}
      <div className="flex flex-wrap gap-2" role="group" aria-label="Request summary">
        {(
          [
            ["pending", "Pending", data?.summary.pending],
            ["approved", "Approved", data?.summary.approved],
            ["rejected", "Rejected", data?.summary.rejected],
          ] as const
        ).map(([value, label, n]) => (
          <button
            key={value}
            type="button"
            aria-pressed={status === value}
            onClick={() => {
              setStatus(value);
              setPage(1);
            }}
            className="rounded-full border px-3 py-1.5 text-sm font-medium"
            style={
              status === value
                ? { background: "var(--dt-pill-active-bg)", borderColor: "var(--dt-pill-active-border)", color: "var(--dt-pill-active-text)" }
                : { borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }
            }
          >
            {label} <span className="font-semibold">{n ?? "–"}</span>
          </button>
        ))}
        {data && (
          <span className="self-center text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Approved and rejected: last {data.summary.history_window_days} days
          </span>
        )}
      </div>

      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-6">
        <label className="text-xs font-medium lg:col-span-2" style={{ color: "var(--dt-text-secondary)" }}>
          Search team member
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Name"
            className="mt-1 block w-full rounded-md border px-2 py-1.5 text-sm"
            style={{ borderColor: "var(--dt-border-medium)", background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
          />
        </label>
        <label className="text-xs font-medium" style={{ color: "var(--dt-text-secondary)" }}>
          Status
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value as LeaveApprovalStatusFilter);
              setPage(1);
            }}
            className="mt-1 block w-full rounded-md border px-2 py-1.5 text-sm"
            style={{ borderColor: "var(--dt-border-medium)", background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
          >
            {STATUS_FILTERS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs font-medium" style={{ color: "var(--dt-text-secondary)" }}>
          Leave type
          <select
            value={leaveType}
            onChange={(e) => {
              setLeaveType(e.target.value);
              setPage(1);
            }}
            className="mt-1 block w-full rounded-md border px-2 py-1.5 text-sm"
            style={{ borderColor: "var(--dt-border-medium)", background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
          >
            <option value="">All types</option>
            {(data?.leave_types ?? []).map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <label className="text-xs font-medium" style={{ color: "var(--dt-text-secondary)" }}>
          From
          <input
            type="date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
            className="mt-1 block w-full rounded-md border px-2 py-1.5 text-sm"
            style={{ borderColor: "var(--dt-border-medium)", background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
          />
        </label>
        <label className="text-xs font-medium" style={{ color: "var(--dt-text-secondary)" }}>
          To
          <input
            type="date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
            className="mt-1 block w-full rounded-md border px-2 py-1.5 text-sm"
            style={{ borderColor: "var(--dt-border-medium)", background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
          />
        </label>
        {data && data.clients.length > 1 && (
          <label className="text-xs font-medium lg:col-span-2" style={{ color: "var(--dt-text-secondary)" }}>
            Client
            <select
              value={clientId}
              onChange={(e) => {
                setClientId(e.target.value);
                setPage(1);
              }}
              className="mt-1 block w-full rounded-md border px-2 py-1.5 text-sm"
              style={{ borderColor: "var(--dt-border-medium)", background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
            >
              <option value="">All clients</option>
              {data.clients.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {loading && !data ? (
        <SkeletonBlock className="h-72 w-full" />
      ) : error ? (
        <ErrorState message={error} onRetry={() => setReloadKey((k) => k + 1)} />
      ) : !data || data.rows.length === 0 ? (
        <EmptyState
          title={status === "pending" && !filtersActive ? "No leave requests are waiting for approval" : "No matching leave requests"}
          subtitle={filtersActive ? "Try clearing the filters." : undefined}
        />
      ) : (
        <div className="overflow-x-auto rounded-xl border" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-white)" }} aria-busy={loading}>
          <table className="w-full text-left text-sm">
            <caption className="sr-only">Team member leave requests</caption>
            <thead style={{ color: "var(--dt-text-muted)" }}>
              <tr className="border-b text-xs uppercase tracking-wide" style={{ borderColor: "var(--dt-border-base)" }}>
                <th scope="col" className="px-3 py-2">Team member</th>
                {(data.is_global || data.clients.length > 1) && <th scope="col" className="px-3 py-2">Client</th>}
                <th scope="col" className="px-3 py-2">Leave type</th>
                <th scope="col" className="px-3 py-2">Dates</th>
                <th scope="col" className="px-3 py-2">Amount</th>
                <th scope="col" className="px-3 py-2">Submitted</th>
                <th scope="col" className="px-3 py-2">Status</th>
                <th scope="col" className="px-3 py-2">Approval Source / By</th>
                <th scope="col" className="px-3 py-2"><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map((row) => (
                <tr key={row.id} className="border-b last:border-0" style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-primary)" }}>
                  <td className="px-3 py-2 font-medium">
                    {row.employee_name}
                    {row.synthetic && <div className="mt-0.5"><SyntheticBadge /></div>}
                  </td>
                  {(data.is_global || data.clients.length > 1) && (
                    <td className="px-3 py-2" title={clientNames(row).join(", ") || undefined}>{clientLabel(row)}</td>
                  )}
                  <td className="px-3 py-2">{row.leave_type}</td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    {formatDate(row.start_date)}
                    {row.end_date !== row.start_date ? ` to ${formatDate(row.end_date)}` : ""}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">{formatAmount(row)}</td>
                  <td className="px-3 py-2 whitespace-nowrap">{formatDate(row.submitted_at)}</td>
                  <td className="px-3 py-2"><ApprovalStatusBadge status={row.display_status} /></td>
                  <td className="px-3 py-2"><ApprovalSourceCell approval={row.provenance} /></td>
                  <td className="px-3 py-2 text-right">
                    <button
                      type="button"
                      onClick={(e) => {
                        returnFocusRef.current = e.currentTarget;
                        setSelected(row);
                      }}
                      className="rounded-md border px-2.5 py-1 text-xs font-semibold"
                      style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
                      aria-label={`${row.can_act ? "Review" : "View"} leave request for ${row.employee_name}`}
                    >
                      {row.can_act ? "Review" : "View"}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {data && data.total > data.page_size && (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <span className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            {data.total} requests · page {page} of {totalPages}
          </span>
          <Pagination page={page} totalPages={totalPages} onChange={setPage} />
        </div>
      )}

      {selected && (
        <ReviewDrawer
          row={selected}
          readOnly={!!data?.read_only}
          writebackDisabled={data?.writeback_enabled === false}
          onClose={() => {
            setSelected(null);
            returnFocusRef.current?.focus();
          }}
          onUpdated={onUpdated}
        />
      )}
    </section>
  );
}

// ---------------- Review drawer ----------------
type Pending = { decision: "approve" | "reject" } | null;

function ReviewDrawer({
  row: initialRow,
  readOnly,
  writebackDisabled = false,
  onClose,
  onUpdated,
}: {
  row: LeaveApprovalRow;
  readOnly: boolean;
  writebackDisabled?: boolean;
  onClose: () => void;
  onUpdated: (row: LeaveApprovalRow | null, notice: { tone: "success" | "danger" | "neutral"; text: string }) => void;
}) {
  const { headers } = useAuthContext();
  const titleId = useId();
  const [note, setNote] = useState("");
  const [confirming, setConfirming] = useState<Pending>(null);
  const [submitting, setSubmitting] = useState(false);
  const [checking, setChecking] = useState(false);
  const [inlineError, setInlineError] = useState<string | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const [detail, setDetail] = useState<LeaveApprovalRow | null>(null);
  // The single-request read carries the history; fall back to the list row.
  const row = detail && detail.id === initialRow.id && !initialRow.history ? detail : initialRow;

  useEffect(() => {
    closeRef.current?.focus();
  }, []);

  useEffect(() => {
    if (initialRow.history || !headers) return;
    let cancelled = false;
    Promise.resolve()
      .then(() => api.getLeaveApproval(headers, initialRow.id))
      .then((r) => {
        if (!cancelled && r) setDetail(r);
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [headers, initialRow.id, initialRow.history]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting && !confirming) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, submitting, confirming]);

  const canAct = row.can_act && !readOnly;

  const submit = async (decision: "approve" | "reject") => {
    if (submitting) return; // one POST per confirmation - never retried
    setSubmitting(true);
    setInlineError(null);
    try {
      const result = await api.decideLeaveRequest(headers, row.id, {
        decision,
        request_version: row.request_version,
        ...(note.trim() ? { note: note.trim() } : {}),
      });
      setConfirming(null);
      onUpdated(result.request, {
        tone: result.state === "confirmed" ? "success" : "neutral",
        text: result.message,
      });
    } catch (err) {
      setConfirming(null);
      const msg = errorMessage(err);
      setInlineError(msg);
      onUpdated(null, { tone: "danger", text: msg });
    } finally {
      setSubmitting(false);
    }
  };

  const checkStatus = async () => {
    setChecking(true);
    setInlineError(null);
    try {
      const fresh = await api.checkLeaveDecisionStatus(headers, row.id);
      onUpdated(fresh, {
        tone: fresh.display_status === "confirmation_pending" ? "neutral" : "success",
        text:
          fresh.display_status === "confirmation_pending"
            ? "BambooHR has not confirmed this yet. Please check again shortly."
            : `Status updated: ${DISPLAY_STATUS_LABEL[fresh.display_status]}.`,
      });
    } catch (err) {
      setInlineError(errorMessage(err));
    } finally {
      setChecking(false);
    }
  };

  // Portalled to <body>: inside the page's stacking context the sticky
  // app header would otherwise paint over the overlay.
  return createPortal(
    <div className="fixed inset-0 z-50 flex justify-end" style={{ background: "rgba(15, 11, 10, .35)" }}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="flex h-full w-full max-w-md flex-col overflow-y-auto shadow-2xl"
        style={{ background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
      >
        <div className="flex items-start justify-between gap-3 border-b px-5 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <div>
            <h3 id={titleId} className="text-base font-semibold">
              Leave request: {row.employee_name}
            </h3>
            <div className="mt-1 flex flex-wrap gap-1">
              <ApprovalStatusBadge status={row.display_status} />
              {row.synthetic && <SyntheticBadge />}
            </div>
          </div>
          <button ref={closeRef} type="button" onClick={onClose} disabled={submitting} aria-label="Close" className="text-xl leading-none">
            ×
          </button>
        </div>

        <dl className="grid grid-cols-2 gap-x-4 gap-y-3 px-5 py-4 text-sm">
          {clientNames(row).length > 0 && (
            <>
              <dt style={{ color: "var(--dt-text-muted)" }}>{clientNames(row).length > 1 ? "Clients" : "Client"}</dt>
              <dd>{clientNames(row).join(", ")}</dd>
            </>
          )}
          <dt style={{ color: "var(--dt-text-muted)" }}>Leave type</dt>
          <dd>{row.leave_type}</dd>
          <dt style={{ color: "var(--dt-text-muted)" }}>Dates</dt>
          <dd>
            {formatDate(row.start_date)}
            {row.end_date !== row.start_date ? ` to ${formatDate(row.end_date)}` : ""}
          </dd>
          <dt style={{ color: "var(--dt-text-muted)" }}>Amount</dt>
          <dd>{formatAmount(row)}</dd>
          <dt style={{ color: "var(--dt-text-muted)" }}>Submitted</dt>
          <dd>{formatDate(row.submitted_at)}</dd>
          {row.decision && (row.decision.source === "portal" || row.decision.source === "bamboohr") && (
            <>
              <dt style={{ color: "var(--dt-text-muted)" }}>Decided</dt>
              <dd>
                {decidedLabel(row.decision)}
                {row.decision.decided_at ? `, ${formatDate(row.decision.decided_at)}` : ""}
              </dd>
            </>
          )}
        </dl>

        {row.provenance && (
          <div className="border-t px-5 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <ProvenanceDetails approval={row.provenance} />
          </div>
        )}
        {row.history && (
          <div className="border-t px-5 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <h4 className="mb-2 text-sm font-semibold">History</h4>
            <ApprovalHistoryList events={row.history} />
          </div>
        )}

        {row.display_status === "confirmation_pending" && (
          <div className="mx-5 mb-4 rounded-md border px-3 py-2 text-sm" style={{ borderColor: "var(--dt-status-neutral-border)", background: "var(--dt-status-neutral-bg)" }}>
            <p>Your decision was sent, but BambooHR has not confirmed it yet. Do not submit it again.</p>
            {!readOnly && (
              <button
                type="button"
                onClick={checkStatus}
                disabled={checking}
                className="mt-2 rounded-md border px-2.5 py-1 text-xs font-semibold disabled:opacity-50"
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                {checking ? "Checking…" : "Check status"}
              </button>
            )}
          </div>
        )}

        {inlineError && (
          <p role="alert" className="mx-5 mb-3 text-sm" style={{ color: "var(--dt-status-danger-text)" }}>
            {inlineError}
          </p>
        )}

        {!canAct && !readOnly && writebackDisabled && !row.synthetic && row.status === "requested" && (
          <div className="mt-auto space-y-2 border-t px-5 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <p className="text-sm" style={{ color: "var(--dt-status-danger-text)" }}>{WRITEBACK_DISABLED_TEXT}</p>
            <div className="flex gap-2">
              <button type="button" disabled className="flex-1 rounded-md px-3 py-2 text-sm font-semibold text-white opacity-50" style={{ background: "var(--dt-brand-green)" }}>
                Approve
              </button>
              <button type="button" disabled className="flex-1 rounded-md px-3 py-2 text-sm font-semibold text-white opacity-50" style={{ background: "var(--dt-brand-red)" }}>
                Reject
              </button>
            </div>
          </div>
        )}

        {canAct && (
          <div className="mt-auto space-y-3 border-t px-5 py-4" style={{ borderColor: "var(--dt-border-base)" }}>
            <label className="block text-sm font-medium">
              Note to BambooHR (optional)
              <textarea
                value={note}
                maxLength={NOTE_MAX}
                onChange={(e) => setNote(e.target.value)}
                rows={3}
                className="mt-1 block w-full rounded-md border px-2 py-1.5 text-sm"
                style={{ borderColor: "var(--dt-border-medium)", background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
              />
              <span className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                {note.length}/{NOTE_MAX}
              </span>
            </label>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => setConfirming({ decision: "approve" })}
                disabled={submitting}
                className="flex-1 rounded-md px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"
                style={{ background: "var(--dt-brand-green)" }}
              >
                Approve
              </button>
              <button
                type="button"
                onClick={() => setConfirming({ decision: "reject" })}
                disabled={submitting}
                className="flex-1 rounded-md px-3 py-2 text-sm font-semibold text-white disabled:opacity-50"
                style={{ background: "var(--dt-brand-red)" }}
              >
                Reject
              </button>
            </div>
          </div>
        )}
      </div>

      {confirming && (
        <ConfirmDialog
          decision={confirming.decision}
          name={row.employee_name}
          submitting={submitting}
          onCancel={() => setConfirming(null)}
          onConfirm={() => submit(confirming.decision)}
        />
      )}
    </div>,
    document.body,
  );
}

function ConfirmDialog({
  decision,
  name,
  submitting,
  onCancel,
  onConfirm,
}: {
  decision: "approve" | "reject";
  name: string;
  submitting: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const titleId = useId();
  const descId = useId();
  const cancelRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    cancelRef.current?.focus();
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) onCancel();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onCancel, submitting]);
  const verb = decision === "approve" ? "Approve" : "Reject";
  // Portalled to <body>: inside the page's stacking context the sticky
  // app header would otherwise paint over the overlay.
  return createPortal(
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4" style={{ background: "rgba(15, 11, 10, .45)" }}>
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        className="w-full max-w-sm rounded-xl p-5 shadow-2xl"
        style={{ background: "var(--dt-surface-white)", color: "var(--dt-text-primary)" }}
      >
        <h4 id={titleId} className="text-base font-semibold">
          {verb} this leave request?
        </h4>
        <p id={descId} className="mt-2 text-sm" style={{ color: "var(--dt-text-secondary)" }}>
          {name}&apos;s request will be {decision === "approve" ? "approved" : "rejected"} in BambooHR as a final
          decision. This cannot be undone from the portal.
        </p>
        <div className="mt-4 flex justify-end gap-2">
          <button
            ref={cancelRef}
            type="button"
            onClick={onCancel}
            disabled={submitting}
            className="rounded-md border px-3 py-1.5 text-sm font-medium"
            style={{ borderColor: "var(--dt-border-medium)" }}
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={submitting}
            aria-busy={submitting}
            className="rounded-md px-3 py-1.5 text-sm font-semibold text-white disabled:opacity-60"
            style={{ background: decision === "approve" ? "var(--dt-brand-green)" : "var(--dt-brand-red)" }}
          >
            {submitting ? "Submitting…" : `Yes, ${verb.toLowerCase()}`}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
