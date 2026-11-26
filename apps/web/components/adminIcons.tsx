/**
 * Restrained inline-SVG icon set for the Admin category tablist (UAT
 * Round 3 §7 visual uplift) - one per category, matching the same
 * stroke-width/size convention already used for chrome controls
 * (components/shell/icons.tsx). currentColor throughout so each icon
 * inherits the tab's own active/inactive text color rather than
 * introducing separate per-category hues.
 */
type IconProps = { className?: string };

const base = {
  width: 18,
  height: 18,
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.75,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
};

/** Overview - a dashboard/insight glyph. */
export function OverviewIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <rect x="3" y="3" width="7" height="9" rx="1.5" />
      <rect x="14" y="3" width="7" height="5" rx="1.5" />
      <rect x="14" y="12" width="7" height="9" rx="1.5" />
      <rect x="3" y="16" width="7" height="5" rx="1.5" />
    </svg>
  );
}

/** Access & Relationships - a people/network glyph. */
export function AccessIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <circle cx="8" cy="8" r="3" />
      <circle cx="17" cy="8" r="3" />
      <path d="M2.5 20c0-3 2.5-5.5 5.5-5.5S13.5 17 13.5 20" />
      <path d="M13 15.2c2.6.4 4.5 2.6 4.5 4.8" />
    </svg>
  );
}

/** Team Assignments - a hierarchy/org-chart glyph. */
export function TeamAssignmentsIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <circle cx="12" cy="4.5" r="2" />
      <path d="M12 6.5V11" />
      <path d="M5 17v-2a2 2 0 012-2h10a2 2 0 012 2v2" />
      <circle cx="5" cy="19.5" r="2" />
      <circle cx="12" cy="19.5" r="2" />
      <circle cx="19" cy="19.5" r="2" />
    </svg>
  );
}

/** Dashboard Content - a layout/content-tiles glyph. */
export function ContentIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <rect x="3" y="4" width="18" height="6" rx="1.5" />
      <rect x="3" y="13" width="8" height="7" rx="1.5" />
      <rect x="13" y="13" width="8" height="7" rx="1.5" />
    </svg>
  );
}

/** Data Synchronization - a refresh/data-flow glyph. */
export function SyncIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <path d="M4 12a8 8 0 0114-5.3L21 9" />
      <path d="M21 4v5h-5" />
      <path d="M20 12a8 8 0 01-14 5.3L3 15" />
      <path d="M3 20v-5h5" />
    </svg>
  );
}

/** Audit & Diagnostics - a shield/activity glyph. */
export function AuditIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z" />
      <path d="M9 12l2 2 4-4" />
    </svg>
  );
}

/** Impersonation - a read-only "view as" eye glyph. */
export function ImpersonationIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <path d="M1.5 12S5 5 12 5s10.5 7 10.5 7-3.5 7-10.5 7S1.5 12 1.5 12z" />
      <circle cx="12" cy="12" r="3" />
    </svg>
  );
}

/** Data Explorer - a read-only database/table glyph. */
export function DataExplorerIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <ellipse cx="12" cy="5.5" rx="8" ry="3" />
      <path d="M4 5.5V18c0 1.66 3.58 3 8 3s8-1.34 8-3V5.5" />
      <path d="M4 11.75c0 1.66 3.58 3 8 3s8-1.34 8-3" />
    </svg>
  );
}

/** Portal Invitations - an envelope with a send arrow. */
export function InvitationsIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <rect x="3" y="5" width="18" height="14" rx="2" />
      <path d="M3 7l9 6 9-6" />
    </svg>
  );
}

/** Client Documents - a document with folded corner and text lines. */
export function ClientDocumentsIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
      <path d="M14 3v5h5" />
      <path d="M9 13h6M9 17h6" />
    </svg>
  );
}

/** Merchandise Requests - a gift box. */
export function MerchandiseIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <rect x="3" y="8" width="18" height="4" rx="1" />
      <path d="M5 12v8a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-8M12 8v13" />
      <path d="M12 8c-1.5-3-5-3.5-5-1.5S10 8 12 8zm0 0c1.5-3 5-3.5 5-1.5S14 8 12 8z" />
    </svg>
  );
}

/** Merchandise Catalogue - a product tag. */
export function MerchandiseCatalogueIcon({ className }: IconProps) {
  return (
    <svg {...base} className={className} aria-hidden="true">
      <path d="M20.6 13.4 13.4 20.6a2 2 0 0 1-2.8 0L3 13V3h10l7.6 7.6a2 2 0 0 1 0 2.8z" />
      <circle cx="7.5" cy="7.5" r="1.5" />
    </svg>
  );
}
