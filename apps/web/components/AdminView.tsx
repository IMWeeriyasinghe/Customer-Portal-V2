"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useAuthContext } from "@/lib/AuthContext";
import { useUrlSubtab } from "@/lib/useUrlSubtab";
import { useMe } from "@/lib/MeContext";
import { getStoredRibbonExpanded, setStoredRibbonExpanded } from "@/lib/ribbonPreference";
import {
  api,
  ApiError,
  hasAnyManagementPermission,
  hasAnyPermission,
  hasPermission,
  PERMISSIONS,
  type AccessLookupSummary,
  type AdminClient,
  type AdminEmployee,
  type AdminUser,
  type ClientLookupOption,
  type UserLookupOption,
  type DerivedAccessStatus,
  type Me,
  type OverviewSummary,
  type PortalAnnouncementAdmin,
  type Preassignment,
  type Relationship,
  type VersionInfo,
  type ViewAsCandidate,
  type ViewAsSession,
} from "@/lib/api";
import { AccessLookupSection } from "./admin/AccessLookupSection";
import { AnnouncementsSection } from "./admin/AnnouncementsSection";
import { ImpersonationSection } from "./admin/ImpersonationSection";
import { PreassignmentsSection } from "./admin/PreassignmentsSection";
import { RelationshipsSection } from "./admin/RelationshipsSection";
import { TeamAssignmentsSection } from "./admin/TeamAssignmentsSection";
import { UsersSection } from "./admin/UsersSection";
import { SyncSection } from "./admin/SyncSection";
import { AuditHistorySection } from "./admin/AuditHistorySection";
import { ClientDocumentsSection } from "./admin/ClientDocumentsSection";
import { DataExplorerSection } from "./admin/DataExplorerSection";
import { DerivedAccessSection } from "./admin/DerivedAccessSection";
import { EffectiveAccessPanel } from "./admin/EffectiveAccessPanel";
import { MerchandiseCatalogueSection } from "./admin/MerchandiseCatalogueSection";
import { MerchandiseRequestsSection } from "./admin/MerchandiseRequestsSection";
import {
  AccessIcon,
  AuditIcon,
  ContentIcon,
  ClientDocumentsIcon,
  DataExplorerIcon,
  ImpersonationIcon,
  InvitationsIcon,
  MerchandiseCatalogueIcon,
  MerchandiseIcon,
  OverviewIcon,
  SyncIcon,
  TeamAssignmentsIcon,
} from "./adminIcons";
import { DismissibleNotice } from "./admin/adminShared";
import { DeliveryTestPanel } from "./admin/DeliveryTestPanel";
import { InvitationsSection } from "./admin/InvitationsSection";
import { ManagementLoader, type LoadStage } from "./admin/ManagementLoader";
import { OverviewSection } from "./admin/OverviewSection";
import { RetentionPanel } from "./admin/RetentionPanel";
import { AuthErrorState } from "./AuthErrorState";
// (Combobox / table primitives now used only by the extracted section components)

/**
 * Admin information architecture (UAT remediation round 2, item 7):
 * every section keeps its existing id/form/state and stays mounted at
 * all times (never unmounted, so no in-progress edit is ever lost
 * switching categories) - only the ACTIVE category's sections are
 * visible (`hidden` attribute, which also removes a hidden section from
 * the accessibility tree and tab order for free, satisfying "hidden
 * categories are not keyboard-focusable" without extra plumbing).
 * Capability-to-category mapping (every existing capability accounted
 * for, none dropped):
 *   Overview            - new, thin: identity/status summary only
 *   Access & Relationships - admin-users, admin-relationships
 *   Team Assignments    - admin-team, admin-preassignments
 *   Dashboard Content   - admin-announcements
 *   Data Synchronization - admin-sync
 *   Impersonation       - admin-viewas (its own category - promoted out
 *                          of Audit & Diagnostics so it's discoverable
 *                          on its own, not buried under an audit-log tab)
 *   Audit Log           - admin-audit
 */
// `shortLabel` is a narrow-viewport-only visible label (see the nav's
// mobile grid below) - the full `label` remains the accessible name via
// an explicit aria-label on every tab, so a screen reader always hears
// the full category name regardless of viewport.
// Order (mgmt-ux-viewas, 2026-10, item 6): Overview, Access & Relationships,
// Team Assignments, Portal Invitations, Impersonation, Dashboard Content,
// Data Synchronization, Data Explorer, Audit Log - this literal array order
// IS the rendered tab order (see the `.filter(...).map(...)` over
// ADMIN_CATEGORIES below), the keyboard/focus order (focusTab indexes into
// the same filtered list), and the screen-reader order (DOM order). Routes,
// permission gating (CATEGORY_PERMISSIONS, below) and section ids are keyed
// by `id`, never by array position, so reordering this array changes
// nothing else.
const ADMIN_CATEGORIES = [
  { id: "overview", label: "Overview", description: "A quick status summary of this portal." },
  {
    id: "access",
    label: "Access & Relationships",
    shortLabel: "Access",
    description: "Manage portal users and their client relationships (Client User, Client Manager, Diji CS).",
  },
  {
    id: "team",
    label: "Team Assignments",
    description: "Team-scoped manager assignments and portal preassignments.",
  },
  {
    id: "invitations",
    label: "Portal Invitations",
    shortLabel: "Invitations",
    description: "Invite people to the portal and track rollout: send, preview, and see sent / failed / logged-in status.",
  },
  {
    id: "impersonation",
    label: "Impersonation",
    description:
      "See the portal exactly as another user would - Client User, Client Manager, Diji CS, Business Partner, or any other role. Read-only, time-limited, and fully audited.",
  },
  {
    id: "content",
    label: "Dashboard Content",
    shortLabel: "Content",
    description: "Manage the Dashboard hero carousel and news feed, including images and attachments.",
  },
  {
    id: "documents",
    label: "Client Documents",
    shortLabel: "Documents",
    description: "Upload and manage the PDF brochures and documents each client sees in Client Services.",
  },
  {
    id: "catalogue",
    label: "Merchandise Catalogue",
    shortLabel: "Catalogue",
    description: "Create, publish and maintain the Branded Merchandise products customers can request.",
  },
  {
    id: "merchandise",
    label: "Merchandise Requests",
    shortLabel: "Merchandise",
    description: "Merchandise requests from Client Services and their HubSpot ticket status, with tools to confirm uncertain ones.",
  },
  {
    id: "sync",
    label: "Data Synchronization",
    shortLabel: "Data Sync",
    description: "Trigger and review BambooHR synchronization runs.",
  },
  {
    id: "explorer",
    label: "Data Explorer",
    description: "Read-only browser for the platform's underlying tables - diagnostic use only, never editable here.",
  },
  {
    id: "audit",
    label: "Audit Log",
    description: "The portal's full audit event history.",
  },
] as const;

type AdminCategoryId = (typeof ADMIN_CATEGORIES)[number]["id"];

const ADMIN_CATEGORY_ICONS: Record<AdminCategoryId, (props: { className?: string }) => React.JSX.Element> = {
  overview: OverviewIcon,
  access: AccessIcon,
  team: TeamAssignmentsIcon,
  content: ContentIcon,
  sync: SyncIcon,
  invitations: InvitationsIcon,
  impersonation: ImpersonationIcon,
  audit: AuditIcon,
  explorer: DataExplorerIcon,
  documents: ClientDocumentsIcon,
  catalogue: MerchandiseCatalogueIcon,
  merchandise: MerchandiseIcon,
};

const SECTION_CATEGORY: Record<string, AdminCategoryId> = {
  "admin-users": "access",
  "admin-relationships": "access",
  "admin-derived-access": "access",
  "admin-team": "team",
  "admin-preassignments": "team",
  "admin-announcements": "content",
  "admin-invitations": "invitations",
  "admin-viewas": "impersonation",
  "admin-sync": "sync",
  "admin-audit": "audit",
  "admin-explorer": "explorer",
  "admin-client-documents": "documents",
  "admin-catalogue": "catalogue",
  "admin-merchandise": "merchandise",
};

// Each Management tab is shown only when the caller holds AT LEAST ONE of
// its permissions (architecture plan §8). Backend enforcement is
// authoritative - this list only decides what the UI offers.
const CATEGORY_PERMISSIONS: Record<Exclude<AdminCategoryId, "overview">, readonly string[]> = {
  // `access` opens for anyone holding at least one of its four sub-tabs'
  // permissions (v2.5.0: the granular access_users.*/access_relationships.*/
  // access_effective.*/derived_access.* pairs, plus legacy access.manage as
  // a still-valid alternative). ACCESS_SUBTAB_PERMISSIONS below decides
  // which of the four sub-tabs an individual holder actually sees.
  access: [
    PERMISSIONS.accessManage,
    PERMISSIONS.accessLookupView,
    PERMISSIONS.accessUsersView,
    PERMISSIONS.accessUsersManage,
    PERMISSIONS.accessRelationshipsView,
    PERMISSIONS.accessRelationshipsManage,
    PERMISSIONS.accessEffectiveView,
    PERMISSIONS.accessEffectiveManage,
    PERMISSIONS.derivedAccessView,
    PERMISSIONS.derivedAccessManage,
  ],
  // `team` opens for team_assignments.manage OR the new preassignments.*
  // pair - TEAM_SUBTAB_PERMISSIONS below decides which of its two
  // sub-tabs an individual holder actually sees.
  team: [
    PERMISSIONS.teamAssignmentsManage,
    PERMISSIONS.preassignmentsView,
    PERMISSIONS.preassignmentsManage,
    PERMISSIONS.teamAssignmentsView,
    PERMISSIONS.teamAssignmentsManageAssignments,
    PERMISSIONS.teamAssignmentsManageExclusions,
  ],
  content: [PERMISSIONS.dashboardContentView, PERMISSIONS.dashboardContentManage],
  sync: [PERMISSIONS.syncView, PERMISSIONS.syncRun],
  invitations: [PERMISSIONS.portalInvitationsManage],
  impersonation: [PERMISSIONS.impersonationUse],
  audit: [PERMISSIONS.operationalAuditView, PERMISSIONS.securityAuditView],
  explorer: [PERMISSIONS.dataExplorerView],
  documents: [PERMISSIONS.clientDocumentsManage],
  catalogue: [PERMISSIONS.merchandiseCatalogueView, PERMISSIONS.merchandiseCatalogueManage],
  merchandise: [PERMISSIONS.merchandiseRequestsView],
};

// Which sub-tab(s) of the "access" category an individual permission holder
// may see (v2.5.0 - genuine per-sub-tab frontend gating; previously none of
// the four sub-tabs had any real permission check, only this category-level
// list above). access.manage remains a valid alternative on every one.
// v2.10.0 (approved plan §1): Access Lookup moves to FIRST position in both
// this object's key order and the JSX tab array below (ACCESS_SUBTAB_ORDER)
// - the two independent orderings that must change together. A permanent
// equality test (apps/web/__tests__/adminAccessTabOrder.test.ts) asserts
// they never drift apart again.
export const ACCESS_SUBTAB_PERMISSIONS = {
  // Access Lookup (v2.9.0, dedicated permission v2.10.0) - a consolidated
  // READ-ONLY cross-reference over data several other sub-tabs already
  // expose piecemeal. access_lookup.view (new) joins the legacy
  // access.manage/access_relationships.* combination that gated it before
  // this key existed - see app/api/v1/admin.py's _ACCESS_LOOKUP_PERMS for
  // the matching backend enforcement.
  lookup: [
    PERMISSIONS.accessLookupView,
    PERMISSIONS.accessManage,
    PERMISSIONS.accessRelationshipsView,
    PERMISSIONS.accessRelationshipsManage,
  ],
  users: [PERMISSIONS.accessManage, PERMISSIONS.accessUsersView, PERMISSIONS.accessUsersManage],
  relationships: [
    PERMISSIONS.accessManage, PERMISSIONS.accessRelationshipsView, PERMISSIONS.accessRelationshipsManage,
  ],
  effective: [PERMISSIONS.accessManage, PERMISSIONS.accessEffectiveView, PERMISSIONS.accessEffectiveManage],
  derived: [PERMISSIONS.derivedAccessView, PERMISSIONS.derivedAccessManage],
} as const;

// The JSX tab array's order, extracted as data so a test can assert it
// matches ACCESS_SUBTAB_PERMISSIONS's key order exactly (v2.10.0 §1).
export const ACCESS_SUBTAB_ORDER: readonly (keyof typeof ACCESS_SUBTAB_PERMISSIONS)[] = [
  "lookup",
  "users",
  "relationships",
  "effective",
  "derived",
];

// Which sub-tab(s) of the "team" category an individual permission holder
// may see - "assignments" (team-scoped manager/employee rosters) and
// "preassignments" are independent capabilities (v2.5.0 correction 5): a
// preassignments.*-only holder must not also see the unrelated
// manager/employee assignments sub-tab, and vice versa.
const TEAM_SUBTAB_PERMISSIONS = {
  assignments: [
    PERMISSIONS.accessManage,
    PERMISSIONS.teamAssignmentsManage,
    PERMISSIONS.teamAssignmentsView,
    PERMISSIONS.teamAssignmentsManageAssignments,
    PERMISSIONS.teamAssignmentsManageExclusions,
  ],
  preassignments: [
    PERMISSIONS.accessManage, PERMISSIONS.teamAssignmentsManage,
    PERMISSIONS.preassignmentsView, PERMISSIONS.preassignmentsManage,
    PERMISSIONS.teamAssignmentsView, PERMISSIONS.teamAssignmentsManageAssignments,
  ],
} as const;

// Allowlisted values for the linkable sub-tab parameters.
const TEAM_SUBTABS = ["assignments", "preassignments"] as const;
const INVITATION_SUBTABS = ["eligible", "history", "controls", "test"] as const;
const AUDIT_SUBTABS = ["events", "retention"] as const;

// v2.28.0: Portal Super Administrator is a superset of Portal Administrator.
function isFullAdministrator(roles: readonly string[] | undefined): boolean {
  return (roles ?? []).some((r) => r === "portal_administrator" || r === "portal_super_administrator");
}

function visibleCategories(me: Me | null | undefined): typeof ADMIN_CATEGORIES[number]["id"][] {
  const allAreas = Object.keys(CATEGORY_PERMISSIONS) as (keyof typeof CATEGORY_PERMISSIONS)[];
  const areas = allAreas.filter((id) => hasAnyPermission(me, CATEGORY_PERMISSIONS[id]));
  // The Overview is shown to ANY caller holding at least one Management
  // permission. It is safe because /admin/overview-summary composes each
  // block only behind that block's permission, and OverviewSection filters
  // each widget by `w.requires` - a single-permission holder sees only their
  // own widgets, never a metric outside their remit.
  return areas.length > 0 ? ["overview", ...areas] : areas;
}

// Presentation-only "alive" treatment (mirrors DashboardView/LeaveView/
// StaffTable/CalendarView's scoped style constants). A single wrapper +
// broad, structural CSS selectors (dt-card, section > h2, the shared
// primaryBtnCls/selectCls button/input classes, the tablist) uplift
// every one of this file's ~15 sections consistently without touching
// each section's own markup individually - every rule is presentation
// only (borders, shadows, transforms, opacity, gradients); no selector
// here changes which elements exist, their text, or their handlers.
const ADMIN_UI_STYLES = `
  .admin-alive { position: relative; }

  .admin-alive .admin-hero {
    position: relative;
    overflow: hidden;
    padding: 1.1rem 1.4rem;
    border: 1px solid rgba(241, 89, 42, .16);
    border-radius: 1.1rem;
    background:
      radial-gradient(circle at 90% 15%, rgba(251, 191, 36, .18), transparent 16rem),
      linear-gradient(120deg, rgba(255,255,255,.97), rgba(255,247,237,.92));
  }
  .admin-alive .admin-kicker {
    display: inline-flex;
    align-items: center;
    gap: .4rem;
    color: #bf1e2e;
    font-size: .66rem;
    font-weight: 800;
    letter-spacing: .14em;
    text-transform: uppercase;
  }
  .admin-alive .admin-kicker-dot {
    width: .42rem;
    height: .42rem;
    border-radius: 999px;
    background: #f1592a;
    box-shadow: 0 0 0 0 rgba(241,89,42,.35);
    animation: admin-pulse 2.6s ease-out infinite;
  }

  .admin-alive [role="tablist"] { border-radius: .1rem; }

  /*
   * Tab hover: colour only, never geometry.
   *
   * This used to be \`transform: translateY(-1px)\`, which is what broke
   * the pill outline on hover. Every tab paints a 1px border (the active
   * one a visible \`--dt-pill-active-border\`, the rest
   * \`1px solid transparent\`). Translating a bordered element by a
   * fractional device pixel lands its 1px top edge off the pixel grid, so
   * that edge rasterises at partial coverage and reads as a missing/cut
   * top border. It was compounded while the tablist was still a scroll
   * container (\`overflow-x-auto\` makes overflow-y compute to auto, which
   * clips on the block axis), so the 1px lift pushed the same edge into
   * that clip too; the nav is a grid/flex row now, but the pixel-grid
   * half of the cause is independent of that and would still bite.
   *
   * Fixing it by padding the container or nudging an offset would only
   * hide it. The source-level fix is to stop moving the element at all:
   * hover now reads as a background tint plus a real border colour, which
   * also gives inactive tabs a complete outline on hover instead of a
   * transparent one. Applies to every tab, active or not.
   */
  .admin-alive [role="tab"] {
    transition: background-color 160ms ease, border-color 160ms ease, box-shadow 160ms ease, color 160ms ease;
  }
  .admin-alive [role="tab"]:hover:not([aria-selected="true"]) {
    background-color: rgba(241, 89, 42, .07);
    border-color: rgba(241, 89, 42, .28) !important;
    color: var(--dt-text-primary);
  }
  .admin-alive [role="tab"][aria-selected="true"] { box-shadow: 0 6px 16px rgba(241, 89, 42, .18); }
  .admin-alive [role="tab"][aria-selected="true"]:hover { box-shadow: 0 8px 20px rgba(241, 89, 42, .26); }

  /* Responsive nav grid (replaces the old single-row overflow-x-auto
     strip, which scrolled horizontally on ordinary laptop widths once the
     sidebar + content padding ate into the usable width). Three modes,
     CSS-only, no JS width measurement and no dropdown:
       - narrow (<640px):  2-column grid of compact, wrapping tab buttons
       - mid (640-1279px): CSS grid, 3 cols up to 1023px then 4 cols from
                            1024px, so 8 items settle into ~4x2
       - wide (>=1280px):  a single wrapping flex row - effectively one
                            row whenever it fits, degrading to wrap
                            (never a scrollbar) if an unusually large set
                            of permitted categories ever doesn't fit
     A fixed column track count means 1-3 visible items simply occupy the
     leading cells at the same width as a full set - never stretched,
     never sparse-looking. */
  .admin-alive .admin-nav-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: .375rem;
  }
  @media (min-width: 640px) {
    .admin-alive .admin-nav-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  }
  @media (min-width: 1024px) {
    .admin-alive .admin-nav-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
  }
  @media (min-width: 1280px) {
    .admin-alive .admin-nav-grid {
      display: flex;
      flex-wrap: wrap;
    }
  }
  .admin-alive .admin-nav-tab {
    width: 100%;
    min-height: 44px;
  }
  @media (min-width: 1280px) {
    .admin-alive .admin-nav-tab { width: auto; min-height: 0; }
  }
  .admin-alive .admin-nav-tab .admin-nav-label-short { display: inline; }
  .admin-alive .admin-nav-tab .admin-nav-label-full { display: none; }
  @media (min-width: 640px) {
    .admin-alive .admin-nav-tab .admin-nav-label-short { display: none; }
    .admin-alive .admin-nav-tab .admin-nav-label-full { display: inline; }
  }

  /* Audit history's sub-nav only ever has 4 short-labelled categories
     (vs the main nav's up to 8), so it can comfortably drop to a single
     wrapping row a breakpoint earlier than the main nav. */
  @media (min-width: 1024px) {
    .admin-alive .admin-audit-nav-grid { display: flex; flex-wrap: wrap; }
    .admin-alive .admin-audit-nav-grid .admin-nav-tab { width: auto; min-height: 0; }
  }

  .admin-alive section h2 {
    position: relative;
    padding-left: .6rem;
  }
  .admin-alive section h2::before {
    content: "";
    position: absolute;
    left: 0;
    top: .1rem;
    bottom: .1rem;
    width: 3px;
    border-radius: 999px;
    background: linear-gradient(180deg, #f1592a, #fcb040);
  }

  .admin-alive .dt-card {
    border-radius: .85rem;
    transition: box-shadow 200ms ease, border-color 200ms ease, transform 200ms ease;
  }
  .admin-alive button.dt-card:hover, .admin-alive a.dt-card:hover {
    transform: translateY(-2px);
    box-shadow: 0 14px 30px rgba(88, 40, 14, .09);
  }

  .admin-alive section .rounded-lg.border,
  .admin-alive section .rounded-md.border {
    transition: border-color 200ms ease, box-shadow 200ms ease;
  }

  .admin-alive input:focus, .admin-alive select:focus, .admin-alive textarea:focus {
    outline: none;
    border-color: rgba(241, 89, 42, .6) !important;
    box-shadow: 0 0 0 3px rgba(241, 89, 42, .12);
  }

  .admin-alive .admin-primary-btn {
    background: linear-gradient(100deg, #bf1e2e, #f1592a 60%, #fcb040) !important;
    box-shadow: 0 8px 20px rgba(241, 89, 42, .18);
    transition: transform 160ms ease, box-shadow 160ms ease;
  }
  .admin-alive .admin-primary-btn:hover:not(:disabled) {
    transform: translateY(-2px);
    box-shadow: 0 12px 26px rgba(241, 89, 42, .25);
  }

  .admin-alive tbody tr { transition: background 150ms ease; }
  .admin-alive tbody tr:hover { background: rgba(255, 247, 237, .8); }

  .admin-alive .admin-metric-grid > * { animation: admin-rise 480ms both; }
  .admin-alive .admin-metric-grid > *:nth-child(2) { animation-delay: 40ms; }
  .admin-alive .admin-metric-grid > *:nth-child(3) { animation-delay: 80ms; }
  .admin-alive .admin-metric-grid > *:nth-child(4) { animation-delay: 120ms; }

  @keyframes admin-pulse { 70%, 100% { box-shadow: 0 0 0 7px rgba(241,89,42,0); } }
  @keyframes admin-rise { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
  @keyframes admin-progress { 0% { transform: translateX(-120%); } 100% { transform: translateX(420%); } }

  @media (prefers-reduced-motion: reduce) {
    .admin-alive *, .admin-alive *::before, .admin-alive *::after {
      animation-duration: .01ms !important;
      animation-iteration-count: 1 !important;
      transition-duration: .01ms !important;
    }
  }
`;

// Loaders (refresh() keys) a given mutation could have changed. Passing
// these to runAction refetches only what's affected instead of the whole
// ~10-endpoint fan-out, and the refetch is always `silent` so the page
// frame + every other section stay on screen.
const MUTATION_KEYS = {
  relationships: ["relationships", "users", "employees"],
  roles: ["users"],
  team: ["relationships", "employees"],
  preassignments: ["preassignments", "users", "relationships"],
  announcements: ["announcements"],
  viewAs: ["viewAsCandidates"],
  userActive: ["users"],
} as const;


export function AdminView() {
  const { headers, loading: authLoading, mode, selectDevIdentity, viewAsKey, setViewAsKey } = useAuthContext();
  const { me, loading: meLoading, error: meError, refetchMe } = useMe();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [clients, setClients] = useState<AdminClient[]>([]);
  const [clientLookup, setClientLookup] = useState<ClientLookupOption[]>([]);
  const [userLookup, setUserLookup] = useState<UserLookupOption[]>([]);
  const [accessLookupInitialOptions, setAccessLookupInitialOptions] = useState<AccessLookupSummary[]>([]);
  const [employees, setEmployees] = useState<AdminEmployee[]>([]);
  const [relationships, setRelationships] = useState<Relationship[]>([]);
  // Task 5 - searchable union of already-provisioned users and never-
  // logged-in BP/CM/pre-assigned identities eligible for View-As preview.
  // This replaced the earlier bulk derivedGrants fetch + roleSummaryForUser
  // as the Impersonation picker's data source (the candidates endpoint
  // already folds derived-grant/role info in server-side); per-user
  // derived grants for the Access & Relationships detail panel still come
  // from api.getAdminUserDetail's own `derived_grants` field, unaffected.
  const [viewAsCandidates, setViewAsCandidates] = useState<ViewAsCandidate[]>([]);
  const [preassignments, setPreassignments] = useState<Preassignment[]>([]);
  const [announcements, setAnnouncements] = useState<PortalAnnouncementAdmin[]>([]);
  const [, setDerivedStatusOverview] = useState<DerivedAccessStatus | null>(null);
  const [, setVersionInfo] = useState<VersionInfo | null>(null);
  // Permission-scoped Management Overview summary (GET /admin/overview-summary).
  // Fetched lazily and independently of refresh() when the Overview tab is
  // open - drives the operational alerts band. A fetch failure is silent
  // (the band simply doesn't render); no page-level error, no loader-array
  // coupling.
  const [overviewSummary, setOverviewSummary] = useState<OverviewSummary | null>(null);
  const [overviewSummaryError, setOverviewSummaryError] = useState<string | null>(null);
  const [overviewTick, setOverviewTick] = useState(0);
  const [, setLoading] = useState(true);
  // True once the first load has completed at least once - after that the
  // full-page skeleton is never shown again (a later refetch is `silent`).
  const [, setLoadedOnce] = useState(false);
  // Management categories whose datasets have been fetched at least once -
  // returning to one of these tabs does not re-fetch (genuine per-tab lazy
  // loading + cached tab state).
  const [loadedCategories, setLoadedCategories] = useState<Set<string>>(() => new Set());
  // "Taking longer than expected" - a real elapsed-time hint on the loader,
  // never a source of the percentage.
  const [slowFirstLoad, setSlowFirstLoad] = useState(false);
  // Flips true once and never back, when auth + the permission-scoped
  // Overview summary have both settled - the point the branded first-entry
  // loader hands off to the real console. Every later load is in-place.
  const [consoleShown, setConsoleShown] = useState(false);
  // A background refetch (post-mutation or a manual retry) is in flight -
  // drives a thin top progress bar, never a page blank.
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  // Per-widget load failures (Overview stays usable when one call fails):
  // key -> human message. Cleared per key on a successful (re)load.
  const [partialErrors, setPartialErrors] = useState<Record<string, string>>({});

  // Announcement form

  const [activeViewAsSession, setActiveViewAsSession] = useState<ViewAsSession | null>(null);

  // Recovers the active session's display metadata after a refresh (the
  // raw key already survived in sessionStorage - this just re-fetches
  // the target name/expiry for the form to show, UAT Round 3 §6).
  useEffect(() => {
    if (!headers || !viewAsKey) {
      setActiveViewAsSession(null);
      return;
    }
    let cancelled = false;
    api
      .getActiveViewAs(headers)
      .then((session) => {
        if (!cancelled) setActiveViewAsSession(session);
      })
      .catch(() => {
        if (!cancelled) setActiveViewAsSession(null);
      });
    return () => {
      cancelled = true;
    };
  }, [headers, viewAsKey]);

  // Admin category tabs (UAT remediation round 2, item 7): only the
  // active category's sections are visible at once - see ADMIN_CATEGORIES
  // above for the full rationale and capability mapping. Sections
  // themselves stay mounted (hidden, not removed) so no form loses
  // in-progress state when switching categories.
  // The active tab is reflected into `?tab=` so it survives a reload and a
  // shared link (DoD: tab + search + filter + sort + page live in the URL).
  const [activeCategory, setActiveCategory] = useState<AdminCategoryId>(() => {
    if (typeof window === "undefined") return "overview";
    const wanted = new URLSearchParams(window.location.search).get("tab");
    const ids = ADMIN_CATEGORIES.map((c) => c.id) as string[];
    return wanted && ids.includes(wanted) ? (wanted as AdminCategoryId) : "overview";
  });

  // The initializer above only ever runs once, at mount - so a navigation
  // that changes `?tab=` while AdminView stays mounted (e.g. a guided
  // product tour calling router.push("/admin?tab=team") from an already-
  // open /admin?tab=access) was previously silently ignored. Re-read the
  // URL after every navigation and follow it, mirroring what goToCategory
  // already does in the other direction (state -> URL).
  //
  // Keyed on the `tab` VALUE, not the whole query string: a section changing
  // its own parameter (sub-tab, search, page) must not re-apply a `tab` that
  // is about to be replaced. Otherwise this effect and the state -> URL one
  // below undo each other forever.
  const requestedTab = searchParams.get("tab");
  useEffect(() => {
    const ids = ADMIN_CATEGORIES.map((c) => c.id) as string[];
    if (requestedTab && ids.includes(requestedTab)) {
      setActiveCategory(requestedTab as AdminCategoryId);
    }
  }, [pathname, requestedTab]);

  // Collapsible/pinnable Management ribbon (item 3): an Office-style
  // "Pin expanded" / "Unpin (collapse)" control on the sticky tab ribbon,
  // so a normal/smaller laptop screen can reclaim the vertical space the
  // always-expanded grid used to take. Mirrors lib/sidebarPreference.ts's
  // exact pattern (see AppShell.tsx): server-rendered markup always starts
  // expanded (so there is no hydration mismatch), then a mount-only effect
  // resolves the real state - a stored preference wins outright; with none
  // stored, it falls back to a responsive default (collapsed below the
  // 1024px "normal laptop" boundary, expanded at/above it). Expanding or
  // collapsing never touches `activeCategory` - the selected tab survives
  // either way.
  const [ribbonExpanded, setRibbonExpanded] = useState(true);
  useEffect(() => {
    const stored = getStoredRibbonExpanded();
    // Matches useIsMobile's own max-width convention (lib/useIsMobile.ts),
    // not min-width - deliberately, so jsdom's test stub (vitest.setup.ts,
    // "never matches" i.e. matches:false meaning NOT narrow/desktop) gives
    // the correct expanded-by-default result in every test that doesn't
    // explicitly simulate a narrow viewport, with no change to that shared
    // stub needed.
    const isNormalLaptopOrNarrower = window.matchMedia("(max-width: 1023px)").matches;
    setRibbonExpanded(stored ?? !isNormalLaptopOrNarrower);
  }, []);
  const setRibbonExpandedPersisted = useCallback((next: boolean) => {
    setRibbonExpanded(next);
    setStoredRibbonExpanded(next);
  }, []);

  const [accessSubsection, setAccessSubsection] = useUrlSubtab("acctab", ACCESS_SUBTAB_ORDER, "users");
  const [teamSubsection, setTeamSubsection] = useUrlSubtab("teamtab", TEAM_SUBTABS, "assignments");
  // "Manage team visibility" (v2.10.0 §3): lifted navigation state from
  // Access Lookup into Team Assignments' prospective mode - deliberately
  // plain component state, never a URL query param, so a normalized
  // personal email never lands in browser history (approved plan, Part 1
  // Proposal C / Part 6 §3).
  const [prospectiveTarget, setProspectiveTarget] = useState<{ email_normalized: string; client_id: string } | null>(
    null,
  );
  const [invitationSubsection, setInvitationSubsection] = useUrlSubtab("invtab", INVITATION_SUBTABS, "eligible");
  // Whether Portal Invitations is running under the `production` delivery
  // policy - decides the sub-tab set (Production has no Delivery Controls
  // workflow: there is no allowlist to manage there) and their order. This
  // MUST come from the trusted backend health response, never a client
  // build-time flag - `null` (not yet known) intentionally shows the
  // narrower, safe two-tab set until the real answer arrives, so a
  // Production administrator can never even briefly see the Delivery
  // Controls tab while this is loading.
  const [invitationDeliveryEnv, setInvitationDeliveryEnv] = useState<"production" | "non_production" | null>(null);
  useEffect(() => {
    if (activeCategory !== "invitations" || !headers) return;
    let cancelled = false;
    api
      .getMailHealth(headers)
      .then((h) => {
        if (cancelled) return;
        setInvitationDeliveryEnv((h.environment || "").trim().toLowerCase() === "prod" ? "production" : "non_production");
      })
      .catch(() => {
        if (!cancelled) setInvitationDeliveryEnv(null);
      });
    return () => {
      cancelled = true;
    };
  }, [activeCategory, headers]);
  // Production has no "controls" sub-tab - snap back to Eligible Recipients
  // the moment the trusted environment answer confirms Production, whether
  // that came from a `?invtab=controls` deep link or a stale client state.
  useEffect(() => {
    if (invitationDeliveryEnv === "production" && invitationSubsection === "controls") {
      setInvitationSubsection("eligible");
    }
  }, [invitationDeliveryEnv, invitationSubsection, setInvitationSubsection]);
  const canTestDelivery = hasPermission(me, PERMISSIONS.portalInvitationsTestDelivery);
  const invitationTabs: Array<[typeof invitationSubsection, string, string]> = [
    ...(invitationDeliveryEnv === "non_production"
      ? ([
          ["eligible", "Eligible Recipients", "Choose people for the portal rollout"],
          ["controls", "Delivery Controls", "Approve internal test recipients (administrators)"],
          ["history", "Invitations & History", "Track delivery, sign-in and revoked access"],
        ] as Array<[typeof invitationSubsection, string, string]>)
      : ([
          ["eligible", "Eligible Recipients", "Choose people for the portal rollout"],
          ["history", "Invitations & History", "Track delivery, sign-in and revoked access"],
        ] as Array<[typeof invitationSubsection, string, string]>)),
    ...(canTestDelivery
      ? ([["test", "Delivery Test", "Verify the mail channel with a diagnostic email"]] as Array<
          [typeof invitationSubsection, string, string]
        >)
      : []),
  ];
  const [auditSubsection, setAuditSubsection] = useUrlSubtab("audittab", AUDIT_SUBTABS, "events");
  // Retention needs security_audit.view: never leave a link on an empty panel.
  useEffect(() => {
    if (me && auditSubsection === "retention" && !hasPermission(me, PERMISSIONS.securityAuditView)) {
      setAuditSubsection("events");
    }
  }, [me, auditSubsection, setAuditSubsection]);
  // Same for Delivery Test.
  useEffect(() => {
    if (me && invitationSubsection === "test" && !hasPermission(me, PERMISSIONS.portalInvitationsTestDelivery)) {
      setInvitationSubsection("eligible");
    }
  }, [me, invitationSubsection, setInvitationSubsection]);
  // The tabs this caller is actually permitted to see (RBAC §8), in the
  // canonical ADMIN_CATEGORIES order. Keyboard nav + the tab list + the
  // active-category fallback below all operate on this, not the full set.
  const permittedCategories = useMemo<AdminCategoryId[]>(() => {
    const allowed = new Set(visibleCategories(me));
    return ADMIN_CATEGORIES.map((c) => c.id).filter((id) => allowed.has(id));
  }, [me]);

  // If the current active category isn't one this caller may see (initial
  // "overview" default for a delegated user, or `me` changing), snap to the
  // first permitted one - a single-area user thus lands straight on it.
  useEffect(() => {
    if (permittedCategories.length > 0 && !permittedCategories.includes(activeCategory)) {
      setActiveCategory(permittedCategories[0]);
    }
  }, [permittedCategories, activeCategory]);

  // Same pattern, one level down (v2.5.0): which of the "access" category's
  // four sub-tabs, and the "team" category's two sub-tabs, this caller may
  // actually see - and snap the current selection to the first permitted
  // one if it isn't (never default to a hidden "users"/"assignments" tab).
  const permittedAccessSubtabs = useMemo<(keyof typeof ACCESS_SUBTAB_PERMISSIONS)[]>(() => {
    return (Object.keys(ACCESS_SUBTAB_PERMISSIONS) as (keyof typeof ACCESS_SUBTAB_PERMISSIONS)[]).filter(
      (id) => hasAnyPermission(me, ACCESS_SUBTAB_PERMISSIONS[id]),
    );
  }, [me]);
  useEffect(() => {
    if (permittedAccessSubtabs.length > 0 && !permittedAccessSubtabs.includes(accessSubsection)) {
      setAccessSubsection(permittedAccessSubtabs[0]);
    }
  }, [permittedAccessSubtabs, accessSubsection, setAccessSubsection]);

  const permittedTeamSubtabs = useMemo<(keyof typeof TEAM_SUBTAB_PERMISSIONS)[]>(() => {
    return (Object.keys(TEAM_SUBTAB_PERMISSIONS) as (keyof typeof TEAM_SUBTAB_PERMISSIONS)[]).filter((id) =>
      hasAnyPermission(me, TEAM_SUBTAB_PERMISSIONS[id]),
    );
  }, [me]);
  useEffect(() => {
    if (permittedTeamSubtabs.length > 0 && !permittedTeamSubtabs.includes(teamSubsection)) {
      setTeamSubsection(permittedTeamSubtabs[0]);
    }
  }, [permittedTeamSubtabs, teamSubsection, setTeamSubsection]);

  // Reflect the active tab into `?tab=` (merging, so a section's own
  // search/sort/filter/page params are left untouched). Covers every entry
  // point - tab click, keyboard nav, the permission-snap above - so a
  // reload or shared link reopens the same tab.
  useEffect(() => {
    if (typeof window === "undefined") return;
    const params = new URLSearchParams(window.location.search);
    if (params.get("tab") === activeCategory) return;
    params.set("tab", activeCategory);
    window.history.replaceState(null, "", `${window.location.pathname}?${params.toString()}`);
  }, [activeCategory]);

  // Overview summary: the ONLY dataset fetched on initial Management entry
  // (plus /version). The permission-scoped, compact /admin/overview-summary
  // replaces every list-derived Overview calculation. Re-fetched only on an
  // explicit bumpOverview() (a mutation that changes a widget) or a retry -
  // NOT on every mutation. `refreshing` is deliberately not a dependency.
  useEffect(() => {
    if (!headers || !hasAnyManagementPermission(me)) return;
    let cancelled = false;
    setOverviewSummaryError(null);
    // tick > 0 => triggered by a mutation/retry: bypass the server's TTL
    // cache so the widget reflects the change now. Initial load uses cache.
    const wantFresh = overviewTick > 0;
    Promise.resolve()
      .then(() => api.getOverviewSummary(headers, wantFresh))
      .then((s) => {
        if (!cancelled) {
          setOverviewSummary(s);
          setOverviewSummaryError(null);
        }
      })
      .catch((e) => {
        if (!cancelled) {
          setOverviewSummaryError(e instanceof ApiError ? e.message : "Could not load the Management overview");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [headers, me, overviewTick]);

  // Debounced Overview refetch trigger. A mutation that actually changes an
  // Overview widget calls this instead of the old full `refresh()` fan-out.
  const overviewBumpTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const bumpOverview = useCallback(() => {
    if (overviewBumpTimer.current) clearTimeout(overviewBumpTimer.current);
    overviewBumpTimer.current = setTimeout(() => setOverviewTick((t) => t + 1), 400);
  }, []);

  // Deep-link from an Overview widget (or elsewhere) to a Management tab,
  // optionally carrying a filter/sub-view intent. The intent is reflected into
  // the URL query string so the view is shareable and survives a reload; each
  // section reads its own slice of those params. `tab` is always set.
  const goToCategory = useCallback(
    (cat: AdminCategoryId, target?: Record<string, string>) => {
      setActiveCategory(cat);
      if (typeof window === "undefined") return;
      const params = new URLSearchParams();
      params.set("tab", cat);
      if (target) for (const [k, v] of Object.entries(target)) if (v) params.set(k, v);
      window.history.replaceState(null, "", `${window.location.pathname}?${params.toString()}`);
    },
    [],
  );

  useEffect(() => {
    if (consoleShown || authLoading || meLoading) return;
    const overviewNeeded = Boolean(me) && hasAnyManagementPermission(me);
    if (!overviewNeeded || overviewSummary !== null || overviewSummaryError !== null) {
      setConsoleShown(true);
    }
  }, [consoleShown, authLoading, meLoading, me, overviewSummary, overviewSummaryError]);

  useEffect(() => {
    if (consoleShown) {
      setSlowFirstLoad(false);
      return;
    }
    const t = setTimeout(() => setSlowFirstLoad(true), 12000);
    return () => clearTimeout(t);
  }, [consoleShown]);

  const tabRefs = useRef<Record<AdminCategoryId, HTMLButtonElement | null>>(
    {} as Record<AdminCategoryId, HTMLButtonElement | null>
  );

  function focusTab(index: number) {
    const list = permittedCategories.length > 0 ? permittedCategories : ADMIN_CATEGORIES.map((c) => c.id);
    const wrapped = (index + list.length) % list.length;
    const id = list[wrapped];
    setActiveCategory(id);
    tabRefs.current[id]?.focus();
  }

  function onTabKeyDown(e: React.KeyboardEvent, index: number) {
    if (e.key === "ArrowRight" || e.key === "ArrowDown") {
      e.preventDefault();
      focusTab(index + 1);
    } else if (e.key === "ArrowLeft" || e.key === "ArrowUp") {
      e.preventDefault();
      focusTab(index - 1);
    } else if (e.key === "Home") {
      e.preventDefault();
      focusTab(0);
    } else if (e.key === "End") {
      e.preventDefault();
      focusTab((permittedCategories.length || ADMIN_CATEGORIES.length) - 1);
    }
  }

  // `loading` gates the full-page skeleton and is only ever true for the
  // FIRST load (until `loadedOnce`). Every later refetch - including after a
  // mutation - runs `silent`: section state updates in place without
  // blanking the page (`refreshing` drives a thin top progress bar). `keys`
  // narrows the refetch to just the loaders a mutation could have touched.
  function refresh(opts?: {
    keys?: readonly string[];
    /** Only run loaders whose data one of these categories needs (+ always-on loaders like `version`). */
    categories?: readonly AdminCategoryId[];
    silent?: boolean;
  }) {
    if (!headers) return;
    // Waits on MeContext's own /me fetch (shared with the rest of the
    // app - see lib/MeContext.tsx) instead of AdminView fetching /me a
    // second time itself. Every call below is admin-only and 403s for a
    // non-admin, and Promise.all rejects on the FIRST rejection - firing
    // them before `me` has resolved (or for a non-admin) would surface a
    // raw 403 error message instead of the clean "Access denied" screen
    // below, exactly the failure mode the old sequential getMe()-first
    // fetch existed to avoid. Gating on meLoading/me here reproduces that
    // same guarantee without AdminView owning its own /me request.
    if (meLoading) return;
    const silent = opts?.silent === true;
    if (silent) setRefreshing(true);
    else setLoading(true);

    if (!me) {
      // MeContext's own /me fetch failed - replicate the same 401-vs-other
      // distinction the old local getMe().catch() block made, using the
      // error MeContext captured (see MeContextValue.error).
      if (meError instanceof ApiError && meError.status === 401) {
        setAuthError(meError);
      } else if (meError) {
        setError(meError.message);
      }
      setLoading(false);
      setRefreshing(false);
      return;
    }

    if (!hasAnyManagementPermission(me)) {
      setError(null);
      setAuthError(null);
      setLoading(false);
      setRefreshing(false);
      return;
    }

    // allSettled, not all: one failed widget's endpoint must not blank the
    // whole Admin page. Each section keeps its last good value and shows
    // its own inline error + Retry; a page-level error is used only when
    // every call fails (or /me itself is broken, handled above).
    type Loader<T> = {
      key: string;
      run: () => Promise<T>;
      apply: (value: T) => void;
      label: string;
      // Only fetched when the caller holds this permission (RBAC §8) - a
      // delegated Management user never even calls an endpoint outside
      // their remit (the backend also 403s it independently). `undefined`
      // = always fetched (e.g. version).
      needs?: string | readonly string[];
      // Which Management categories actually need this dataset. Undefined =
      // always fetched regardless of the open tab (only `version`). Genuine
      // per-tab lazy loading: a tab's datasets are fetched on first open,
      // never all up front. `overview` needs nothing here (it uses the
      // compact /admin/overview-summary via its own effect).
      categories?: readonly AdminCategoryId[];
    };
    const allLoaders: Loader<unknown>[] = [
      { key: "users", label: "users", needs: PERMISSIONS.accessManage, categories: ["access", "team"], run: () => api.listAdminUsers(headers), apply: (v) => setUsers(v as AdminUser[]) },
      { key: "clients", label: "clients", needs: PERMISSIONS.accessManage, categories: ["access"], run: () => api.listAdminClients(headers), apply: (v) => setClients(v as AdminClient[]) },
      // Separate from `clients` above: reachable by team_assignments.manage
      // alone (via the restricted /admin/clients/lookup endpoint), so the
      // Preassignments Client field populates whenever Team Assignments is
      // opened directly - never dependent on Access & Relationships having
      // been visited first in this session (that was the original bug).
      { key: "clientLookup", label: "clients", needs: [PERMISSIONS.accessManage, PERMISSIONS.teamAssignmentsManage, PERMISSIONS.preassignmentsView, PERMISSIONS.preassignmentsManage, PERMISSIONS.accessRelationshipsView, PERMISSIONS.accessRelationshipsManage], categories: ["access", "team"], run: () => api.listClientLookup(headers), apply: (v) => setClientLookup(v as ClientLookupOption[]) },
      { key: "userLookup", label: "users", needs: [PERMISSIONS.accessManage, PERMISSIONS.accessRelationshipsView, PERMISSIONS.accessRelationshipsManage], categories: ["access"], run: () => api.listUserLookup(headers), apply: (v) => setUserLookup(v as UserLookupOption[]) },
      // Access Lookup's bounded initial-options list (v2.11.0) - fetched
      // once per Access & Relationships visit, same preload-registry
      // pattern Impersonation's candidate list already uses, so the
      // combobox has real content to show on first focus with zero added
      // per-field-open cost. Uses the SAME permission set Access Lookup
      // itself is gated by.
      { key: "accessLookupInitialOptions", label: "access lookup starting list", needs: [PERMISSIONS.accessManage, PERMISSIONS.accessRelationshipsView, PERMISSIONS.accessRelationshipsManage, PERMISSIONS.accessLookupView], categories: ["access"], run: () => api.getAccessLookupInitialOptions(headers), apply: (v) => setAccessLookupInitialOptions(v as AccessLookupSummary[]) },
      { key: "employees", label: "employees", needs: [PERMISSIONS.accessManage, PERMISSIONS.teamAssignmentsManage], categories: ["access", "team"], run: () => api.listAdminEmployees(headers), apply: (v) => setEmployees(v as AdminEmployee[]) },
      // Same class of bug the clientLookup comment above describes, missed
      // when that fix was made: relationships (the Team-scoped manager
      // relationship dropdown's data source) must also be reachable by
      // team_assignments.manage alone, so a Team-Assignments-only admin
      // (no access.manage) sees eligible relationships populate on first
      // open of Team Assignments directly, not only after visiting Access
      // & Relationships first in this session.
      { key: "relationships", label: "relationships", needs: [PERMISSIONS.accessManage, PERMISSIONS.teamAssignmentsManage, PERMISSIONS.accessRelationshipsView, PERMISSIONS.accessRelationshipsManage], categories: ["access", "team"], run: () => api.listRelationships(headers), apply: (v) => setRelationships(v as Relationship[]) },
      { key: "preassignments", label: "pre-assignments", needs: PERMISSIONS.accessManage, categories: ["team"], run: () => api.listPreassignments(headers), apply: (v) => setPreassignments(v as Preassignment[]) },
      { key: "announcements", label: "announcements", needs: PERMISSIONS.dashboardContentView, categories: ["content"], run: () => api.listAnnouncementsAdmin(headers), apply: (v) => setAnnouncements(v as PortalAnnouncementAdmin[]) },
      { key: "viewAsCandidates", label: "impersonation candidates", needs: PERMISSIONS.impersonationUse, categories: ["impersonation"], run: () => api.listViewAsCandidates(headers), apply: (v) => setViewAsCandidates(v as ViewAsCandidate[]) },
      { key: "version", label: "version", run: () => api.getVersion(), apply: (v) => setVersionInfo(v as VersionInfo) },
    ];
    const keySet = opts?.keys ? new Set(opts.keys) : null;
    const catSet = opts?.categories ? new Set<string>(opts.categories) : null;
    const loaders = allLoaders.filter(
      (l) =>
        (keySet === null || keySet.has(l.key)) &&
        (catSet === null ||
          l.categories === undefined ||
          l.categories.some((c) => catSet.has(c))) &&
        (l.needs === undefined ||
          (typeof l.needs === "string" ? hasPermission(me, l.needs) : hasAnyPermission(me, l.needs))),
    );
    if (loaders.length === 0) {
      setRefreshing(false);
      return;
    }

    Promise.allSettled(loaders.map((l) => l.run())).then((results) => {
      let anyAuth401: ApiError | null = null;
      let okCount = 0;
      // Compute everything synchronously first (a state updater must be a
      // pure reducer - side effects and counters can't live inside it).
      const ranErrors: Record<string, string | null> = {};
      results.forEach((res, i) => {
        const l = loaders[i];
        if (res.status === "fulfilled") {
          l.apply(res.value);
          ranErrors[l.key] = null; // clear this key's error
          okCount += 1;
        } else {
          const err = res.reason;
          if (err instanceof ApiError && err.status === 401) anyAuth401 = err;
          ranErrors[l.key] = err instanceof ApiError ? err.message : `Could not load ${l.label}`;
        }
      });
      // Only touch the partial-error entries for the loaders we actually
      // ran - a scoped post-mutation refetch must not clear (or re-raise)
      // another section's error, or re-blank the page.
      setPartialErrors((prev) => {
        const next = { ...prev };
        for (const [k, v] of Object.entries(ranErrors)) {
          if (v === null) delete next[k];
          else next[k] = v;
        }
        return next;
      });
      if (anyAuth401) {
        setAuthError(anyAuth401);
        setError(null);
      } else if (okCount === 0 && keySet === null && catSet === null) {
        // A truly-full refresh (no key or category scope) where nothing
        // loaded = a real page-level failure. A scoped per-tab load that
        // fails surfaces as that tab's own inline error, never a page blank.
        const firstMsg = Object.values(ranErrors).find((v): v is string => v !== null);
        setError(firstMsg ?? "Could not load admin data");
      } else {
        setError(null);
      }
      setLoading(false);
      setRefreshing(false);
      setLoadedOnce(true);
    });
  }

  // Genuine per-tab lazy loading. On first entry we fetch ONLY the datasets
  // the initial tab needs (Overview needs none - it uses /overview-summary).
  // Each other tab's datasets load the first time it is opened; a tab already
  // in `loadedCategories` is not re-fetched on return. Every tab-triggered
  // load is SILENT - the console shell + tablist stay on screen and the
  // opening section shows its own skeleton (the branded first-entry loader
  // is gated only on auth + the Overview summary, below).
  useEffect(() => {
    if (authLoading || meLoading || !headers || !me) return;
    setLoadedOnce(true);
    if (!hasAnyManagementPermission(me)) return;
    if (loadedCategories.has(activeCategory)) return;
    setLoadedCategories((prev) => new Set(prev).add(activeCategory));
    refresh({ categories: [activeCategory], silent: true });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [headers, authLoading, meLoading, me, activeCategory]);

  async function runAction(
    action: () => Promise<unknown>,
    keys?: readonly string[],
    opts?: { apply?: (result: unknown) => void; bumpOverview?: boolean },
  ) {
    setActionError(null);
    try {
      const result = await action();
      if (opts?.apply) {
        // Splice the server's returned entity straight into local state -
        // no dataset refetch, no full-screen anything.
        opts.apply(result);
      } else {
        refresh({ keys, silent: true });
      }
      if (opts?.bumpOverview) bumpOverview();
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Action failed");
    }
  }


  // MeContext's own /me fetch failed - surface the sign-in error screen for
  // a 401 (session expired), or a plain error for anything else, exactly as
  // the pre-lazy-loading path did.
  if (!authLoading && !meLoading && !me) {
    if (meError instanceof ApiError && meError.status === 401) {
      return (
        <AuthErrorState
          errorCode={meError.errorCode}
          message={meError.message}
          mode={mode}
          onSignOutDev={mode === "dev" ? () => selectDevIdentity(null) : undefined}
        />
      );
    }
    return (
      <div className="mx-auto max-w-6xl px-6 py-10">
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          {meError?.message ?? "Could not load your account."}
        </div>
      </div>
    );
  }

  // Branded, REAL-progress loader ONLY for the very first entry. Once the
  // console is shown, every refetch is silent and the real page stays on
  // screen (a thin progress bar shows for `refreshing`) - a mutation never
  // blanks the Management console again. The percentage is
  // (settled stages / total), never a timer.
  if (!consoleShown && !authError) {
    const overviewNeeded = Boolean(me) && hasAnyManagementPermission(me);
    const stages: LoadStage[] = [
      { id: "auth", label: "Authentication & effective permissions", done: !authLoading && !meLoading },
      { id: "shell", label: "Management shell", done: !authLoading && !meLoading && Boolean(me) },
      {
        id: "summary",
        label: "Permission-scoped Overview summary",
        done: !authLoading && !meLoading && (!overviewNeeded || overviewSummary !== null),
        failed: Boolean(overviewSummaryError) && overviewSummary === null,
      },
      { id: "ready", label: "Ready", done: false },
    ];
    return (
      <div className="mx-auto max-w-6xl px-6 py-8">
        <ManagementLoader
          stages={stages}
          takingLong={slowFirstLoad}
          onRetry={() => {
            setOverviewSummaryError(null);
            setLoadedCategories(new Set());
            refresh({ categories: [activeCategory] });
          }}
        />
      </div>
    );
  }

  if (authError) {
    return (
      <AuthErrorState
        errorCode={authError.errorCode}
        message={authError.message}
        mode={mode}
        onSignOutDev={mode === "dev" ? () => selectDevIdentity(null) : undefined}
      />
    );
  }

  if (error) {
    return (
      <div className="mx-auto max-w-6xl px-6 py-10">
        <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">{error}</div>
      </div>
    );
  }

  if (me && !hasAnyManagementPermission(me)) {
    return (
      <div className="mx-auto max-w-md px-6 py-16 text-center">
        <h1 className="text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Access denied
        </h1>
        <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          The Management console requires a Portal Administrator or a delegated Management role.
        </p>
      </div>
    );
  }

  const pendingPreassignmentCount = preassignments.filter((p) => p.status === "PENDING").length;

  // Frontend build metadata (inlined at build) vs the live API's own
  // /version. Parity = same semantic version AND same commit. Only warn
  // when we actually have both sides to compare.
  // Retry after a section error: a silent, non-blanking refetch of exactly
  // the tabs whose data has already been loaded (the page frame and every
  // other section stay put). Also re-pulls the Overview summary.
  const retryAll = () => {
    setOverviewSummaryError(null);
    setOverviewTick((t) => t + 1);
    refresh({ categories: [...loadedCategories] as AdminCategoryId[], silent: true });
  };

  return (
    <div className="admin-alive mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8">
      <style>{ADMIN_UI_STYLES}</style>
      {refreshing && (
        <div
          className="fixed inset-x-0 top-0 z-50 h-0.5 overflow-hidden"
          role="status"
          aria-live="polite"
          aria-label="Refreshing"
        >
          <div className="h-full w-1/3 animate-[admin-progress_1s_ease-in-out_infinite]" style={{ background: "var(--dt-gradient-brand)" }} />
        </div>
      )}
      <div className="admin-hero">
        <p className="admin-kicker">
          <span className="admin-kicker-dot" aria-hidden="true" /> Portal administration
        </p>
        <h1 className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Management
        </h1>
      </div>

      <div
        className="sticky -mx-4 mt-4 border-b bg-[var(--dt-surface-50)] px-4 py-2 sm:-mx-6 sm:px-6"
        style={{
          top: "var(--dt-header-height)",
          zIndex: "var(--dt-z-nav)",
          borderColor: "var(--dt-border-base)",
        }}
      >
        {/* Collapsed form (item 3): a compact bar naming only the current
            tab, never the full grid - this is what actually reclaims
            vertical space on a normal/smaller laptop screen. The
            `role="tablist"` + individual `role="tab"` buttons stay on the
            SAME elements regardless of expanded/collapsed state (the
            buttons themselves are simply not rendered while collapsed,
            same as a permission-hidden tab already not rendering - no
            separate "fake tablist" markup to keep in sync). */}
        {ribbonExpanded ? (
          <div className="flex items-start gap-2">
            <div role="tablist" aria-label="Admin categories" className="admin-nav-grid min-w-0 flex-1">
              {ADMIN_CATEGORIES.filter((c) => permittedCategories.includes(c.id)).map((c, index) => {
            const active = activeCategory === c.id;
            const Icon = ADMIN_CATEGORY_ICONS[c.id];
            const shortLabel = "shortLabel" in c ? c.shortLabel : c.label;
            // Tab badges are pure functions of the latest overviewSummary
            // (plus the local preassignment/view-as state) - refetched
            // whenever the Overview is, so none can go stale.
            const ov = overviewSummary;
            const badgeCount: number | string | null =
              c.id === "team"
                ? pendingPreassignmentCount || null
                : c.id === "impersonation" && activeViewAsSession
                  ? "LIVE"
                  : c.id === "invitations"
                    ? ov?.invitations?.needs_attention || null
                    : c.id === "sync"
                      ? (ov?.sync && (ov.sync.consecutive_failures >= 2 || ov.sync.last_status === "FAILED")
                          ? "!"
                          : null)
                      : c.id === "content"
                        ? ov?.content?.needs_attention || null
                        : c.id === "access"
                          ? ov?.derived_access?.quarantined_users || null
                          : null;
            return (
              <button
                key={c.id}
                type="button"
                id={`admin-tab-${c.id}`}
                data-tour={`admin-${c.id}`}
                role="tab"
                aria-selected={active}
                aria-controls={`admin-panel-${c.id}`}
                aria-label={c.label}
                title={c.description}
                tabIndex={active ? 0 : -1}
                ref={(el) => {
                  tabRefs.current[c.id] = el;
                }}
                onClick={() => setActiveCategory(c.id)}
                onKeyDown={(e) => onTabKeyDown(e, index)}
                className="admin-nav-tab flex items-center justify-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium transition-colors focus-visible:outline-2 sm:justify-start"
                style={
                  active
                    ? {
                        background: "var(--dt-pill-active-bg)",
                        borderColor: "var(--dt-pill-active-border)",
                        color: "var(--dt-pill-active-text)",
                        border: "1px solid",
                      }
                    : { color: "var(--dt-text-secondary)", border: "1px solid transparent" }
                }
              >
                <Icon />
                <span className="admin-nav-label-short text-center leading-tight">{shortLabel}</span>
                <span className="admin-nav-label-full truncate">{c.label}</span>
                {!!badgeCount && (
                  <span
                    className="ml-0.5 inline-flex min-w-[1.25rem] shrink-0 items-center justify-center rounded-full px-1.5 text-xs font-semibold"
                    style={
                      active
                        ? { background: "rgba(255,255,255,0.35)", color: "var(--dt-pill-active-text)" }
                        : { background: "var(--dt-surface-100)", color: "var(--dt-text-secondary)" }
                    }
                  >
                    {badgeCount}
                  </span>
                )}
              </button>
            );
              })}
            </div>
            <button
              type="button"
              aria-expanded={true}
              aria-controls="admin-nav-grid"
              aria-label="Collapse the Management ribbon"
              title="Collapse ribbon (unpin) - reclaims vertical space"
              onClick={() => setRibbonExpandedPersisted(false)}
              className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md transition-colors focus-visible:outline-2 motion-reduce:transition-none"
              style={{ color: "var(--dt-text-secondary)" }}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="transition-transform motion-reduce:transition-none" style={{ transform: "rotate(180deg)" }}>
                <path d="M6 15l6-6 6 6" />
              </svg>
            </button>
          </div>
        ) : (
          <div className="flex items-center gap-2" id="admin-nav-grid">
            {(() => {
              const current = ADMIN_CATEGORIES.find((c) => c.id === activeCategory);
              const CurrentIcon = current ? ADMIN_CATEGORY_ICONS[current.id] : null;
              return (
                <div className="flex min-w-0 flex-1 items-center gap-2 text-sm font-medium" style={{ color: "var(--dt-pill-active-text)" }}>
                  {CurrentIcon && <CurrentIcon />}
                  <span className="truncate">{current?.label ?? "Management"}</span>
                </div>
              );
            })()}
            <button
              type="button"
              aria-expanded={false}
              aria-controls="admin-nav-grid"
              aria-label="Expand the Management ribbon"
              title="Expand ribbon (pin expanded) - shows every Management tab"
              onClick={() => setRibbonExpandedPersisted(true)}
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md transition-colors focus-visible:outline-2 motion-reduce:transition-none"
              style={{ color: "var(--dt-text-secondary)" }}
            >
              <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M6 9l6 6 6-6" />
              </svg>
            </button>
          </div>
        )}
      </div>

      <p className="mt-3 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        {ADMIN_CATEGORIES.find((c) => c.id === activeCategory)?.description}
      </p>

      {activeCategory === "access" && (
        <nav aria-label="Access and Relationships sections" className="sticky top-2 z-20 mt-3 grid grid-cols-2 gap-1.5 rounded-xl border bg-white/95 p-1.5 shadow-sm backdrop-blur md:grid-cols-5" style={{ borderColor: "#f4c7ad" }}>
          {ACCESS_SUBTAB_ORDER
            // Reorder (v2.10.0 §1): Access Lookup, Users, Relationships,
            // Effective Access, Derived Access - sourced from the SAME
            // ACCESS_SUBTAB_ORDER array ACCESS_SUBTAB_PERMISSIONS's key
            // order mirrors, so the two can never silently drift apart.
            .map((id) => {
              const labels: Record<keyof typeof ACCESS_SUBTAB_PERMISSIONS, [string, string]> = {
                lookup: ["Access Lookup", "Pre-login identity search"],
                users: ["Users", "People and roles"],
                relationships: ["Relationships", "Client access scope"],
                effective: ["Effective Access", "Individual capabilities"],
                derived: ["Derived Access", "Automated access rules"],
              };
              const [label, description] = labels[id];
              return [id, label, description] as const;
            })
            .filter(([id]) => permittedAccessSubtabs.includes(id as keyof typeof ACCESS_SUBTAB_PERMISSIONS))
            .map(([id, label, description]) => (
            <button key={id} type="button" role="tab" aria-label={label} aria-selected={accessSubsection === id} onClick={() => setAccessSubsection(id as typeof accessSubsection)} className={`cursor-pointer rounded-lg px-3 py-2 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 ${accessSubsection === id ? "shadow-sm" : "hover:bg-orange-50"}`} style={accessSubsection === id ? { background: "linear-gradient(110deg, #fff0e8, #fff9e8)", color: "#b9341b" } : { color: "var(--dt-text-primary)" }}>
              <span className="block text-xs font-semibold">{label}</span>
              <span className="mt-0.5 hidden text-[10px] font-normal text-slate-500 lg:block">{description}</span>
            </button>
          ))}
        </nav>
      )}
      {activeCategory === "team" && (
        <nav
          aria-label="Team Assignment sections"
          className="sticky top-2 z-20 mt-3 grid grid-cols-2 gap-1.5 rounded-xl border bg-white/95 p-1.5 shadow-sm backdrop-blur"
          style={{ borderColor: "#f4c7ad" }}
        >
          {[
            ["admin-team", "Assignments", "Current manager teams"],
            ["admin-preassignments", "Preassignments", "Access before first sign-in"],
          ]
            .filter(([id]) => {
              const sub = id === "admin-team" ? "assignments" : "preassignments";
              return permittedTeamSubtabs.includes(sub as keyof typeof TEAM_SUBTAB_PERMISSIONS);
            })
            .map(([id, label, description]) => {
            const sub = id === "admin-team" ? "assignments" : "preassignments";
            const active = teamSubsection === sub;
            return <button
              key={id}
              type="button"
              role="tab"
              aria-label={label}
              aria-selected={active}
              onClick={() => setTeamSubsection(sub)}
              title={description}
              className={`cursor-pointer rounded-lg px-3 py-2 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 ${active ? "shadow-sm" : "hover:bg-orange-50"}`}
              style={active ? { background: "linear-gradient(110deg, #fff0e8, #fff9e8)", color: "#b9341b" } : { color: "var(--dt-text-primary)" }}
            >
              <span className="block text-xs font-semibold">{label}</span>
              <span className="mt-0.5 hidden text-[10px] font-normal text-slate-500 sm:block">{description}</span>
            </button>;
          })}
        </nav>
      )}
      {activeCategory === "invitations" && (
        <nav
          aria-label="Portal Invitation sections"
          className="sticky top-2 z-20 mt-3 grid gap-1.5 rounded-xl border bg-white/95 p-1.5 shadow-sm backdrop-blur"
          style={{ borderColor: "#f4c7ad", gridTemplateColumns: `repeat(${invitationTabs.length}, minmax(0, 1fr))` }}
        >
          {invitationTabs.map(([id, label, description]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-label={label}
              aria-selected={invitationSubsection === id}
              onClick={() => setInvitationSubsection(id)}
              className={`cursor-pointer rounded-lg px-3 py-2 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 ${invitationSubsection === id ? "shadow-sm" : "hover:bg-orange-50"}`}
              style={invitationSubsection === id ? { background: "linear-gradient(110deg, #fff0e8, #fff9e8)", color: "#b9341b" } : undefined}
            >
              <span className="block text-xs font-semibold">{label}</span>
              <span className="mt-0.5 hidden text-[10px] text-slate-500 sm:block">{description}</span>
            </button>
          ))}
        </nav>
      )}
      {activeCategory === "audit" && (
        <nav aria-label="Audit sections" className="sticky top-2 z-20 mt-3 grid grid-cols-2 gap-1.5 rounded-xl border bg-white/95 p-1.5 shadow-sm backdrop-blur" style={{ borderColor: "#f4c7ad" }}>
          {[["events", "Audit Events", "Search user, security and operational activity"], ["retention", "Retention & Legal Holds", "Policy, searchable window and protected records"]].map(([id, label, description]) => <button key={id} type="button" role="tab" aria-label={label} aria-selected={auditSubsection === id} onClick={() => setAuditSubsection(id as typeof auditSubsection)} className={`cursor-pointer rounded-lg px-3 py-2 text-left transition ${auditSubsection === id ? "shadow-sm" : "hover:bg-orange-50"}`} style={auditSubsection === id ? { background: "linear-gradient(110deg, #fff0e8, #fff9e8)", color: "#b9341b" } : undefined}><span className="block text-xs font-semibold">{label}</span><span className="mt-0.5 hidden text-[10px] text-slate-500 sm:block">{description}</span></button>)}
        </nav>
      )}

      <div className="mt-4 space-y-10">
        {actionError && (
          <DismissibleNotice onDismiss={() => setActionError(null)}>{actionError}</DismissibleNotice>
        )}

        {Object.keys(partialErrors).length > 0 && (
          <div
            role="status"
            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-sm"
            style={{ borderColor: "#f59e0b", background: "#fffbeb", color: "#92400e" }}
          >
            <span>
              Some data failed to load: {Object.values(partialErrors)[0]}
              {Object.keys(partialErrors).length > 1 ? ` (+${Object.keys(partialErrors).length - 1} more)` : ""}
            </span>
            <button type="button" onClick={retryAll} className="rounded-full border px-2.5 py-0.5 text-xs font-medium" style={{ borderColor: "#f59e0b" }}>
              Retry
            </button>
          </div>
        )}

        {/* ---------------- Overview ---------------- */}
        <section
          id="admin-overview"
          hidden={activeCategory !== "overview"}
          role="tabpanel"
          aria-labelledby="admin-tab-overview"
        >
          <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
            Overview
          </h2>
          {me && (
            <OverviewSection
              summary={overviewSummary}
              loading={!overviewSummary && !overviewSummaryError}
              error={overviewSummaryError}
              onRetry={retryAll}
              me={me}
              viewAs={activeViewAsSession}
              go={goToCategory}
              permittedCategories={permittedCategories}
            />
          )}
        </section>

      {/* ---------------- Users ---------------- */}
      <UsersSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-users"] || accessSubsection !== "users"}
        headers={headers}
        me={me}
        users={users}
        setUsers={setUsers}
        bumpOverview={bumpOverview}
        refetchMe={refetchMe}
        onError={setActionError}
      />

      {/* ---------------- Relationships ---------------- */}
      <RelationshipsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-relationships"] || accessSubsection !== "relationships"}
        headers={headers}
        canManage={hasAnyPermission(me, [PERMISSIONS.accessManage, PERMISSIONS.accessRelationshipsManage])}
        userOptions={userLookup}
        usersLoading={
          activeCategory === SECTION_CATEGORY["admin-relationships"] &&
          accessSubsection === "relationships" &&
          refreshing &&
          userLookup.length === 0
        }
        usersError={partialErrors.userLookup ?? null}
        onRetryUsers={() => refresh({ keys: ["userLookup"], silent: true })}
        clientOptions={clientLookup}
        clientsLoading={
          activeCategory === SECTION_CATEGORY["admin-relationships"] &&
          accessSubsection === "relationships" &&
          refreshing &&
          clientLookup.length === 0
        }
        clientsError={partialErrors.clientLookup ?? null}
        onRetryClients={() => refresh({ keys: ["clientLookup"], silent: true })}
        setRelationships={setRelationships}
        runAction={runAction}
      />

      <section hidden={activeCategory !== "access" || accessSubsection !== "effective"} role="tabpanel" aria-label="Effective Access">
        <EffectiveAccessPanel headers={headers} users={users} canManage={isFullAdministrator(me?.roles)} active={activeCategory === "access" && accessSubsection === "effective"} />
      </section>

      {/* ---------------- Derived Access Control Centre ---------------- */}
      <section
        id="admin-derived-access"
        hidden={activeCategory !== SECTION_CATEGORY["admin-derived-access"] || accessSubsection !== "derived"}
        role="tabpanel"
        aria-labelledby="admin-tab-access"
      >
        <DerivedAccessSection
          headers={headers}
          active={activeCategory === SECTION_CATEGORY["admin-derived-access"] && accessSubsection === "derived"}
          canManage={hasAnyPermission(me, [PERMISSIONS.accessManage, PERMISSIONS.derivedAccessManage])}
          onStatusChange={setDerivedStatusOverview}
        />
      </section>

      {/* ---------------- Access Lookup ---------------- */}
      <AccessLookupSection
        headers={headers}
        hidden={activeCategory !== SECTION_CATEGORY["admin-relationships"] || accessSubsection !== "lookup"}
        initialOptions={accessLookupInitialOptions}
        initialOptionsLoading={
          activeCategory === SECTION_CATEGORY["admin-relationships"] &&
          accessSubsection === "lookup" &&
          refreshing &&
          accessLookupInitialOptions.length === 0
        }
        canManageTeamVisibility={hasAnyPermission(me, [
          PERMISSIONS.accessManage,
          PERMISSIONS.teamAssignmentsManage,
          PERMISSIONS.teamAssignmentsManageAssignments,
          PERMISSIONS.teamAssignmentsManageExclusions,
        ])}
        onManageTeamVisibility={(target) => {
          setProspectiveTarget(target);
          setActiveCategory(SECTION_CATEGORY["admin-team"]);
          setTeamSubsection("assignments");
        }}
      />

      {/* ---------------- Team members (TEAM_SCOPED managers) ---------------- */}
      <TeamAssignmentsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-team"] || teamSubsection !== "assignments"}
        headers={headers}
        users={users}
        employees={employees}
        relationships={relationships}
        prospectiveTarget={prospectiveTarget}
        onClearProspectiveTarget={() => setProspectiveTarget(null)}
        runAction={runAction}
        teamKeys={MUTATION_KEYS.team}
        canManageAssignments={hasAnyPermission(me, [
          PERMISSIONS.accessManage,
          PERMISSIONS.teamAssignmentsManage,
          PERMISSIONS.teamAssignmentsManageAssignments,
        ])}
        canManageExclusions={hasAnyPermission(me, [
          PERMISSIONS.accessManage,
          PERMISSIONS.teamAssignmentsManage,
          PERMISSIONS.teamAssignmentsManageExclusions,
        ])}
      />

      {/* ---------------- Portal preassignments ---------------- */}
      <PreassignmentsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-preassignments"] || teamSubsection !== "preassignments"}
        headers={headers}
        canManage={hasAnyPermission(me, [
          PERMISSIONS.accessManage,
          PERMISSIONS.teamAssignmentsManage,
          PERMISSIONS.preassignmentsManage,
        ])}
        clientOptions={clientLookup}
        clientsLoading={
          activeCategory === SECTION_CATEGORY["admin-preassignments"] &&
          refreshing &&
          clientLookup.length === 0
        }
        clientsError={partialErrors.clientLookup ?? null}
        onRetryClients={() => refresh({ keys: ["clientLookup"], silent: true })}
        setPreassignments={setPreassignments}
        runAction={runAction}
        preassignmentKeys={MUTATION_KEYS.preassignments}
      />

      {/* ---------------- Announcements ---------------- */}
      <AnnouncementsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-announcements"]}
        headers={headers}
        announcements={announcements}
        setAnnouncements={setAnnouncements}
        runAction={runAction}
        announcementKeys={MUTATION_KEYS.announcements}
        onError={setActionError}
      />

      {/* ---------------- Portal Invitations ---------------- */}
      <InvitationsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-invitations"] || invitationSubsection === "test"}
        activeSubsection={invitationSubsection === "test" ? "eligible" : invitationSubsection}
        showDeliveryControlsTab={invitationDeliveryEnv === "non_production"}
        onOpenDeliveryControls={() => setInvitationSubsection("controls")}
        headers={headers}
        onError={setActionError}
        bumpOverview={bumpOverview}
      />

      {canTestDelivery && (
        <DeliveryTestPanel
          hidden={activeCategory !== SECTION_CATEGORY["admin-invitations"] || invitationSubsection !== "test"}
          headers={headers}
          active={activeCategory === SECTION_CATEGORY["admin-invitations"] && invitationSubsection === "test"}
        />
      )}

      {/* ---------------- Impersonation (audited view-as) ---------------- */}
      <ImpersonationSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-viewas"]}
        headers={headers}
        viewAsCandidates={viewAsCandidates}
        candidatesLoading={
          activeCategory === SECTION_CATEGORY["admin-viewas"] &&
          refreshing &&
          viewAsCandidates.length === 0
        }
        candidatesError={partialErrors.viewAsCandidates ?? null}
        onRetryCandidates={() => refresh({ keys: ["viewAsCandidates"], silent: true })}
        activeViewAsSession={activeViewAsSession}
        setActiveViewAsSession={setActiveViewAsSession}
        setViewAsKey={setViewAsKey}
        runAction={runAction}
        onNavigateHome={() => router.push("/")}
      />

      {/* ---------------- Sync runs ---------------- */}
      <SyncSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-sync"]}
        headers={headers}
        active={activeCategory === SECTION_CATEGORY["admin-sync"]}
        onError={setActionError}
      />

      {/* ---------------- Audit history ---------------- */}
      <section
        id="admin-audit"
        hidden={activeCategory !== SECTION_CATEGORY["admin-audit"]}
        role="tabpanel"
        aria-labelledby="admin-tab-audit"
      >
        <div hidden={auditSubsection !== "events"}><AuditHistorySection
          headers={headers}
          users={users}
          active={activeCategory === SECTION_CATEGORY["admin-audit"]}
        /></div>
        {hasPermission(me, PERMISSIONS.securityAuditView) && (
          <div hidden={auditSubsection !== "retention"}><RetentionPanel
            headers={headers}
            canEdit={isFullAdministrator(me?.roles)}
            active={activeCategory === SECTION_CATEGORY["admin-audit"] && auditSubsection === "retention"}
          /></div>
        )}
      </section>

      {/* ---------------- Client Documents ---------------- */}
      <section
        id="admin-client-documents"
        hidden={activeCategory !== SECTION_CATEGORY["admin-client-documents"]}
        role="tabpanel"
        aria-labelledby="admin-tab-documents"
      >
        <ClientDocumentsSection
          headers={headers}
          active={activeCategory === SECTION_CATEGORY["admin-client-documents"]}
          canManage={hasPermission(me, PERMISSIONS.clientDocumentsManage)}
          viewAsActive={Boolean(me?.viewing_as)}
        />
      </section>

      {/* ---------------- Merchandise Catalogue ---------------- */}
      <section
        id="admin-catalogue"
        hidden={activeCategory !== SECTION_CATEGORY["admin-catalogue"]}
        role="tabpanel"
        aria-labelledby="admin-tab-catalogue"
      >
        <MerchandiseCatalogueSection
          headers={headers}
          active={activeCategory === SECTION_CATEGORY["admin-catalogue"]}
          canManage={hasPermission(me, PERMISSIONS.merchandiseCatalogueManage)}
          viewAsActive={Boolean(me?.viewing_as)}
        />
      </section>

      {/* ---------------- Merchandise Requests ---------------- */}
      <section
        id="admin-merchandise"
        hidden={activeCategory !== SECTION_CATEGORY["admin-merchandise"]}
        role="tabpanel"
        aria-labelledby="admin-tab-merchandise"
      >
        <MerchandiseRequestsSection
          headers={headers}
          active={activeCategory === SECTION_CATEGORY["admin-merchandise"]}
          viewAsActive={Boolean(me?.viewing_as)}
          initialOpenRequestId={searchParams.get("request") ?? undefined}
        />
      </section>

      {/* ---------------- Data Explorer ---------------- */}
      <section
        id="admin-explorer"
        hidden={activeCategory !== SECTION_CATEGORY["admin-explorer"]}
        role="tabpanel"
        aria-labelledby="admin-tab-explorer"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Data Explorer
        </h2>
        <p className="mt-1 text-sm text-slate-500">
          Read-only browser for the platform&apos;s underlying tables, for diagnostic/support use. Nothing here can
          be created, edited, or deleted.
        </p>
        <DataExplorerSection headers={headers} active={activeCategory === SECTION_CATEGORY["admin-explorer"]} />
      </section>
      </div>
    </div>
  );
}

