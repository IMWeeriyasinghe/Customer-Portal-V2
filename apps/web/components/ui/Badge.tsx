"use client";

/** Explicit "Internal Bench" label - driven by the server's is_internal_bench flag, never by matching a client name. */
export function BenchBadge() {
  return (
    <span
      className="ml-1.5 inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
      style={{ background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)", border: "1px solid var(--dt-border-base)" }}
    >
      Internal Bench
    </span>
  );
}

/**
 * An unreconciled legacy client relationship - driven by the server's
 * classification="needs_review" state (UAT Round 3). Must never render
 * as Dijital Team or as Internal Bench, and must never be shown alongside
 * BenchBadge for the same relationship - the two are mutually exclusive.
 */
export function NeedsReviewBadge() {
  return (
    <span
      className="ml-1.5 inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
      style={{ background: "#fff3cd", color: "#664d03", border: "1px solid #ffe69c" }}
      title="This client relationship could not be safely classified as Dijital Team or Internal Bench and is pending review."
    >
      Needs Review
    </span>
  );
}

/**
 * Relationship source (UAT roles/relationships architecture pass) -
 * distinguishes a BambooHR-imported relationship (read-only, refreshed
 * by sync) from a Portal-managed one (editable by an admin). Every
 * relationship today is "PORTAL" - BambooHR sync does not yet write to
 * any relationship table (see docs/architecture/ROLE_RELATIONSHIP_ARCHITECTURE.md) -
 * this badge exists so that fact is visible, not just true by convention.
 */
export function SourceBadge({ source }: { source: string }) {
  const isBamboo = source === "BAMBOO_HR";
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
      style={
        isBamboo
          ? { background: "#e7f1ff", color: "#0a58ca", border: "1px solid #b6d4fe" }
          : { background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)", border: "1px solid var(--dt-border-base)" }
      }
      title={isBamboo ? "Imported from BambooHR - changes normally happen there, refreshed by sync" : "Created and managed in the portal"}
    >
      {isBamboo ? "BambooHR" : "Portal"}
    </span>
  );
}

/** Employment status (Active/Inactive/Terminated/...) - see docs/qa/CORE_UI_DATA_ISSUES.md #1 for why this exists. */
export function StatusBadge({ status }: { status: string }) {
  const isActive = status.trim().toLowerCase() === "active";
  return (
    <span
      className="inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium"
      style={
        isActive
          ? { background: "#d1e7dd", color: "#0f5132" }
          : { background: "#e2e3e5", color: "#41464b" }
      }
    >
      {status || "Unknown"}
    </span>
  );
}

const LEAVE_STATUS_STYLES: Record<string, { bg: string; text: string }> = {
  approved: { bg: "#d1e7dd", text: "#0f5132" },
  requested: { bg: "#fff3cd", text: "#664d03" },
  pending: { bg: "#fff3cd", text: "#664d03" },
  denied: { bg: "#f8d7da", text: "#842029" },
  canceled: { bg: "#e2e3e5", text: "#41464b" },
  cancelled: { bg: "#e2e3e5", text: "#41464b" },
  superceded: { bg: "#d3d3d4", text: "#212529" },
  superseded: { bg: "#d3d3d4", text: "#212529" },
};

/** Leave request status pill - same 5-status color mapping as legacy's .mi-badge-* classes. */
export function LeaveStatusBadge({ status }: { status: string }) {
  const key = status.trim().toLowerCase();
  const style = LEAVE_STATUS_STYLES[key] ?? { bg: "#e2e3e5", text: "#41464b" };
  return (
    <span
      className="inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium capitalize"
      style={{ background: style.bg, color: style.text }}
    >
      {status || "Unknown"}
    </span>
  );
}
