"use client";

/**
 * Team Member Leave Approval provenance (v2.29.0, redesigned v2.30.0):
 * approval source, approver and the activity timeline. Everything shown
 * comes from the API, already filtered for the viewer; nothing is inferred
 * here. Missing information is labelled as unavailable rather than guessed.
 *
 * v2.30.0 attribution rules surfaced here:
 * - a status only OBSERVED via the BambooHR sync is "Observed via BambooHR
 *   sync — approval source unverified", never "Decided in BambooHR";
 * - BambooHR's last status modifier is shown separately as "Last status
 *   change in BambooHR by" (internal viewers only) - never as "Approved by";
 * - an approver name that is not a verified decision-time snapshot
 *   (backfilled) is flagged as such.
 */
import type { ApprovalHistoryEvent, ApprovalOrigin, ApprovalProvenance } from "@/lib/api";

export const ORIGIN_LABEL: Record<ApprovalOrigin, string> = {
  customer_portal: "Customer Portal",
  bamboohr: "BambooHR",
  unverified: "Approval source unverified",
};

export const UNVERIFIED_SYNC_LABEL = "Observed via BambooHR sync — approval source unverified";
export const APPROVER_UNAVAILABLE = "Approver information unavailable";
export const SYNTHETIC_LABEL = "Synthetic test - BambooHR not changed";
export const BACKFILLED_NOTE = "Not a verified snapshot - name taken from the current user record";

const ROLE_LABEL: Record<string, string> = {
  client_user: "Client User",
  client_manager: "Client Manager",
  derived_client_manager: "Client Manager (from BambooHR)",
  super_administrator: "Super Administrator",
  bamboohr_user: "BambooHR user (last status change)",
};

const SOURCE_LABEL: Record<string, string> = {
  customer_portal: "Customer Portal",
  bamboohr_sync: "BambooHR sync",
  bamboohr: "BambooHR",
  synthetic: "Synthetic test data",
};

export function roleLabel(role: string | null | undefined): string {
  if (!role) return "";
  return ROLE_LABEL[role] ?? role;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** Portal (solid, green, check), BambooHR (solid, blue) and unverified (dashed, grey, "?") look different. */
// Icons are CSS-generated (not text) so the badge's accessible text stays the label.
const ORIGIN_STYLE: Record<ApprovalOrigin, { border: string; bg: string; color: string; dashed?: boolean; icon: string }> = {
  customer_portal: {
    border: "var(--dt-status-success-border)",
    bg: "var(--dt-status-success-bg)",
    color: "var(--dt-status-success-text)",
    icon: "before:content-['✓']",
  },
  bamboohr: {
    border: "var(--dt-status-info-border, var(--dt-border-medium))",
    bg: "var(--dt-status-info-bg, var(--dt-status-neutral-bg))",
    color: "var(--dt-status-info-text, var(--dt-text-primary))",
    icon: "before:content-['↗']",
  },
  unverified: {
    border: "var(--dt-border-medium)",
    bg: "var(--dt-surface-white)",
    color: "var(--dt-text-secondary)",
    dashed: true,
    icon: "before:content-['?']",
  },
};

export function OriginBadge({ origin, label }: { origin: ApprovalOrigin; label?: string }) {
  const s = ORIGIN_STYLE[origin];
  return (
    <span
      data-testid="approval-origin"
      data-origin={origin}
      className={`inline-flex max-w-full items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-semibold before:font-bold ${s.icon} ${s.dashed ? "border-dashed" : ""}`}
      style={{ borderColor: s.border, background: s.bg, color: s.color }}
    >
      {label || ORIGIN_LABEL[origin]}
    </span>
  );
}

export function SyntheticBadge({ short = false }: { short?: boolean }) {
  return (
    <span
      data-testid="synthetic-label"
      className="inline-flex whitespace-nowrap rounded-full border border-dashed px-2 py-0.5 text-[11px] font-semibold"
      style={{ borderColor: "var(--dt-brand-orange)", background: "var(--dt-status-neutral-bg)", color: "var(--dt-text-primary)" }}
    >
      {short ? "Synthetic test" : SYNTHETIC_LABEL}
    </span>
  );
}

/** Who decided, as one short line: never a guess, never BambooHR's last modifier. */
export function approverText(p: ApprovalProvenance): string {
  if (p.origin === "customer_portal") return p.approver_name || "Customer Portal user";
  return p.approver_name || APPROVER_UNAVAILABLE;
}

/** Compact "Approval Source / Approved or Rejected By" cell for tables. */
export function ApprovalSourceCell({ approval }: { approval: ApprovalProvenance | null | undefined }) {
  if (!approval) return <span style={{ color: "var(--dt-text-muted)" }}>—</span>;
  return (
    <div className="min-w-[9rem] space-y-0.5">
      <OriginBadge origin={approval.origin} />
      <div className="text-xs" style={{ color: approval.approver_name ? "var(--dt-text-secondary)" : "var(--dt-text-muted)" }}>
        {approverText(approval)}
        {approval.approver_name && approval.approver_verified === false ? " (unverified)" : ""}
      </div>
      {approval.synthetic && <SyntheticBadge />}
    </div>
  );
}

function confirmationText(a: ApprovalProvenance): string {
  if (a.synthetic) return SYNTHETIC_LABEL;
  if (a.confirmation === "confirmed") return "Confirmed by BambooHR";
  if (a.confirmation === "pending") return "Waiting for BambooHR confirmation";
  return "Not available";
}

function Row({ label, children, testId }: { label: string; children: React.ReactNode; testId?: string }) {
  return (
    <div
      className="grid grid-cols-[8.5rem_1fr] gap-x-3 border-t py-1.5 first:border-t-0"
      style={{ borderColor: "var(--dt-border-base)" }}
      data-testid={testId}
    >
      <dt className="text-xs font-medium" style={{ color: "var(--dt-text-muted)" }}>{label}</dt>
      <dd className="min-w-0 break-words text-sm">{children}</dd>
    </div>
  );
}

/**
 * Decision section (approved / rejected): status, approval source, human
 * approver (only when recorded AND visible to this viewer), decision time,
 * comment and BambooHR confirmation. BambooHR's last modifier is kept apart.
 */
export function ProvenanceDetails({ approval, statusLabel }: { approval: ApprovalProvenance; statusLabel?: string }) {
  const verb = approval.decision === "reject" ? "Rejected by" : "Approved by";
  const portal = approval.origin === "customer_portal";
  const label = approval.origin === "unverified" ? approval.origin_label || UNVERIFIED_SYNC_LABEL : approval.origin_label;
  return (
    <dl className="text-sm" data-testid="provenance-details">
      {statusLabel && <Row label="Decision">{statusLabel}</Row>}
      <Row label="Approval source">
        <OriginBadge origin={approval.origin} label={label} />
        {approval.origin === "unverified" && (
          <span className="mt-1 block text-xs" style={{ color: "var(--dt-text-muted)" }}>
            The Customer Portal learnt this decision from the BambooHR sync. Where it was made cannot be confirmed.
          </span>
        )}
      </Row>
      <Row label={verb} testId="approver-row">
        {portal && approval.approver_name ? (
          <>
            <span className="font-medium">{approval.approver_name}</span>
            {approval.approver_role && (
              <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>{roleLabel(approval.approver_role)}</span>
            )}
            {approval.approver_email && (
              <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>{approval.approver_email}</span>
            )}
            {approval.approver_verified === false && (
              <span data-testid="approver-unverified" className="mt-1 block text-xs font-medium" style={{ color: "var(--dt-status-warning-text, var(--dt-text-secondary))" }}>
                {approval.approver_snapshot_note || BACKFILLED_NOTE}
              </span>
            )}
          </>
        ) : (
          <span style={{ color: "var(--dt-text-muted)" }}>{portal ? "Customer Portal user" : APPROVER_UNAVAILABLE}</span>
        )}
      </Row>
      {approval.last_modified_by_name && (
        <Row label="Last status change in BambooHR by" testId="last-modified-row">
          {approval.last_modified_by_name}
          {approval.last_modified_by_email && (
            <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>{approval.last_modified_by_email}</span>
          )}
          <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Not necessarily the approver.
          </span>
        </Row>
      )}
      <Row label="Decision time">{formatDateTime(approval.decided_at) || <span style={{ color: "var(--dt-text-muted)" }}>Not recorded</span>}</Row>
      {approval.approver_note && (
        <Row label="Comment">
          <span className="whitespace-pre-wrap">{approval.approver_note}</span>
        </Row>
      )}
      <Row label="BambooHR confirmation">{confirmationText(approval)}</Row>
    </dl>
  );
}

function SourceChip({ source, system }: { source?: string | null; system: boolean }) {
  if (!source) return null;
  return (
    <span
      className={`inline-flex rounded border px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide ${system ? "border-dashed" : ""}`}
      style={{ borderColor: "var(--dt-border-medium)", color: "var(--dt-text-secondary)" }}
    >
      {SOURCE_LABEL[source] ?? source}
      {system ? " · system" : ""}
    </span>
  );
}

/** Activity timeline: evidence-backed events only, each with time, actor and source. */
export function ApprovalHistoryList({ events }: { events: ApprovalHistoryEvent[] }) {
  if (events.length === 0) {
    return <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>No activity recorded.</p>;
  }
  return (
    <ol className="relative space-y-3 text-sm" aria-label="Activity timeline" data-testid="approval-history">
      {events.map((e, i) => {
        const system = e.actor_type === "system";
        const portal = e.source === "customer_portal";
        return (
          <li key={`${e.kind}-${i}`} className="relative pl-5">
            <span
              aria-hidden="true"
              className="absolute left-0 top-1.5 h-2.5 w-2.5 rounded-full border-2"
              style={{
                borderColor: e.available ? (portal ? "var(--dt-brand-green)" : "var(--dt-border-strong, var(--dt-text-muted))") : "var(--dt-border-base)",
                background: e.available && !system ? (portal ? "var(--dt-brand-green)" : "var(--dt-text-muted)") : "var(--dt-surface-white)",
              }}
            />
            {i < events.length - 1 && (
              <span aria-hidden="true" className="absolute bottom-[-0.75rem] left-[4px] top-4 w-px" style={{ background: "var(--dt-border-base)" }} />
            )}
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-medium" style={{ color: e.available ? "var(--dt-text-primary)" : "var(--dt-text-muted)" }}>
                {e.label}
              </span>
              {!e.available && <span className="text-xs" style={{ color: "var(--dt-text-muted)" }}>(information unavailable)</span>}
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
              <span>{formatDateTime(e.at) || "Time not recorded"}</span>
              <SourceChip source={e.source} system={system} />
            </div>
            {(e.actor_name || e.actor_unavailable_reason) && (
              <div className="mt-0.5 text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                {e.actor_name ? (
                  <>
                    By {e.actor_name}
                    {e.actor_role ? ` (${roleLabel(e.actor_role)})` : ""}
                    {e.actor_email ? ` · ${e.actor_email}` : ""}
                  </>
                ) : (
                  e.actor_unavailable_reason
                )}
                {e.actor_name && e.actor_verified === false && (
                  <span className="block font-medium">{e.actor_snapshot_note || BACKFILLED_NOTE}</span>
                )}
              </div>
            )}
            {e.last_modified_by_name && (
              <div className="mt-0.5 text-xs" style={{ color: "var(--dt-text-muted)" }}>
                Last status change in BambooHR by {e.last_modified_by_name} (not necessarily the approver)
              </div>
            )}
            {e.note && <div className="mt-0.5 whitespace-pre-wrap text-xs">“{e.note}”</div>}
            {e.synthetic && (
              <div className="mt-1">
                <SyntheticBadge />
              </div>
            )}
          </li>
        );
      })}
    </ol>
  );
}
