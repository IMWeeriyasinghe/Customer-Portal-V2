"use client";

/**
 * Team Member Leave Approval provenance (v2.29.0): approval source, approver
 * and chronological history. Everything shown comes from the API, already
 * filtered for the viewer; nothing is inferred here. Missing information is
 * labelled as unavailable rather than guessed.
 */
import type { ApprovalHistoryEvent, ApprovalOrigin, ApprovalProvenance } from "@/lib/api";

export const ORIGIN_LABEL: Record<ApprovalOrigin, string> = {
  customer_portal: "Customer Portal",
  bamboohr: "BambooHR",
  unverified: "Approval source unverified",
};

export const APPROVER_UNAVAILABLE = "Approver information unavailable";
export const SYNTHETIC_LABEL = "Synthetic test - BambooHR not changed";

const ROLE_LABEL: Record<string, string> = {
  client_user: "Client User",
  client_manager: "Client Manager",
  derived_client_manager: "Client Manager (from BambooHR)",
  super_administrator: "Super Administrator",
  bamboohr_user: "BambooHR user (last status change)",
};

const ORIGIN_TONE: Record<ApprovalOrigin, string> = {
  customer_portal: "success",
  bamboohr: "neutral",
  unverified: "neutral",
};

export function roleLabel(role: string | null | undefined): string {
  if (!role) return "";
  return ROLE_LABEL[role] ?? role;
}

function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function OriginBadge({ origin }: { origin: ApprovalOrigin }) {
  const tone = ORIGIN_TONE[origin];
  return (
    <span
      data-testid="approval-origin"
      className="inline-flex whitespace-nowrap rounded-full border px-2 py-0.5 text-[11px] font-semibold"
      style={{
        borderColor: `var(--dt-status-${tone}-border)`,
        background: `var(--dt-status-${tone}-bg)`,
        color: `var(--dt-status-${tone}-text)`,
      }}
    >
      {origin === "unverified" ? <span aria-hidden="true">?&nbsp;</span> : null}
      {ORIGIN_LABEL[origin]}
    </span>
  );
}

export function SyntheticBadge() {
  return (
    <span
      data-testid="synthetic-label"
      className="inline-flex whitespace-nowrap rounded-full border border-dashed px-2 py-0.5 text-[11px] font-semibold"
      style={{ borderColor: "var(--dt-brand-orange)", background: "var(--dt-status-neutral-bg)", color: "var(--dt-text-primary)" }}
    >
      {SYNTHETIC_LABEL}
    </span>
  );
}

/** Who decided, as one short line: never a guess. */
export function approverText(p: ApprovalProvenance): string {
  if (p.approver_name) return p.approver_name;
  if (p.origin === "customer_portal") return "Customer Portal user";
  return APPROVER_UNAVAILABLE;
}

/** Compact "Approval Source / Approved or Rejected By" cell for tables. */
export function ApprovalSourceCell({ approval }: { approval: ApprovalProvenance | null | undefined }) {
  if (!approval) return <span style={{ color: "var(--dt-text-muted)" }}>—</span>;
  return (
    <div className="min-w-[9rem] space-y-0.5">
      <OriginBadge origin={approval.origin} />
      <div className="text-xs" style={{ color: approval.approver_name ? "var(--dt-text-secondary)" : "var(--dt-text-muted)" }}>
        {approverText(approval)}
      </div>
      {approval.synthetic && <SyntheticBadge />}
    </div>
  );
}

/** Origin, approver, role, email (only when the API provides it), time, confirmation and comment. */
export function ProvenanceDetails({ approval }: { approval: ApprovalProvenance }) {
  const verb = approval.decision === "reject" ? "Rejected by" : "Approved by";
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-sm" data-testid="provenance-details">
      <dt style={{ color: "var(--dt-text-muted)" }}>Approval source</dt>
      <dd><OriginBadge origin={approval.origin} /></dd>
      <dt style={{ color: "var(--dt-text-muted)" }}>{verb}</dt>
      <dd>
        {approverText(approval)}
        {approval.approver_role && (
          <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>{roleLabel(approval.approver_role)}</span>
        )}
        {approval.approver_email && (
          <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>{approval.approver_email}</span>
        )}
      </dd>
      {approval.decided_at && (
        <>
          <dt style={{ color: "var(--dt-text-muted)" }}>Decision time</dt>
          <dd>{formatDateTime(approval.decided_at)}</dd>
        </>
      )}
      <dt style={{ color: "var(--dt-text-muted)" }}>BambooHR confirmation</dt>
      <dd>
        {approval.synthetic
          ? SYNTHETIC_LABEL
          : approval.confirmation === "confirmed"
            ? "Confirmed"
            : approval.confirmation === "pending"
              ? "Waiting for confirmation"
              : "Not available"}
      </dd>
      {approval.approver_note && (
        <>
          <dt style={{ color: "var(--dt-text-muted)" }}>Comment</dt>
          <dd className="whitespace-pre-wrap">{approval.approver_note}</dd>
        </>
      )}
    </dl>
  );
}

export function ApprovalHistoryList({ events }: { events: ApprovalHistoryEvent[] }) {
  if (events.length === 0) {
    return <p className="text-sm" style={{ color: "var(--dt-text-muted)" }}>No history recorded.</p>;
  }
  return (
    <ol className="space-y-2 text-sm" aria-label="Approval history" data-testid="approval-history">
      {events.map((e, i) => (
        <li key={`${e.kind}-${i}`} className="border-l-2 pl-3" style={{ borderColor: e.available ? "var(--dt-border-medium)" : "var(--dt-border-base)" }}>
          <div className="font-medium" style={{ color: e.available ? "var(--dt-text-primary)" : "var(--dt-text-muted)" }}>
            {e.label}
            {!e.available && <span className="ml-1 text-xs font-normal">(information unavailable)</span>}
          </div>
          <div className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
            {formatDateTime(e.at) || "Time not recorded"}
            {e.actor_name ? ` · ${e.actor_name}` : e.actor_unavailable_reason ? ` · ${e.actor_unavailable_reason}` : ""}
            {e.actor_role ? ` (${roleLabel(e.actor_role)})` : ""}
            {e.actor_email ? ` · ${e.actor_email}` : ""}
          </div>
          {e.note && <div className="text-xs whitespace-pre-wrap">“{e.note}”</div>}
          {e.synthetic && <div className="mt-0.5"><SyntheticBadge /></div>}
        </li>
      ))}
    </ol>
  );
}
