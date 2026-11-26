"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { MerchandiseRequestView } from "@/components/services/MerchandiseRequestView";
import { formatDate, formatFileSize } from "@/components/services/servicesShared";
import { EmptyState, ErrorState } from "@/components/ui/EmptyState";
import { SkeletonTableRows } from "@/components/ui/Skeleton";
import {
  api,
  ApiError,
  type AdminMerchandiseRequest,
  type AuthHeaders,
  type DirectoryOwnerMatch,
  type DirectoryPerson,
  type HubSpotCheck,
  type HubSpotCheckItem,
  type MerchandiseStatus,
} from "@/lib/api";
import { DirectorySearchInput } from "@/components/admin/DirectorySearchInput";

const PAGE_SIZE = 25;
const STATUSES: { value: "" | MerchandiseStatus; label: string }[] = [
  { value: "", label: "All statuses" },
  { value: "UNCERTAIN", label: "Needs confirmation" },
  { value: "SUBMITTED", label: "Submitted to HubSpot" },
  { value: "RECORDED_ONLY", label: "Recorded only (HubSpot off)" },
  { value: "FAILED", label: "Failed" },
  { value: "PENDING", label: "In progress" },
];
const DETAIL_LABELS: Record<string, string> = {
  size: "Size",
  colour: "Colour",
  design: "Design",
  value: "Value (AUD)",
  message: "Message",
  delivery_date: "Delivery date",
};

function formatDateTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

const STATUS_STYLE: Record<MerchandiseStatus, string> = {
  SUBMITTED: "bg-green-100 text-green-900",
  RECORDED_ONLY: "bg-slate-100 text-slate-700",
  UNCERTAIN: "bg-amber-100 text-amber-900",
  FAILED: "bg-red-100 text-red-800",
  PENDING: "bg-blue-100 text-blue-900",
};

/**
 * Management → Merchandise Requests (merchandise_requests.view). A read-only
 * log plus the reconciliation tools for requests whose HubSpot outcome is
 * unknown (UNCERTAIN): search HubSpot again, link a ticket found manually, or -
 * after confirming in HubSpot that none exists - release it for the requester
 * to retry. Writes are disabled during View-As (the API refuses them too).
 */
export function MerchandiseRequestsSection({
  headers,
  active,
  viewAsActive,
}: {
  headers: AuthHeaders;
  active: boolean;
  viewAsActive: boolean;
}) {
  const [adminTab, setAdminTab] = useState<"requests" | "settings">("requests");
  const [statusFilter, setStatusFilter] = useState<"" | MerchandiseStatus>("");
  const [page, setPage] = useState(1);
  const [items, setItems] = useState<AdminMerchandiseRequest[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [resolving, setResolving] = useState<{ id: string; mode: "release" | "link" } | null>(null);
  const [note, setNote] = useState("");
  const [ticketId, setTicketId] = useState("");
  const [showPreview, setShowPreview] = useState(false);
  const generation = useRef(0);

  const load = useCallback(async () => {
    if (!headers) return;
    const mine = ++generation.current;
    setLoading(true);
    setLoadError(null);
    try {
      const res = await api.listAdminMerchandiseRequests(headers, {
        status: statusFilter || undefined,
        page,
        pageSize: PAGE_SIZE,
      });
      if (mine !== generation.current) return;
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      if (mine === generation.current) {
        setLoadError(err instanceof ApiError ? err.message : "The request log could not be loaded.");
      }
    } finally {
      if (mine === generation.current) setLoading(false);
    }
  }, [headers, statusFilter, page]);

  useEffect(() => {
    if (active) void load();
  }, [active, load]);

  async function run(id: string, action: () => Promise<AdminMerchandiseRequest>, done: (r: AdminMerchandiseRequest) => string) {
    setBusyId(id);
    setNotice(null);
    try {
      const r = await action();
      setNotice({ kind: "ok", text: done(r) });
      setResolving(null);
      setNote("");
      setTicketId("");
      await load();
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof ApiError ? err.message : "The action failed." });
    } finally {
      setBusyId(null);
    }
  }

  async function downloadArtwork(r: AdminMerchandiseRequest) {
    if (!r.artwork) return;
    setNotice(null);
    try {
      const blob = await api.downloadMerchandiseArtwork(headers, r.id);
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = r.artwork.original_filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1_000);
    } catch (err) {
      setNotice({ kind: "error", text: err instanceof ApiError ? err.message : "The artwork could not be downloaded." });
    }
  }

  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const border = { borderColor: "var(--dt-border-base)" };

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Merchandise Requests
        </h2>
      </div>

      <div className="flex gap-1 border-b" style={{ borderColor: "var(--dt-border-base)" }}>
        {(["requests", "settings"] as const).map((t) => (
          <button
            key={t}
            type="button"
            onClick={() => setAdminTab(t)}
            className={`px-4 py-2 text-sm font-medium capitalize -mb-px border-b-2 transition-colors ${
              adminTab === t
                ? "border-orange-500 text-orange-700"
                : "border-transparent text-slate-500 hover:text-slate-700"
            }`}
          >
            {t === "requests" ? "Requests" : "Settings"}
          </button>
        ))}
      </div>

      {adminTab === "settings" && (
        <MerchandiseSettingsTab headers={headers} viewAsActive={viewAsActive} />
      )}

      {adminTab === "requests" && (
      <>
      <HubSpotCheckPanel headers={headers} />

      <div>
        <button
          type="button"
          aria-expanded={showPreview}
          onClick={() => setShowPreview((v) => !v)}
          className="rounded-md border px-3 py-1.5 text-sm"
          style={border}
        >
          {showPreview ? "Hide customer form preview" : "Preview customer form"}
        </button>
        {showPreview && (
          <div className="mt-3 rounded-xl border bg-slate-50" style={border}>
            <MerchandiseRequestView preview />
          </div>
        )}
      </div>

      {notice && (
        <p
          role={notice.kind === "error" ? "alert" : "status"}
          className={`rounded-md border px-3 py-2 text-sm ${notice.kind === "error" ? "border-red-200 bg-red-50 text-red-800" : "border-green-200 bg-green-50 text-green-900"}`}
        >
          {notice.text}
        </p>
      )}

      <select
        aria-label="Filter by status"
        value={statusFilter}
        onChange={(e) => {
          setStatusFilter(e.target.value as "" | MerchandiseStatus);
          setPage(1);
        }}
        className="rounded-md border bg-white px-3 py-2 text-sm"
        style={border}
      >
        {STATUSES.map((s) => (
          <option key={s.value} value={s.value}>
            {s.label}
          </option>
        ))}
      </select>

      {loadError ? (
        <ErrorState message={loadError} onRetry={() => void load()} />
      ) : loading && items.length === 0 ? (
        <table className="w-full"><tbody><SkeletonTableRows columns={5} rows={3} /></tbody></table>
      ) : items.length === 0 ? (
        <EmptyState title="No merchandise requests found." />
      ) : (
        <ul className="space-y-2" aria-label="Merchandise requests" aria-busy={loading}>
          {items.map((r) => {
            const busy = busyId === r.id;
            const label = STATUSES.find((s) => s.value === r.status)?.label ?? r.status;
            return (
              <li key={r.id} className="rounded-xl border bg-white p-4" style={border}>
                <div className="flex flex-col gap-2 lg:flex-row lg:items-start lg:justify-between">
                  <div className="min-w-0 text-sm">
                    <p className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                      <span className="font-mono">{r.reference}</span> · {r.item_label}
                      {r.custom_item_name ? `: ${r.custom_item_name}` : ""} · Qty {r.quantity ?? 1} · {r.client_name}
                    </p>
                    <p className="text-slate-600">
                      {r.requester_name} &lt;{r.requester_email}&gt; · {formatDateTime(r.created_at)}
                    </p>
                    {r.product_snapshot && (
                      <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-slate-600" aria-label="Product specification">
                        {(
                          [
                            ["Product", r.product_snapshot.product_name],
                            ["Type", r.product_snapshot.product_type],
                            ["Option", r.product_snapshot.variant_label],
                            ["Size", r.product_snapshot.size],
                            ["Colour", r.product_snapshot.colour],
                            ["SKU", r.product_snapshot.variant_sku || r.product_snapshot.product_sku],
                            ...Object.entries(r.product_snapshot.measurements_cm ?? {}).map(([k, v]) => [k, `${v} cm`]),
                          ] as [string, string | null | undefined][]
                        )
                          .filter(([, v]) => v)
                          .map(([k, v]) => (
                            <div key={k} className="flex gap-1">
                              <dt className="font-medium">{k}:</dt>
                              <dd>{v}</dd>
                            </div>
                          ))}
                      </dl>
                    )}
                    {r.artwork && (
                      <p className="mt-1 flex flex-wrap items-center gap-2 text-slate-600">
                        <span>
                          Artwork: {r.artwork.original_filename} ({formatFileSize(r.artwork.size_bytes)})
                        </span>
                        <button
                          type="button"
                          onClick={() => void downloadArtwork(r)}
                          className="rounded-md border px-2 py-0.5 text-xs font-medium"
                          style={border}
                        >
                          Download artwork
                        </button>
                      </p>
                    )}
                    {r.details && Object.keys(r.details).length > 0 && (
                      <dl className="mt-1 flex flex-wrap gap-x-4 gap-y-0.5 text-slate-600" aria-label="Request details">
                        {Object.entries(r.details).map(([k, v]) => (
                          <div key={k} className="flex gap-1">
                            <dt className="font-medium">{DETAIL_LABELS[k] ?? k}:</dt>
                            <dd>{v}</dd>
                          </div>
                        ))}
                      </dl>
                    )}
                    {r.comment && <p className="mt-1 text-slate-600">&ldquo;{r.comment}&rdquo;</p>}
                    <p className="mt-1 text-xs text-slate-500">
                      {r.hubspot_ticket_id ? `HubSpot ticket ${r.hubspot_ticket_id} · ` : ""}
                      {r.attempt_count} attempt{r.attempt_count === 1 ? "" : "s"}
                      {r.last_error ? ` · ${r.last_error}` : ""}
                      {r.reconciled_at ? ` · last checked ${formatDate(r.reconciled_at)}` : ""}
                    </p>
                  </div>
                  <span className={`shrink-0 self-start rounded-full px-2.5 py-1 text-xs font-medium ${STATUS_STYLE[r.status]}`}>
                    {label}
                  </span>
                </div>

                {r.status === "UNCERTAIN" && (
                  <div className="mt-3 border-t pt-3" style={border}>
                    {resolving?.id === r.id ? (
                      <div className="grid gap-2 sm:max-w-lg">
                        {resolving.mode === "link" && (
                          <>
                            <label htmlFor={`ticket-${r.id}`} className="text-sm font-medium">HubSpot ticket id</label>
                            <input id={`ticket-${r.id}`} inputMode="numeric" value={ticketId} onChange={(e) => setTicketId(e.target.value.replace(/\D/g, ""))} className="rounded-md border px-3 py-1.5 text-sm" style={border} />
                          </>
                        )}
                        <label htmlFor={`note-${r.id}`} className="text-sm font-medium">
                          {resolving.mode === "release" ? "How did you confirm no ticket exists?" : "Note"}
                        </label>
                        <input id={`note-${r.id}`} value={note} maxLength={300} onChange={(e) => setNote(e.target.value)} className="rounded-md border px-3 py-1.5 text-sm" style={border} />
                        <div className="flex gap-2">
                          <button
                            type="button"
                            disabled={busy || note.trim().length < 3 || (resolving.mode === "link" && !ticketId)}
                            onClick={() =>
                              void run(
                                r.id,
                                () =>
                                  resolving.mode === "release"
                                    ? api.releaseMerchandiseRequest(headers, r.id, note.trim())
                                    : api.linkMerchandiseTicket(headers, r.id, ticketId, note.trim()),
                                (x) => (resolving.mode === "release" ? `${x.reference} released - the requester can submit again.` : `${x.reference} linked to ticket ${x.hubspot_ticket_id}.`),
                              )
                            }
                            className="rounded-md px-3 py-1.5 text-sm font-medium text-white disabled:opacity-60"
                            style={{ background: "var(--dt-brand-orange)" }}
                          >
                            Confirm
                          </button>
                          <button type="button" onClick={() => setResolving(null)} className="rounded-md border px-3 py-1.5 text-sm" style={border}>Cancel</button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-wrap gap-2">
                        <button type="button" disabled={viewAsActive || busy} onClick={() => void run(r.id, () => api.reconcileMerchandiseRequest(headers, r.id), (x) => (x.status === "SUBMITTED" ? `${x.reference}: ticket ${x.hubspot_ticket_id} found.` : `${x.reference}: no ticket found yet - HubSpot search can lag; check HubSpot directly before releasing.`))} className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60" style={border}>
                          {busy ? "Checking…" : "Check HubSpot again"}
                        </button>
                        <button type="button" disabled={viewAsActive || busy} onClick={() => setResolving({ id: r.id, mode: "link" })} className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60" style={border}>
                          Link a ticket
                        </button>
                        <button type="button" disabled={viewAsActive || busy} onClick={() => setResolving({ id: r.id, mode: "release" })} className="rounded-md border border-red-200 px-3 py-1.5 text-sm text-red-800 disabled:opacity-60">
                          No ticket exists - allow retry
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {pages > 1 && (
        <nav aria-label="Pagination" className="flex items-center justify-between text-sm">
          <button type="button" disabled={page <= 1} onClick={() => setPage((p) => p - 1)} className="rounded-md border px-3 py-1.5 disabled:opacity-50" style={border}>Previous</button>
          <span>Page {page} of {pages} · {total} requests</span>
          <button type="button" disabled={page >= pages} onClick={() => setPage((p) => p + 1)} className="rounded-md border px-3 py-1.5 disabled:opacity-50" style={border}>Next</button>
        </nav>
      )}
      </>
      )}
    </div>
  );
}

const CHECK_LABELS: Record<string, string> = {
  credential: "Credential",
  portal: "HubSpot account",
  pipeline: "Ticket pipeline",
  stage: "Initial stage",
  owner: "Default owner",
  reference_property: "Reference property",
};

const CHECK_STATUS: Record<HubSpotCheckItem["status"], { text: string; cls: string }> = {
  PASS: { text: "Pass", cls: "bg-green-100 text-green-900" },
  WARN: { text: "Needs attention", cls: "bg-amber-100 text-amber-900" },
  FAIL: { text: "Fail", cls: "bg-red-100 text-red-800" },
  NOT_CONFIGURED: { text: "Not configured", cls: "bg-slate-200 text-slate-700" },
};

/**
 * v2.21.0: read-only check of this environment's HubSpot setup using the
 * API's own credential. Never creates anything in HubSpot - it only reads
 * the account, pipeline, stage, owner and reference property.
 */
function HubSpotCheckPanel({ headers }: { headers: AuthHeaders }) {
  const [result, setResult] = useState<HubSpotCheck | null>(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const border = { borderColor: "var(--dt-border-base)" };

  async function runCheck() {
    setChecking(true);
    setError(null);
    try {
      setResult(await api.checkHubSpotSetup(headers));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The HubSpot check could not be run.");
    } finally {
      setChecking(false);
    }
  }

  return (
    <section aria-labelledby="hubspot-check-title" className="rounded-xl border p-4" style={border}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="hubspot-check-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            HubSpot setup
          </h3>
          <p className="mt-0.5 text-sm text-slate-500">
            Read-only check of the HubSpot account, ticket pipeline, stage and reference property. Nothing is created.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void runCheck()}
          disabled={checking}
          className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60"
          style={border}
        >
          {checking ? "Checking…" : "Check HubSpot setup"}
        </button>
      </div>
      {error && (
        <p role="alert" className="mt-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
          {error}
        </p>
      )}
      {result && (
        <div className="mt-3" role="status">
          <p className="text-sm text-slate-600">
            Ticket creation:{" "}
            <span className="font-medium">
              {result.transport === "hubspot" ? "on" : "off (requests are recorded only)"}
            </span>
            {result.test_tickets ? " · tickets marked as tests" : ""}
            {" · "}Contact/Company linking: {result.link_records ? "on" : "off"}
            {result.live_requesters > 0
              ? ` · live tickets limited to ${result.live_requesters} named requester${result.live_requesters === 1 ? "" : "s"}`
              : ""}
          </p>
          <p className={`mt-1 text-sm font-medium ${result.ready ? "text-green-800" : "text-amber-900"}`}>
            {result.ready
              ? "Ready: every required check passed."
              : "Not ready for live tickets: resolve the items below that are not marked Pass."}
          </p>
          <ul className="mt-2 divide-y divide-gray-200 rounded-lg border" style={border}>
            {result.checks.map((c) => (
              <li key={c.check} className="flex flex-wrap items-start gap-3 px-3 py-2 text-sm">
                <span className={`inline-flex min-w-[7rem] justify-center rounded-full px-2 py-0.5 text-xs font-semibold ${CHECK_STATUS[c.status].cls}`}>
                  {CHECK_STATUS[c.status].text}
                </span>
                <span className="font-medium">{CHECK_LABELS[c.check] ?? c.check}</span>
                <span className="text-slate-600">{c.detail}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

// --------------------------------------------------------------------------
// v2.25.1: Settings tab — HubSpot owner + notification recipients
// --------------------------------------------------------------------------

function MerchandiseSettingsTab({
  headers,
  viewAsActive,
}: {
  headers: AuthHeaders;
  viewAsActive: boolean;
}) {
  return (
    <div className="space-y-6">
      <HubSpotOwnerPanel headers={headers} viewAsActive={viewAsActive} />
      <NotificationRecipientsPanel headers={headers} viewAsActive={viewAsActive} />
    </div>
  );
}

function HubSpotOwnerPanel({
  headers,
  viewAsActive,
}: {
  headers: AuthHeaders;
  viewAsActive: boolean;
}) {
  const border = { borderColor: "var(--dt-border-base)" };
  const [currentOwnerId, setCurrentOwnerId] = useState<string | null>(null);
  const [currentOwnerName, setCurrentOwnerName] = useState<string | null>(null);
  const [source, setSource] = useState<string>("none");
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [selectedMatch, setSelectedMatch] = useState<DirectoryOwnerMatch | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    setLoading(true);
    api.getHubSpotOwners(headers)
      .then((res) => {
        setCurrentOwnerId(res.current_owner_id ?? null);
        setCurrentOwnerName(res.current_owner_name ?? null);
        setSource(res.source ?? "none");
      })
      .catch(() => setNotice({ kind: "error", text: "Could not load current owner." }))
      .finally(() => setLoading(false));
  }, [headers]);

  function handleOwnerSelect(person: DirectoryPerson) {
    const match = person as DirectoryOwnerMatch;
    if (match.hubspot_match_status === "no_match") {
      setNotice({ kind: "error", text: `${match.display_name} does not have a matching active HubSpot owner account.` });
      setSelectedMatch(null);
      return;
    }
    if (match.hubspot_match_status === "inactive") {
      setNotice({ kind: "error", text: `${match.display_name} has a HubSpot account but it is inactive.` });
      setSelectedMatch(null);
      return;
    }
    setSelectedMatch(match);
    setNotice(null);
  }

  async function save() {
    const ownerId = selectedMatch?.hubspot_owner_id ?? null;
    setSaving(true);
    setNotice(null);
    try {
      const res = await api.setHubSpotOwner(headers, ownerId);
      setCurrentOwnerId(res.owner_id ?? null);
      setCurrentOwnerName(res.owner_name ?? null);
      setSource(res.source ?? "db");
      setSelectedMatch(null);
      setNotice({ kind: "ok", text: res.owner_id ? `Owner set to ${res.owner_name ?? res.owner_id}.` : "Owner cleared." });
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof ApiError ? e.message : "Could not save." });
    } finally {
      setSaving(false);
    }
  }

  async function clear() {
    setSaving(true);
    setNotice(null);
    try {
      const res = await api.setHubSpotOwner(headers, null);
      setCurrentOwnerId(null);
      setCurrentOwnerName(null);
      setSource(res.source ?? "db");
      setSelectedMatch(null);
      setNotice({ kind: "ok", text: "Owner cleared — tickets will have no assigned owner." });
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof ApiError ? e.message : "Could not clear." });
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="hubspot-owner-title" className="rounded-xl border p-4" style={border}>
      <h3 id="hubspot-owner-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Default HubSpot ticket owner
      </h3>
      <p className="mt-0.5 text-sm text-slate-500">
        Search the organisation directory to find the person who should own new HubSpot tickets.
        The selected person must have an active HubSpot account.
      </p>
      {notice && (
        <p role={notice.kind === "error" ? "alert" : "status"} className={`mt-2 rounded-md border px-3 py-2 text-sm ${notice.kind === "error" ? "border-red-200 bg-red-50 text-red-800" : "border-green-200 bg-green-50 text-green-900"}`}>
          {notice.text}
        </p>
      )}
      {loading ? (
        <span className="mt-3 block text-sm text-slate-500">Loading…</span>
      ) : (
        <div className="mt-3 space-y-3">
          {currentOwnerId && (
            <div className="flex items-center gap-2 rounded-md border border-green-200 bg-green-50 px-3 py-2 text-sm text-green-900">
              <span className="font-medium">Current owner:</span>
              <span>{currentOwnerName ?? currentOwnerId}</span>
              <span className="text-xs text-green-700">({source === "env" ? "environment variable" : "configured"})</span>
            </div>
          )}
          {!currentOwnerId && (
            <div className="rounded-md border border-slate-200 bg-slate-50 px-3 py-2 text-sm text-slate-600">
              No owner configured — tickets will have no assigned owner.
            </div>
          )}
          {selectedMatch && (
            <div className="flex items-center gap-2 rounded-md border border-blue-200 bg-blue-50 px-3 py-2 text-sm text-blue-900">
              <span className="font-medium">Selected:</span>
              <span>{selectedMatch.display_name} ({selectedMatch.email})</span>
              <span className="inline-flex items-center rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-800">HubSpot ✓</span>
              <button type="button" onClick={() => setSelectedMatch(null)} className="text-xs text-blue-700 underline">Cancel</button>
            </div>
          )}
          <DirectorySearchInput
            headers={headers}
            mode="owner"
            placeholder="Search directory for ticket owner…"
            disabled={viewAsActive || saving}
            onSelect={handleOwnerSelect}
          />
          <div className="flex gap-2">
            <button
              type="button"
              disabled={viewAsActive || saving || !selectedMatch}
              onClick={() => void save()}
              className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
              style={{ background: "var(--dt-brand-orange)" }}
            >
              {saving ? "Saving…" : "Save owner"}
            </button>
            {currentOwnerId && (
              <button
                type="button"
                disabled={viewAsActive || saving}
                onClick={() => void clear()}
                className="rounded-md border px-4 py-2 text-sm font-medium disabled:opacity-60"
                style={border}
              >
                Clear owner
              </button>
            )}
          </div>
        </div>
      )}
    </section>
  );
}

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function NotificationRecipientsPanel({
  headers,
  viewAsActive,
}: {
  headers: AuthHeaders;
  viewAsActive: boolean;
}) {
  const border = { borderColor: "var(--dt-border-base)" };
  const [emails, setEmails] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [manualInput, setManualInput] = useState("");
  const [inputErr, setInputErr] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    setLoading(true);
    api.getNotificationConfig(headers)
      .then((res) => {
        setEmails(res.recipients);
      })
      .catch(() => setNotice({ kind: "error", text: "Could not load notification config." }))
      .finally(() => setLoading(false));
  }, [headers]);

  function addEmail(email: string) {
    const v = email.trim().toLowerCase();
    if (!v) return;
    if (!EMAIL_RE.test(v)) { setInputErr("Invalid email address."); return; }
    if (emails.includes(v)) { setInputErr("Already in the list."); return; }
    if (emails.length >= 10) { setInputErr("Maximum 10 recipients."); return; }
    setEmails((prev) => [...prev, v]);
    setManualInput("");
    setInputErr(null);
  }

  function handleDirectorySelect(person: DirectoryPerson) {
    const email = person.email || person.upn;
    if (!email) {
      setInputErr("Selected person has no email address.");
      return;
    }
    addEmail(email);
  }

  async function save() {
    setSaving(true);
    setNotice(null);
    try {
      const res = await api.setNotificationConfig(headers, emails);
      setEmails(res.recipients);
      setNotice({ kind: "ok", text: "Notification recipients saved." });
    } catch (e) {
      setNotice({ kind: "error", text: e instanceof ApiError ? e.message : "Could not save." });
    } finally {
      setSaving(false);
    }
  }

  return (
    <section aria-labelledby="notif-recipients-title" className="rounded-xl border p-4" style={border}>
      <h3 id="notif-recipients-title" className="text-base font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Notification recipients
      </h3>
      <p className="mt-0.5 text-sm text-slate-500">
        These addresses receive an internal email for every new merchandise request.
        Search the organisation directory or enter an email address manually.
      </p>
      {notice && (
        <p role={notice.kind === "error" ? "alert" : "status"} className={`mt-2 rounded-md border px-3 py-2 text-sm ${notice.kind === "error" ? "border-red-200 bg-red-50 text-red-800" : "border-green-200 bg-green-50 text-green-900"}`}>
          {notice.text}
        </p>
      )}
      {loading ? (
        <p className="mt-3 text-sm text-slate-500">Loading…</p>
      ) : (
        <div className="mt-3 space-y-3">
          {emails.length === 0 && (
            <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              ⚠ No recipients configured — notifications will not be sent.
            </p>
          )}
          {emails.length > 0 && (
            <ul className="space-y-1">
              {emails.map((e) => (
                <li key={e} className="flex items-center gap-2 text-sm">
                  <span className="rounded bg-slate-100 px-2 py-0.5 font-mono text-xs">{e}</span>
                  <button
                    type="button"
                    disabled={viewAsActive || saving}
                    onClick={() => setEmails((prev) => prev.filter((x) => x !== e))}
                    className="text-red-600 hover:text-red-800 disabled:opacity-50 text-xs"
                    aria-label={`Remove ${e}`}
                  >
                    Remove
                  </button>
                </li>
              ))}
            </ul>
          )}
          <div className="space-y-2">
            <label className="block text-sm font-medium">Search directory</label>
            <DirectorySearchInput
              headers={headers}
              mode="person"
              placeholder="Search by name or email…"
              disabled={viewAsActive || saving || emails.length >= 10}
              onSelect={handleDirectorySelect}
            />
          </div>
          <div className="flex flex-wrap items-start gap-2">
            <div className="flex flex-col gap-1">
              <label className="text-xs text-slate-500">Or enter manually</label>
              <input
                type="email"
                value={manualInput}
                onChange={(e) => { setManualInput(e.target.value); setInputErr(null); }}
                onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); addEmail(manualInput); } }}
                placeholder="e.g. cs@dijitalteam.com"
                disabled={viewAsActive || saving || emails.length >= 10}
                className="rounded-md border px-3 py-1.5 text-sm disabled:opacity-60"
                style={border}
              />
              {inputErr && <p className="text-xs text-red-600">{inputErr}</p>}
            </div>
            <button
              type="button"
              onClick={() => addEmail(manualInput)}
              disabled={viewAsActive || saving || !manualInput.trim() || emails.length >= 10}
              className="mt-5 rounded-md border px-3 py-1.5 text-sm disabled:opacity-50"
              style={border}
            >
              Add
            </button>
          </div>
          <button
            type="button"
            disabled={viewAsActive || saving}
            onClick={() => void save()}
            className="rounded-md px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
            style={{ background: "var(--dt-brand-orange)" }}
          >
            {saving ? "Saving…" : "Save recipients"}
          </button>
        </div>
      )}
    </section>
  );
}
