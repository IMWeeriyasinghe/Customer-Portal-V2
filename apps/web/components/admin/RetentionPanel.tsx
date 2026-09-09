"use client";

import { useCallback, useEffect, useState } from "react";

import {
  api,
  ApiError,
  type AuditHold,
  type AuditRetentionConfig,
  type AuditRetentionProjection,
  type AuthHeaders,
} from "@/lib/api";
import { formatTimestamp } from "@/lib/datetime";

import { ErrorState } from "../ui/EmptyState";
import { SkeletonBlock } from "../ui/Skeleton";

const CLASS_LABELS: Record<string, string> = {
  auth: "Authentication & session",
  admin: "Administrative & access changes",
  operational: "Operational",
};

/**
 * Audit retention - policy visibility + legal holds + a read-only dry-run
 * projection. Deliberately exposes NO purge control: the archive->verify->purge
 * job stays disabled in this release. Viewable with security_audit.view;
 * hot-day edits require a Portal Administrator (the API enforces both).
 */
export function RetentionPanel({
  headers,
  canEdit,
}: {
  headers: AuthHeaders;
  canEdit: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [config, setConfig] = useState<AuditRetentionConfig | null>(null);
  const [projection, setProjection] = useState<AuditRetentionProjection | null>(null);
  const [holds, setHolds] = useState<AuditHold[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState<{ auth: string; admin: string; operational: string } | null>(null);
  const [holdForm, setHoldForm] = useState<{ scope_kind: AuditHold["scope_kind"]; scope_value: string; reason: string }>(
    { scope_kind: "action", scope_value: "", reason: "" },
  );
  const [holdBusy, setHoldBusy] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!headers) return;
    setLoading(true);
    setError(null);
    try {
      const [c, p, h] = await Promise.all([
        api.getAuditRetentionConfig(headers),
        api.getAuditRetentionProjection(headers),
        api.listAuditHolds(headers),
      ]);
      setConfig(c);
      setProjection(p);
      setHolds(h);
      setDraft({
        auth: String(c.auth_hot_days),
        admin: String(c.admin_hot_days),
        operational: String(c.operational_hot_days),
      });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not load retention settings");
    } finally {
      setLoading(false);
    }
  }, [headers]);

  useEffect(() => {
    if (open && config === null && !loading) void load();
  }, [open, config, loading, load]);

  async function saveHotDays() {
    if (!headers || !draft) return;
    setSaving(true);
    setError(null);
    try {
      const updated = await api.updateAuditRetentionConfig(headers, {
        auth_hot_days: Number(draft.auth),
        admin_hot_days: Number(draft.admin),
        operational_hot_days: Number(draft.operational),
      });
      setConfig(updated);
      setProjection(await api.getAuditRetentionProjection(headers));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not save");
    } finally {
      setSaving(false);
    }
  }

  async function placeHold() {
    if (!headers || !holdForm.reason.trim()) return;
    setHoldBusy("new");
    setError(null);
    try {
      const created = await api.createAuditHold(headers, holdForm);
      setHolds((prev) => [created, ...(prev ?? [])]);
      setHoldForm({ scope_kind: "action", scope_value: "", reason: "" });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not place the hold");
    } finally {
      setHoldBusy(null);
    }
  }

  async function releaseHold(id: string) {
    if (!headers) return;
    setHoldBusy(id);
    try {
      const released = await api.releaseAuditHold(headers, id);
      setHolds((prev) => (prev ?? []).map((h) => (h.id === id ? released : h)));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not release the hold");
    } finally {
      setHoldBusy(null);
    }
  }

  const input =
    "dt-control-h rounded border px-2 text-sm w-28";
  const btn =
    "dt-btn rounded border px-3 text-sm";

  return (
    <div className="dt-card mt-6 p-4">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className="flex w-full items-center justify-between text-left"
      >
        <span className="text-sm font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Audit retention &amp; legal holds
        </span>
        <span className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {open ? "Hide" : "Show"}
        </span>
      </button>

      {open && (
        <div className="mt-3 space-y-4 text-sm">
          {loading && !config && <SkeletonBlock className="h-40" />}
          {error && <ErrorState message={error} onRetry={load} />}

          {config && draft && (
            <>
              <div>
                <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                  Searchable (hot) window per class - days
                </p>
                <p className="mt-1 text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                  Older records are retained per policy and remain accessible to an authorised administrator.
                  No records are ever deleted in this release.
                </p>
                <div className="mt-2 flex flex-wrap items-end gap-4">
                  {(["auth", "admin", "operational"] as const).map((k) => (
                    <label key={k} className="flex flex-col gap-1">
                      <span className="text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                        {CLASS_LABELS[k]}
                      </span>
                      <input
                        type="number"
                        min={30}
                        max={3650}
                        value={draft[k]}
                        disabled={!canEdit || saving}
                        onChange={(e) => setDraft({ ...draft, [k]: e.target.value })}
                        className={input}
                      />
                    </label>
                  ))}
                  {canEdit && (
                    <button type="button" onClick={saveHotDays} disabled={saving} className={`${btn} admin-primary-btn`}>
                      {saving ? "Saving…" : "Save"}
                    </button>
                  )}
                </div>
                <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                  Cold archive / verified purge: <strong>available but inactive</strong> (blocked pending approval of a
                  WORM cold store). Last reviewed{" "}
                  {config.last_reviewed_at ? formatTimestamp(config.last_reviewed_at) : "never"}.
                </p>
              </div>

              {projection && (
                <div className="rounded border p-3" style={{ borderColor: "var(--dt-border-base)" }}>
                  <div className="flex items-center justify-between">
                    <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                      Archive-eligibility projection (read-only)
                    </p>
                    <button
                      type="button"
                      onClick={async () => {
                        if (!headers) return;
                        setProjection(await api.getAuditRetentionProjection(headers));
                      }}
                      className="text-xs underline"
                      style={{ color: "var(--dt-text-muted)" }}
                    >
                      Refresh
                    </button>
                  </div>
                  <ul className="mt-2 space-y-1">
                    {Object.entries(projection.by_class).map(([cls, v]) => (
                      <li key={cls} className="flex items-center justify-between">
                        <span style={{ color: "var(--dt-text-secondary)" }}>
                          {CLASS_LABELS[cls] ?? cls} ({v.hot_days} d)
                        </span>
                        <span className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                          {v.rows_past_hot_window} past window
                        </span>
                      </li>
                    ))}
                  </ul>
                  <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                    {projection.note}
                  </p>
                </div>
              )}

              <div>
                <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                  Legal holds
                </p>
                <p className="mt-1 text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                  While a hold matches an audit record it is exempt from any future purge.
                </p>
                {canEdit && (
                  <div className="mt-2 flex flex-wrap items-end gap-2">
                    <select
                      value={holdForm.scope_kind}
                      onChange={(e) =>
                        setHoldForm({ ...holdForm, scope_kind: e.target.value as AuditHold["scope_kind"] })
                      }
                      className="dt-control-h rounded border px-2 text-sm"
                    >
                      <option value="all">All</option>
                      <option value="action">Action</option>
                      <option value="actor">Actor id</option>
                      <option value="target">Target id</option>
                    </select>
                    {holdForm.scope_kind !== "all" && (
                      <input
                        placeholder="scope value"
                        value={holdForm.scope_value}
                        onChange={(e) => setHoldForm({ ...holdForm, scope_value: e.target.value })}
                        className="dt-control-h rounded border px-2 text-sm"
                      />
                    )}
                    <input
                      placeholder="reason (required)"
                      value={holdForm.reason}
                      onChange={(e) => setHoldForm({ ...holdForm, reason: e.target.value })}
                      className="dt-control-h rounded border px-2 text-sm"
                    />
                    <button
                      type="button"
                      onClick={placeHold}
                      disabled={holdBusy === "new" || !holdForm.reason.trim()}
                      className={btn}
                    >
                      {holdBusy === "new" ? "Placing…" : "Place hold"}
                    </button>
                  </div>
                )}
                <ul className="mt-2 divide-y" style={{ borderColor: "var(--dt-border-base)" }}>
                  {(holds ?? []).length === 0 && (
                    <li className="py-1.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                      No holds.
                    </li>
                  )}
                  {(holds ?? []).map((h) => (
                    <li key={h.id} className="flex items-center justify-between gap-3 py-1.5">
                      <span style={{ color: "var(--dt-text-secondary)" }}>
                        <strong>{h.scope_kind}</strong>
                        {h.scope_value ? ` = ${h.scope_value}` : ""} — {h.reason || "no reason"}{" "}
                        <span className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                          (by {h.placed_by_label ?? "?"}, {formatTimestamp(h.placed_at)})
                          {h.active ? "" : ` · released ${formatTimestamp(h.released_at)}`}
                        </span>
                      </span>
                      {h.active && canEdit && (
                        <button
                          type="button"
                          onClick={() => releaseHold(h.id)}
                          disabled={holdBusy === h.id}
                          className="shrink-0 text-xs underline"
                          style={{ color: "var(--dt-text-muted)" }}
                        >
                          {holdBusy === h.id ? "…" : "Release"}
                        </button>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
