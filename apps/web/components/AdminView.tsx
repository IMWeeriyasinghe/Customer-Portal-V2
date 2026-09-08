"use client";

import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuthContext } from "@/lib/AuthContext";
import { useMe } from "@/lib/MeContext";
import {
  api,
  ApiError,
  ASSIGNABLE_ROLES,
  auditRoleKey,
  hasAnyManagementPermission,
  hasAnyPermission,
  hasPermission,
  PERMISSIONS,
  roleLabel,
  type AdminClient,
  type AdminEmployee,
  type AdminUser,
  type AdminUserDetail,
  type AuditCategory,
  type AuditEvent,
  type AuditTimelineEntry,
  type AuditTimelinePage,
  type AuthHeaders,
  type DataExplorerRows,
  type DataExplorerTable,
  type DerivedAccessActionResult,
  type DerivedAccessStatus,
  type Me,
  type OverviewSummary,
  type PortalAnnouncementAdmin,
  type Preassignment,
  type Relationship,
  type SyncRun,
  type VersionInfo,
  type ViewAsCandidate,
  type ViewAsSession,
} from "@/lib/api";
import { buildInfo, config, shaMatches } from "@/lib/config";
import { formatTimestamp } from "@/lib/datetime";
import { isRichTextEmpty, richTextToPlain } from "@/lib/richText";
import {
  AccessIcon,
  AuditIcon,
  ContentIcon,
  DataExplorerIcon,
  ImpersonationIcon,
  OverviewIcon,
  SyncIcon,
  TeamAssignmentsIcon,
} from "./adminIcons";
import { EffectiveAccessPanel } from "./admin/EffectiveAccessPanel";
import { AuthErrorState } from "./AuthErrorState";
import { AuthenticatedImage } from "./ui/AuthenticatedImage";
import { Combobox, CONTROL_HEIGHT_CLS, type ComboboxOption } from "./ui/Combobox";
import { Pagination } from "./ui/Pagination";
import { SkeletonBlock } from "./ui/Skeleton";
import { Avatar } from "./ui/Avatar";
import { RichText } from "./ui/RichText";
import { RichTextEditor } from "./ui/RichTextEditor";
import { SourceBadge } from "./ui/Badge";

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
    id: "content",
    label: "Dashboard Content",
    shortLabel: "Content",
    description: "Manage the Dashboard hero carousel and news feed, including images and attachments.",
  },
  {
    id: "sync",
    label: "Data Synchronization",
    shortLabel: "Data Sync",
    description: "Trigger and review BambooHR synchronization runs.",
  },
  {
    id: "impersonation",
    label: "Impersonation",
    description:
      "See the portal exactly as another user would - Client User, Client Manager, Diji CS, Business Partner, or any other role. Read-only, time-limited, and fully audited.",
  },
  {
    id: "audit",
    label: "Audit Log",
    description: "The portal's full audit event history.",
  },
  {
    id: "explorer",
    label: "Data Explorer",
    description: "Read-only browser for the platform's underlying tables - diagnostic use only, never editable here.",
  },
] as const;

type AdminCategoryId = (typeof ADMIN_CATEGORIES)[number]["id"];

const ADMIN_CATEGORY_ICONS: Record<AdminCategoryId, (props: { className?: string }) => React.JSX.Element> = {
  overview: OverviewIcon,
  access: AccessIcon,
  team: TeamAssignmentsIcon,
  content: ContentIcon,
  sync: SyncIcon,
  impersonation: ImpersonationIcon,
  audit: AuditIcon,
  explorer: DataExplorerIcon,
};

const SECTION_CATEGORY: Record<string, AdminCategoryId> = {
  "admin-users": "access",
  "admin-relationships": "access",
  "admin-derived-access": "access",
  "admin-team": "team",
  "admin-preassignments": "team",
  "admin-announcements": "content",
  "admin-viewas": "impersonation",
  "admin-sync": "sync",
  "admin-audit": "audit",
  "admin-explorer": "explorer",
};

// Each Management tab is shown only when the caller holds AT LEAST ONE of
// its permissions (architecture plan §8). Backend enforcement is
// authoritative - this list only decides what the UI offers.
const CATEGORY_PERMISSIONS: Record<Exclude<AdminCategoryId, "overview">, readonly string[]> = {
  access: [PERMISSIONS.accessManage],
  team: [PERMISSIONS.teamAssignmentsManage],
  content: [PERMISSIONS.dashboardContentView, PERMISSIONS.dashboardContentManage],
  sync: [PERMISSIONS.syncView, PERMISSIONS.syncRun],
  impersonation: [PERMISSIONS.impersonationUse],
  audit: [PERMISSIONS.operationalAuditView, PERMISSIONS.securityAuditView],
  explorer: [PERMISSIONS.dataExplorerView],
};

function visibleCategories(me: Me | null | undefined): typeof ADMIN_CATEGORIES[number]["id"][] {
  const allAreas = Object.keys(CATEGORY_PERMISSIONS) as (keyof typeof CATEGORY_PERMISSIONS)[];
  const areas = allAreas.filter((id) => hasAnyPermission(me, CATEGORY_PERMISSIONS[id]));
  // Overview carries cross-domain widgets (sync status, access counts,
  // derived-access, ...), so it is shown ONLY to a user who holds EVERY
  // Management area - effectively a full Portal Administrator. A delegated
  // user (even one with two areas) skips Overview and lands directly on
  // their first permitted area, never seeing a widget outside their remit
  // (architecture plan §8 - "no generic status strip").
  return areas.length === allAreas.length ? ["overview", ...areas] : areas;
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

const ASSIGNMENT_TYPES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS"];
const MANAGER_SCOPES = ["CLIENT_WIDE", "TEAM_SCOPED"];
// DIJI_BP intentionally excluded - a preassignment can only carry a
// client_id_hint, but a Business Partner relationship targets an employee, so it
// could never actually activate on first login (see admin.py's
// _VALID_PREASSIGNMENT_ROLES for the full explanation).
const PREASSIGNMENT_ROLES = ["CLIENT_USER", "CLIENT_MANAGER", "DIJI_CS"];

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

/**
 * First-load skeleton for the Management console - keeps the page STRUCTURE
 * (hero + tablist + an Overview-shaped grid) so the initial load never
 * flashes a bare "Loading…" line or a blank screen. Shown only until the
 * first data load completes; every later refetch is silent (see
 * AdminView's `loadedOnce` / `refreshing`). Static under reduced motion -
 * `.dt-skeleton` (globals.css) already suppresses its shimmer there.
 */
function AdminSkeleton() {
  return (
    <div className="admin-alive mx-auto max-w-[1600px] px-4 py-6 sm:px-6 sm:py-8 lg:px-8" aria-hidden="true">
      <SkeletonBlock className="h-3 w-40" />
      <SkeletonBlock className="mt-2 h-7 w-56" />
      <div className="mt-4 flex flex-wrap gap-2 border-b pb-3" style={{ borderColor: "var(--dt-border-base)" }}>
        {Array.from({ length: 7 }).map((_, i) => (
          <SkeletonBlock key={i} className="h-8 w-28 rounded-full" />
        ))}
      </div>
      <SkeletonBlock className="mt-5 h-16 w-full rounded-lg" />
      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="dt-card p-4">
            <SkeletonBlock className="h-3 w-20" />
            <SkeletonBlock className="mt-3 h-7 w-16" />
          </div>
        ))}
      </div>
      <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-2">
        <div className="dt-card p-4">
          <SkeletonBlock className="h-3 w-32" />
          {Array.from({ length: 4 }).map((_, i) => (
            <SkeletonBlock key={i} className="mt-2.5 h-4 w-full" />
          ))}
        </div>
        <div className="dt-card p-4">
          <SkeletonBlock className="h-3 w-32" />
          {Array.from({ length: 4 }).map((_, i) => (
            <SkeletonBlock key={i} className="mt-2.5 h-4 w-full" />
          ))}
        </div>
      </div>
      <span className="sr-only" role="status" aria-live="polite">
        Loading the Management console…
      </span>
    </div>
  );
}

export function AdminView() {
  const { headers, loading: authLoading, mode, selectDevIdentity, viewAsKey, setViewAsKey } = useAuthContext();
  const { me, loading: meLoading, error: meError } = useMe();
  const router = useRouter();
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [clients, setClients] = useState<AdminClient[]>([]);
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
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [syncRuns, setSyncRuns] = useState<SyncRun[]>([]);
  const [derivedStatusOverview, setDerivedStatusOverview] = useState<DerivedAccessStatus | null>(null);
  const [versionInfo, setVersionInfo] = useState<VersionInfo | null>(null);
  // Permission-scoped Management Overview summary (GET /admin/overview-summary).
  // Fetched lazily and independently of refresh() when the Overview tab is
  // open - drives the operational alerts band. A fetch failure is silent
  // (the band simply doesn't render); no page-level error, no loader-array
  // coupling.
  const [overviewSummary, setOverviewSummary] = useState<OverviewSummary | null>(null);
  const [loading, setLoading] = useState(true);
  // True once the first load has completed at least once - after that the
  // full-page skeleton is never shown again (a later refetch is `silent`).
  const [loadedOnce, setLoadedOnce] = useState(false);
  // A background refetch (post-mutation or a manual retry) is in flight -
  // drives a thin top progress bar, never a page blank.
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [authError, setAuthError] = useState<ApiError | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  // Per-widget load failures (Overview stays usable when one call fails):
  // key -> human message. Cleared per key on a successful (re)load.
  const [partialErrors, setPartialErrors] = useState<Record<string, string>>({});

  // Relationship grant form
  const [grantUserId, setGrantUserId] = useState("");
  const [grantClientId, setGrantClientId] = useState("");
  const [grantType, setGrantType] = useState(ASSIGNMENT_TYPES[0]);
  const [grantManagerScope, setGrantManagerScope] = useState(MANAGER_SCOPES[0]);

  // Team member form
  const [teamAssignmentId, setTeamAssignmentId] = useState("");
  const [teamEmployeeId, setTeamEmployeeId] = useState("");

  // Preassignment form
  const [preEmail, setPreEmail] = useState("");
  const [preRole, setPreRole] = useState(PREASSIGNMENT_ROLES[0]);
  const [preClientId, setPreClientId] = useState("");

  // Announcement form
  const [annEditingId, setAnnEditingId] = useState<string | null>(null);
  const [annTitle, setAnnTitle] = useState("");
  const [annSubtitle, setAnnSubtitle] = useState("");
  const [annCtaLabel, setAnnCtaLabel] = useState("");
  const [annCtaUrl, setAnnCtaUrl] = useState("");
  const [annImageUrl, setAnnImageUrl] = useState("");
  const [annAltText, setAnnAltText] = useState("");
  const [annArea, setAnnArea] = useState("News");
  const [annSortOrder, setAnnSortOrder] = useState(0);
  const [annStartDate, setAnnStartDate] = useState("");
  const [annEndDate, setAnnEndDate] = useState("");
  const [annUploading, setAnnUploading] = useState(false);
  const [annAttachmentName, setAnnAttachmentName] = useState("");
  const [annAttachmentMime, setAnnAttachmentMime] = useState("");
  const [annAttachmentUrl, setAnnAttachmentUrl] = useState("");
  const [annAttachmentUploading, setAnnAttachmentUploading] = useState(false);
  const [annDownloading, setAnnDownloading] = useState(false);
  // Tracks an image/attachment url uploaded THIS session that hasn't
  // been saved yet - only these get eagerly cleaned up on remove/
  // replace/reset. An already-persisted value (loaded via Edit) is left
  // alone here; the save endpoint's own diff-based lifecycle cleanup
  // handles that case when the form is actually submitted.
  const [annStagedImageUrl, setAnnStagedImageUrl] = useState<string | null>(null);
  const [annStagedAttachmentUrl, setAnnStagedAttachmentUrl] = useState<string | null>(null);

  // View-as form. viewAsTarget is a ViewAsCandidate's email_normalized
  // (its unique picker key - a prospective candidate has no user id yet).
  const [viewAsTarget, setViewAsTarget] = useState("");
  const [viewAsReason, setViewAsReason] = useState("");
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

  // User search / detail
  const [userSearch, setUserSearch] = useState("");
  const [expandedUserId, setExpandedUserId] = useState<string | null>(null);
  const [userDetail, setUserDetail] = useState<AdminUserDetail | null>(null);
  const [userDetailLoading, setUserDetailLoading] = useState(false);
  // Which user's inline function-role editor is open (one at a time).
  const [editingRolesUserId, setEditingRolesUserId] = useState<string | null>(null);
  // Only a Portal Administrator may grant/revoke function roles - the
  // backend enforces this independently (403 otherwise).
  const canManageFunctionRoles = me?.roles?.includes("portal_administrator") ?? false;
  // By User (default, user-first) vs By Role (role-first, "who has this role")
  // - both views read the same already-fetched `users` array, no extra request.
  const [usersSubView, setUsersSubView] = useState<"byUser" | "byRole">("byUser");
  const [userPage, setUserPage] = useState(1);

  /** Jumps from the By Role view to a specific user's editor in By User. */
  function manageRolesFor(userId: string) {
    setUsersSubView("byUser");
    setEditingRolesUserId(userId);
  }

  // Manual sync trigger
  const [syncDryRun, setSyncDryRun] = useState(true);
  const [syncRunning, setSyncRunning] = useState(false);
  const [lastSyncResult, setLastSyncResult] = useState<SyncRun | null>(null);

  // Admin category tabs (UAT remediation round 2, item 7): only the
  // active category's sections are visible at once - see ADMIN_CATEGORIES
  // above for the full rationale and capability mapping. Sections
  // themselves stay mounted (hidden, not removed) so no form loses
  // in-progress state when switching categories.
  const [activeCategory, setActiveCategory] = useState<AdminCategoryId>("overview");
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

  // Overview summary: fetched once the Overview tab is opened by a user who
  // holds at least one Management permission. Independent of refresh() -
  // best-effort, silent on failure (the alerts band simply doesn't render).
  // Re-fetched after a silent refresh so a mutation's effect on an alert
  // (e.g. a pre-assignment approved) shows without a full reload.
  useEffect(() => {
    if (!headers || activeCategory !== "overview" || !hasAnyManagementPermission(me)) return;
    let cancelled = false;
    // Promise.resolve().then(...) so even a synchronous throw (e.g. the
    // method missing) rejects the chain rather than escaping the effect.
    Promise.resolve()
      .then(() => api.getOverviewSummary(headers))
      .then((s) => {
        if (!cancelled) setOverviewSummary(s);
      })
      .catch(() => {
        if (!cancelled) setOverviewSummary(null);
      });
    return () => {
      cancelled = true;
    };
  }, [headers, activeCategory, me, refreshing]);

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
  function refresh(opts?: { keys?: readonly string[]; silent?: boolean }) {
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
    };
    const allLoaders: Loader<unknown>[] = [
      { key: "users", label: "users", needs: PERMISSIONS.accessManage, run: () => api.listAdminUsers(headers), apply: (v) => setUsers(v as AdminUser[]) },
      { key: "clients", label: "clients", needs: PERMISSIONS.accessManage, run: () => api.listAdminClients(headers), apply: (v) => setClients(v as AdminClient[]) },
      { key: "employees", label: "employees", needs: [PERMISSIONS.accessManage, PERMISSIONS.teamAssignmentsManage], run: () => api.listAdminEmployees(headers), apply: (v) => setEmployees(v as AdminEmployee[]) },
      { key: "relationships", label: "relationships", needs: PERMISSIONS.accessManage, run: () => api.listRelationships(headers), apply: (v) => setRelationships(v as Relationship[]) },
      { key: "preassignments", label: "pre-assignments", needs: PERMISSIONS.accessManage, run: () => api.listPreassignments(headers), apply: (v) => setPreassignments(v as Preassignment[]) },
      { key: "announcements", label: "announcements", needs: PERMISSIONS.dashboardContentView, run: () => api.listAnnouncementsAdmin(headers), apply: (v) => setAnnouncements(v as PortalAnnouncementAdmin[]) },
      { key: "auditEvents", label: "recent activity", needs: PERMISSIONS.securityAuditView, run: () => api.listAuditEvents(headers), apply: (v) => setAuditEvents(v as AuditEvent[]) },
      { key: "syncRuns", label: "sync runs", needs: PERMISSIONS.syncView, run: () => api.listSyncRuns(headers), apply: (v) => setSyncRuns(v as SyncRun[]) },
      { key: "viewAsCandidates", label: "impersonation candidates", needs: PERMISSIONS.impersonationUse, run: () => api.listViewAsCandidates(headers), apply: (v) => setViewAsCandidates(v as ViewAsCandidate[]) },
      { key: "version", label: "version", run: () => api.getVersion(), apply: (v) => setVersionInfo(v as VersionInfo) },
    ];
    const keySet = opts?.keys ? new Set(opts.keys) : null;
    const loaders = allLoaders.filter(
      (l) =>
        (keySet === null || keySet.has(l.key)) &&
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
      } else if (okCount === 0 && keySet === null) {
        // A full refresh where nothing loaded = a real page-level failure.
        // Surface the first real error message (matches prior behaviour),
        // not a generic string.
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

  useEffect(() => {
    if (!authLoading) refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [headers, authLoading, meLoading, me]);

  async function runAction(
    action: () => Promise<unknown>,
    keys?: readonly string[],
  ) {
    setActionError(null);
    try {
      await action();
      refresh({ keys, silent: true });
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Action failed");
    }
  }

  /** Safe confirmation prompt before a destructive/consequential action - never fires the action silently. */
  function confirmedAction(
    message: string,
    action: () => Promise<unknown>,
    keys?: readonly string[],
  ) {
    if (!window.confirm(message)) return;
    runAction(action, keys);
  }

  /** Best-effort cleanup of a THIS-SESSION staged (not-yet-saved) upload
   *  - never called for a value that was already persisted (loaded via
   *  Edit) or after a failed save, only on an explicit remove/replace/
   *  reset/cancel. A no-op server-side for anything it didn't itself
   *  issue, so this can never affect an external https:// URL. */
  function cleanupStagedUpload(url: string | null) {
    if (!url) return;
    api.deleteStagedAnnouncementMedia(headers, url).catch(() => {
      // Best-effort only - a hard browser crash mid-session can still
      // leave an orphan; see docs/DELIVERY_STATUS.md for the documented
      // age-based follow-up. Never surfaced as a user-facing error.
    });
  }

  /** Clears every form field, without touching any staged upload - used
   *  after a successful save (the staged file is now persisted, cleaning
   *  it up here would delete what the announcement now references). */
  function clearAnnouncementFormFields() {
    setAnnEditingId(null);
    setAnnTitle("");
    setAnnSubtitle("");
    setAnnCtaLabel("");
    setAnnCtaUrl("");
    setAnnImageUrl("");
    setAnnAltText("");
    setAnnArea("News");
    setAnnSortOrder(0);
    setAnnStartDate("");
    setAnnEndDate("");
    setAnnAttachmentUrl("");
    setAnnAttachmentName("");
    setAnnAttachmentMime("");
    setAnnStagedImageUrl(null);
    setAnnStagedAttachmentUrl(null);
  }

  /** Full reset/cancel - also cleans up any this-session staged upload
   *  that was never saved. */
  function resetAnnouncementForm() {
    cleanupStagedUpload(annStagedImageUrl);
    cleanupStagedUpload(annStagedAttachmentUrl);
    clearAnnouncementFormFields();
  }

  function beginEditAnnouncement(a: PortalAnnouncementAdmin) {
    // Every ann* input is a controlled component seeded from useState("")
    // - it must never receive undefined here, even though the TS type
    // promises these fields are always strings. That promise is only a
    // compile-time contract, not a runtime guarantee about what the API
    // actually returns (e.g. an older row from before a field existed),
    // so every field is defensively coalesced, matching the pattern
    // start_date/end_date already used.
    cleanupStagedUpload(annStagedImageUrl);
    cleanupStagedUpload(annStagedAttachmentUrl);
    setAnnEditingId(a.id);
    setAnnTitle(a.title ?? "");
    setAnnSubtitle(a.subtitle ?? "");
    setAnnCtaLabel(a.cta_label ?? "");
    setAnnCtaUrl(a.cta_url ?? "");
    setAnnImageUrl(a.image_url ?? "");
    setAnnAltText(a.alt_text ?? "");
    setAnnArea(a.display_area ?? "News");
    setAnnSortOrder(a.sort_order ?? 0);
    setAnnStartDate(a.start_date ?? "");
    setAnnEndDate(a.end_date ?? "");
    setAnnAttachmentUrl(a.attachment_url ?? "");
    setAnnAttachmentName(a.attachment_name ?? "");
    setAnnAttachmentMime(a.attachment_mime ?? "");
    // Loaded from a persisted row - not staged this session.
    setAnnStagedImageUrl(null);
    setAnnStagedAttachmentUrl(null);
  }

  function toggleUserExpand(userId: string) {
    if (expandedUserId === userId) {
      setExpandedUserId(null);
      setUserDetail(null);
      return;
    }
    setExpandedUserId(userId);
    setUserDetail(null);
    setUserDetailLoading(true);
    reloadUserDetail(userId);
  }

  function reloadUserDetail(userId: string) {
    setUserDetailLoading(true);
    api
      .getAdminUserDetail(headers, userId)
      .then(setUserDetail)
      .catch((err) => setActionError(err instanceof ApiError ? err.message : "Could not load user detail"))
      .finally(() => setUserDetailLoading(false));
  }

  /** Runs a derived-access admin action, then refreshes the open user detail. */
  async function runDerivedAction(userId: string, action: () => Promise<unknown>) {
    setActionError(null);
    try {
      await action();
      reloadUserDetail(userId);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Action failed");
    }
  }

  function runSync() {
    setActionError(null);
    setSyncRunning(true);
    setLastSyncResult(null);
    api
      .triggerSync(headers, syncDryRun)
      .then((result) => {
        setLastSyncResult(result);
        refresh();
      })
      .catch((err) => setActionError(err instanceof ApiError ? err.message : "Sync failed"))
      .finally(() => setSyncRunning(false));
  }

  /*
   * Any change to what the Users list is filtered by returns to page 1 -
   * otherwise a search typed while on page 3 would show page 3 of the new
   * (usually much shorter) result set, which reads as "no results".
   * Every future Users filter must be added to this dependency list.
   */
  useEffect(() => {
    setUserPage(1);
  }, [userSearch, usersSubView]);

  const filteredUsers = userSearch.trim()
    ? users.filter((u) => `${u.email} ${u.display_name}`.toLowerCase().includes(userSearch.trim().toLowerCase()))
    : users;

  /*
   * Client-side pagination over the already-fetched GET /admin/users
   * response, matching the Data Explorer's own 25-row page size.
   *
   * Deliberately NOT server-side: /admin/users returns the portal's full
   * user list in one payload that this page already needs in memory for
   * several other things on the same screen (the Relationships and
   * Impersonation pickers, the By Role view, and activeAdminCount's
   * last-admin guard all read `users`, not a page of it). Paginating on
   * the server would mean either fetching the list twice or breaking
   * those consumers, in exchange for nothing at the real list size.
   */
  const totalUserPages = Math.max(1, Math.ceil(filteredUsers.length / USERS_PAGE_SIZE));
  // Clamp rather than store a corrected page: if the list shrinks under
  // the current page (a filter narrowing, a user deactivated elsewhere),
  // this renders the last valid page immediately instead of one blank
  // frame followed by a state-update re-render.
  const usersPage = Math.min(userPage, totalUserPages);
  const pagedUsers = filteredUsers.slice((usersPage - 1) * USERS_PAGE_SIZE, usersPage * USERS_PAGE_SIZE);

  const teamScopedRelationships = relationships.filter(
    (r) => r.assignment_type === "CLIENT_MANAGER" && r.manager_scope === "TEAM_SCOPED" && r.status === "ACTIVE"
  );

  // Full-page skeleton ONLY for the very first load. Once `loadedOnce`,
  // every refetch is silent and the real page stays on screen (a thin
  // progress bar shows for `refreshing`) - a mutation never blanks the
  // Management console again.
  if (authLoading || (loading && !loadedOnce)) {
    return <AdminSkeleton />;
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
  const versionMismatch =
    versionInfo && buildInfo.gitSha && versionInfo.git_sha
      ? !shaMatches(buildInfo.gitSha, versionInfo.git_sha) ||
        (Boolean(buildInfo.appVersion) && buildInfo.appVersion !== versionInfo.version)
      : false;
  const commitParityLabel = !versionInfo
    ? "API version unknown"
    : !buildInfo.gitSha || !versionInfo.git_sha
      ? "Commit metadata incomplete"
      : versionMismatch
        ? "Frontend / API mismatch"
        : "Frontend & API in sync";

  // Retry after a section error: a silent, non-blanking refetch (the page
  // frame and every other section stay put).
  const retryAll = () => refresh({ silent: true });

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
        role="tablist"
        aria-label="Admin categories"
        className="sticky -mx-4 mt-4 border-b bg-[var(--dt-surface-50)] px-4 py-2 sm:-mx-6 sm:px-6"
        style={{
          top: "var(--dt-header-height)",
          zIndex: "var(--dt-z-nav)",
          borderColor: "var(--dt-border-base)",
        }}
      >
        <div className="admin-nav-grid">
          {ADMIN_CATEGORIES.filter((c) => permittedCategories.includes(c.id)).map((c, index) => {
            const active = activeCategory === c.id;
            const Icon = ADMIN_CATEGORY_ICONS[c.id];
            const shortLabel = "shortLabel" in c ? c.shortLabel : c.label;
            const badgeCount: number | string | null =
              c.id === "team"
                ? pendingPreassignmentCount
                : c.id === "impersonation" && activeViewAsSession
                  ? "LIVE"
                  : null;
            return (
              <button
                key={c.id}
                type="button"
                id={`admin-tab-${c.id}`}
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
      </div>

      <p className="mt-3 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        {ADMIN_CATEGORIES.find((c) => c.id === activeCategory)?.description}
      </p>

      <div className="mt-4 space-y-10">
        {actionError && (
          <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-800">{actionError}</div>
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

          {/* Operational alerts band - server-composed and permission-scoped
              (GET /admin/overview-summary): every alert here is one the
              signed-in operator can act on. Only rendered when there is
              something to show. */}
          {overviewSummary && overviewSummary.alerts.length > 0 && (
            <ul className="mt-3 flex flex-col gap-2" aria-label="Operational alerts">
              {overviewSummary.alerts.map((a) => {
                const tone =
                  a.level === "danger"
                    ? { border: "var(--dt-brand-red, #bf1e2e)", bg: "#fef2f2", fg: "#991b1b" }
                    : a.level === "warn"
                      ? { border: "#f59e0b", bg: "#fffbeb", fg: "#92400e" }
                      : { border: "var(--dt-border-base)", bg: "var(--dt-surface-50)", fg: "var(--dt-text-secondary)" };
                const target = a.cta_category as AdminCategoryId | null;
                const canGoThere = target != null && permittedCategories.includes(target);
                return (
                  <li
                    key={a.code}
                    role={a.level === "danger" ? "alert" : "status"}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2 text-sm"
                    style={{ borderColor: tone.border, background: tone.bg, color: tone.fg }}
                  >
                    <span>{a.message}</span>
                    {canGoThere && (
                      <button
                        type="button"
                        onClick={() => setActiveCategory(target)}
                        className="rounded-full border px-2.5 py-0.5 text-xs font-medium"
                        style={{ borderColor: tone.border, color: tone.fg }}
                      >
                        Open →
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}

          {/* Compact status strip: environment / version / commit parity /
              last sync / derived-access. Neutral chrome, no accent theme. */}
          <dl
            className="mt-3 flex flex-wrap items-stretch gap-x-6 gap-y-2 rounded-lg border px-4 py-3 text-sm"
            style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}
          >
            <div>
              <dt className="text-xs uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>Environment</dt>
              <dd className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {(versionInfo?.environment || buildInfo.environment || "—").toUpperCase()}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>Version</dt>
              <dd className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {versionInfo?.version ? `v${versionInfo.version}` : buildInfo.appVersion ? `v${buildInfo.appVersion}` : "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>Deployment</dt>
              <dd className="font-medium" style={{ color: versionMismatch ? "var(--dt-danger, #b45309)" : "var(--dt-text-primary)" }}>
                {commitParityLabel}
                {versionInfo?.git_sha ? ` · ${versionInfo.git_sha.slice(0, 7)}` : ""}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>Migration</dt>
              <dd className="font-mono text-xs" style={{ color: "var(--dt-text-secondary)" }}>
                {versionInfo?.migration ?? "—"}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>Last sync</dt>
              <dd className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {partialErrors.syncRuns
                  ? "Unavailable"
                  : syncRuns.find((r) => r.status === "SUCCESS")
                    ? formatTimestamp(syncRuns.find((r) => r.status === "SUCCESS")!.completed_at)
                    : syncRuns[0]
                      ? `${friendlyStatus(syncRuns[0].status)} (${friendlyMode(syncRuns[0].mode)})`
                      : "No runs yet"}
              </dd>
            </div>
            <div>
              <dt className="text-xs uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>Derived access</dt>
              <dd className="font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {derivedStatusOverview?.display_state ?? "Open Access & Relationships to load"}
              </dd>
            </div>
          </dl>

          {versionMismatch && (
            <div
              role="alert"
              className="mt-3 rounded-lg border px-4 py-3 text-sm"
              style={{ borderColor: "#f59e0b", background: "#fffbeb", color: "#92400e" }}
            >
              <strong>Deployment mismatch.</strong> The loaded frontend and the API report different builds
              {" "}(frontend {buildInfo.appVersion ? `v${buildInfo.appVersion} · ` : ""}
              {buildInfo.gitSha ? buildInfo.gitSha.slice(0, 7) : "?"} vs API v{versionInfo?.version} ·{" "}
              {versionInfo?.git_sha ? versionInfo.git_sha.slice(0, 7) : "?"}). A hard refresh usually resolves a
              stale frontend; if it persists, a deployment did not complete.
            </div>
          )}

          {/* Quick links to the sections an admin most often needs next. */}
          <div className="mt-3 flex flex-wrap gap-2">
            {[
              { label: "Manage Access", cat: "access" as AdminCategoryId },
              { label: "Team Assignments", cat: "team" as AdminCategoryId },
              { label: "Data Synchronization", cat: "sync" as AdminCategoryId },
              { label: "Audit Log", cat: "audit" as AdminCategoryId },
            ].map((q) => (
              <button
                key={q.cat}
                type="button"
                onClick={() => setActiveCategory(q.cat)}
                className="rounded-full border px-3 py-1 text-xs font-medium transition-colors hover:bg-(--dt-surface-50)"
                style={{ borderColor: "var(--dt-border-base)", color: "var(--dt-text-secondary)" }}
              >
                {q.label} →
              </button>
            ))}
          </div>

          <div className="admin-metric-grid mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="dt-card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Signed in as
              </p>
              <p className="mt-1 font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {me?.display_name || me?.email}
              </p>
              <p className="text-xs" style={{ color: "var(--dt-text-muted)" }}>
                Portal Admin
              </p>
            </div>
            <button
              type="button"
              onClick={() => setActiveCategory("sync")}
              className="dt-card p-4 text-left"
            >
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Last sync
              </p>
              <p className="mt-1 font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {syncRuns[0] ? `${syncRuns[0].status} (${syncRuns[0].mode})` : "No sync runs yet"}
              </p>
              <p className="text-xs underline" style={{ color: "var(--dt-text-muted)" }}>
                View Data Synchronization →
              </p>
            </button>
            <button
              type="button"
              onClick={() => setActiveCategory("team")}
              className="dt-card p-4 text-left"
            >
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Pending preassignments
              </p>
              <p className="mt-1 font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {preassignments.filter((p) => p.status === "PENDING").length}
              </p>
              <p className="text-xs underline" style={{ color: "var(--dt-text-muted)" }}>
                View Team Assignments →
              </p>
            </button>
          </div>

          {/* Real, authorized aggregate counts - every number below is
              derived from data this admin already fetched via its own
              authorized endpoint (users/clients/employees/relationships/
              audit) elsewhere on this page, never fabricated/hardcoded
              and never computed from anything the admin isn't already
              authorized to see in full. */}
          <div className="admin-metric-grid mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
            <button type="button" onClick={() => setActiveCategory("access")} className="dt-card p-4 text-left">
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Active users
              </p>
              <p className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                {users.filter((u) => u.is_active).length}
              </p>
            </button>
            <div className="dt-card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Active clients
              </p>
              <p className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                {clients.filter((c) => c.is_active).length}
              </p>
            </div>
            <div className="dt-card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Active employees
              </p>
              <p className="mt-1 text-xl font-semibold" style={{ color: "var(--dt-text-primary)" }}>
                {employees.filter((e) => e.status === "Active").length}
              </p>
            </div>
            <button type="button" onClick={() => setActiveCategory("impersonation")} className="dt-card p-4 text-left">
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                View-As session
              </p>
              <p className="mt-1 font-medium" style={{ color: "var(--dt-text-primary)" }}>
                {activeViewAsSession ? `Active — ${activeViewAsSession.target_email}` : "None active"}
              </p>
            </button>
          </div>

          <div className="mt-3 grid grid-cols-1 gap-3 lg:grid-cols-2">
            <div className="dt-card p-4">
              <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                Active relationships by role
              </p>
              {partialErrors.relationships ? (
                <WidgetError message={partialErrors.relationships} onRetry={retryAll} />
              ) : (() => {
                // Always show the five known roles so a zero reads as a
                // real "0", not a missing row / empty panel.
                const active = relationships.filter((r) => r.status === "ACTIVE");
                const counts: Record<string, number> = {
                  "Client Users": 0,
                  "Client Managers": 0,
                  "Diji CS": 0,
                  "Business Partners": 0,
                };
                for (const r of active) {
                  if (r.assignment_type === "CLIENT_MANAGER") counts["Client Managers"] += 1;
                  else if (r.assignment_type === "DIJI_CS") counts["Diji CS"] += 1;
                  else if (r.assignment_type === "CLIENT_USER") counts["Client Users"] += 1;
                  else if (r.assignment_type === "BUSINESS_PARTNER") counts["Business Partners"] += 1;
                  else counts[r.assignment_type] = (counts[r.assignment_type] ?? 0) + 1;
                }
                const managerScoped = active.filter(
                  (r) => r.assignment_type === "CLIENT_MANAGER" && r.manager_scope === "TEAM_SCOPED"
                ).length;
                const managerWide = counts["Client Managers"] - managerScoped;
                return (
                  <ul className="mt-2 space-y-1.5 text-sm">
                    {Object.entries(counts).map(([label, count]) => (
                      <li key={label} className="flex items-center justify-between">
                        <span style={{ color: "var(--dt-text-secondary)" }}>
                          {label}
                          {label === "Client Managers" && count > 0 && (
                            <span style={{ color: "var(--dt-text-muted)" }}>
                              {" "}({managerWide} client-wide · {managerScoped} team-scoped)
                            </span>
                          )}
                        </span>
                        <span className="font-semibold" style={{ color: "var(--dt-text-primary)" }}>{count}</span>
                      </li>
                    ))}
                  </ul>
                );
              })()}
            </div>

            <div className="dt-card p-4">
              <div className="flex items-center justify-between">
                <p className="text-xs font-semibold uppercase tracking-wide" style={{ color: "var(--dt-text-muted)" }}>
                  Recent admin activity
                </p>
                <button
                  type="button"
                  onClick={() => setActiveCategory("audit")}
                  className="text-xs underline"
                  style={{ color: "var(--dt-text-muted)" }}
                >
                  Full Audit Log →
                </button>
              </div>
              {partialErrors.auditEvents ? (
                <WidgetError message={partialErrors.auditEvents} onRetry={retryAll} />
              ) : auditEvents.length === 0 ? (
                <p className="mt-2 text-sm" style={{ color: "var(--dt-text-muted)" }}>
                  No audit events yet.
                </p>
              ) : (
                <ul className="mt-2 divide-y text-sm" style={{ borderColor: "var(--dt-border-base)" }}>
                  {auditEvents.slice(0, 6).map((event) => {
                    const roleKey = auditRoleKey(event);
                    return (
                    <li key={event.id} className="flex items-start justify-between gap-3 py-1.5">
                      <span className="min-w-0">
                        <span className="block font-medium" style={{ color: "var(--dt-text-primary)" }}>
                          {event.action_label}
                          {roleKey ? `: ${roleLabel(roleKey)}` : ""}
                        </span>
                        <span className="block text-xs" style={{ color: "var(--dt-text-muted)" }}>
                          {event.target_label ? `${event.target_label} · ` : ""}by {event.actor_label}
                        </span>
                      </span>
                      <span
                        className="shrink-0 whitespace-nowrap text-xs"
                        style={{ color: "var(--dt-text-muted)" }}
                      >
                        {formatTimestamp(event.created_at)}
                      </span>
                    </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>
        </section>

        {/* ---------------- Users ---------------- */}
        <section
          id="admin-users"
          hidden={activeCategory !== SECTION_CATEGORY["admin-users"]}
          role="tabpanel"
          aria-labelledby="admin-tab-access"
        >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Users
        </h2>
        {canManageFunctionRoles && (
          <p className="mt-1 text-xs" style={{ color: "var(--dt-text-muted)" }}>
            Each user&rsquo;s function roles are shown in the Assigned roles column. Use{" "}
            <span className="font-medium">Manage roles</span> to grant or revoke them; every change is audited.
          </p>
        )}

        <div role="tablist" aria-label="Users view" className="mt-3 inline-flex gap-1 rounded-md border p-0.5" style={{ borderColor: "var(--dt-border-base)" }}>
          {(
            [
              ["byUser", "By User"],
              ["byRole", "By Role"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={usersSubView === key}
              onClick={() => setUsersSubView(key)}
              className="rounded px-3 py-1 text-sm font-medium"
              style={
                usersSubView === key
                  ? {
                      background: "var(--dt-pill-active-bg)",
                      borderColor: "var(--dt-pill-active-border)",
                      color: "var(--dt-pill-active-text)",
                    }
                  : { color: "var(--dt-text-secondary)" }
              }
            >
              {label}
            </button>
          ))}
        </div>

        <div hidden={usersSubView !== "byUser"}>
        <input
          type="search"
          value={userSearch}
          onChange={(e) => setUserSearch(e.target.value)}
          placeholder="Search by email or name…"
          aria-label="Search users"
          className="mt-3 w-72 dt-control"
        />

        <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {filteredUsers.length} user{filteredUsers.length === 1 ? "" : "s"}
          {userSearch.trim() ? ` matching “${userSearch.trim()}”` : ""}
          {totalUserPages > 1 ? ` · page ${usersPage} of ${totalUserPages}` : ""}
        </p>

        <div className="mt-3 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
          <table className="w-full text-left text-sm">
            <thead style={{ background: "var(--dt-surface-50)" }}>
              <tr>
                {/* The avatar column is decorative (each avatar is
                    aria-hidden and the email sits in the next cell), so its
                    header is an empty, screen-reader-skippable cell. */}
                {["", "Email", "Name", "Assigned roles", "Active", ""].map((h, i) => (
                  <th key={h || `blank-${i}`} className="px-4 py-2 whitespace-nowrap">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {filteredUsers.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-4 text-center text-slate-500">
                    No users match.
                  </td>
                </tr>
              ) : (
                pagedUsers.map((u) => (
                  <Fragment key={u.id}>
                    <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                      <td className="py-2 pl-4 pr-0">
                        {/*
                         * Initials avatar, tinted deterministically from the
                         * brand palette by email. `avatarUrl` is the seam for
                         * a real photo source later: when it is present the
                         * Avatar renders the image and falls back to these
                         * same initials if it fails to load. See the Users
                         * section note in docs/ENVIRONMENT_RELEASES.md - real
                         * Microsoft 365 photos for OTHER users are a backend
                         * feature (Graph app-only credentials, caching, its
                         * own security review) and are deliberately not part
                         * of this change.
                         */}
                        <Avatar
                          name={u.display_name || u.email}
                          colorKey={u.email}
                          photoUrl={u.avatarUrl ?? null}
                          size="sm"
                        />
                      </td>
                      <td className="px-4 py-2">
                        <button type="button" onClick={() => toggleUserExpand(u.id)} className="underline">
                          {u.email}
                        </button>
                      </td>
                      <td className="px-4 py-2">{u.display_name || "—"}</td>
                      <td className="px-4 py-2">
                        <RoleBadges roles={u.roles ?? []} />
                        {u.is_protected && (
                          <span
                            className="ml-2 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium"
                            style={{ background: "var(--dt-surface-100)", color: "var(--dt-text-muted)" }}
                            title="Protected Portal Administrator — cannot be demoted, deactivated or deleted"
                          >
                            <span aria-hidden="true">🔒</span> Protected Portal Administrator
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-2">{u.is_active ? "Active" : "Deactivated"}</td>
                      <td className="px-4 py-2">
                        <div className="flex flex-wrap items-center gap-2">
                          {u.is_protected ? (
                            <span className="text-xs text-slate-400">Access protected</span>
                          ) : (
                            <>
                              {canManageFunctionRoles && (
                                <button
                                  type="button"
                                  aria-expanded={editingRolesUserId === u.id}
                                  onClick={() =>
                                    setEditingRolesUserId((cur) => (cur === u.id ? null : u.id))
                                  }
                                  className={rowPrimaryBtnCls}
                                >
                                  {editingRolesUserId === u.id ? "Close roles" : "Manage roles"}
                                </button>
                              )}
                              <button
                                type="button"
                                onClick={() =>
                                  confirmedAction(
                                    u.is_active
                                      ? `Deactivate ${u.email}? They will immediately lose the ability to sign in.`
                                      : `Reactivate ${u.email}?`,
                                    () => api.patchUserActive(headers, u.id, !u.is_active)
                                  )
                                }
                                className={u.is_active ? destructiveOutlineBtnCls : neutralOutlineBtnCls}
                              >
                                {u.is_active ? "Deactivate" : "Activate"}
                              </button>
                            </>
                          )}
                        </div>
                      </td>
                    </tr>
                    {editingRolesUserId === u.id && canManageFunctionRoles && !u.is_protected && (
                      <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                        <td colSpan={6} className="px-4 py-3" style={{ background: "var(--dt-surface-50)" }}>
                          <UserRoleEditor
                            user={u}
                            allUsers={users}
                            currentUserId={me?.user_id}
                            headers={headers}
                            onClose={() => setEditingRolesUserId(null)}
                            onChanged={refresh}
                          />
                        </td>
                      </tr>
                    )}
                    {expandedUserId === u.id && (
                      <tr className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                        <td colSpan={6} className="px-4 py-3" style={{ background: "var(--dt-surface-50)" }}>
                          {userDetailLoading && <div className="text-sm text-slate-500">Loading…</div>}
                          {userDetail && userDetail.id === u.id && (
                            <div className="space-y-2 text-sm">
                              <div>
                                <span className="text-slate-500">Entra object id: </span>
                                <span className="font-mono text-xs">{userDetail.entra_object_id}</span>
                              </div>
                              <div>
                                <span className="text-slate-500">Client relationships: </span>
                                {userDetail.relationships.length === 0 ? (
                                  "None"
                                ) : (
                                  <ul className="mt-1 list-inside list-disc">
                                    {userDetail.relationships.map((r) => (
                                      <li key={r.id} className="flex flex-wrap items-center gap-1.5">
                                        {r.client_name} — {r.assignment_type}
                                        {r.manager_scope ? ` (${r.manager_scope})` : ""} —{" "}
                                        {r.status === "REVOKED" && r.revoked_at
                                          ? `REVOKED ${new Date(r.revoked_at).toLocaleDateString()}`
                                          : r.status}
                                        <SourceBadge source={r.source} />
                                      </li>
                                    ))}
                                  </ul>
                                )}
                              </div>

                              {/* Derived access (auto Business Partner / Client Manager) */}
                              <div>
                                <div className="flex items-center gap-2">
                                  <span className="text-slate-500">Derived access (BambooHR): </span>
                                  <button
                                    type="button"
                                    className="rounded border px-2 py-0.5 text-xs underline"
                                    style={{ borderColor: "var(--dt-border-base)" }}
                                    onClick={() =>
                                      runDerivedAction(userDetail.id, () =>
                                        api.reconcileUserDerivedAccess(headers, userDetail.id)
                                      )
                                    }
                                  >
                                    Reconcile now
                                  </button>
                                </div>
                                {userDetail.derived_grants.length === 0 ? (
                                  <span className="text-slate-500">None</span>
                                ) : (
                                  <ul className="mt-1 list-inside list-disc">
                                    {userDetail.derived_grants.map((g) => {
                                      const label =
                                        g.kind === "BUSINESS_PARTNER"
                                          ? `Business Partner → ${g.employee_display_name ?? "employee"}`
                                          : `Client Manager → ${g.client_name ?? "client"} (${
                                              g.manager_scope ?? "TEAM_SCOPED"
                                            })`;
                                      const activeSuppression = userDetail.suppressions.find(
                                        (s) => s.suppression_key === g.source_key && s.is_active
                                      );
                                      return (
                                        <li key={g.id} className="flex flex-wrap items-center gap-1.5">
                                          {label} — {g.status}
                                          {g.applied ? (
                                            <span className="text-xs font-medium" style={{ color: "var(--dt-success, #15803d)" }}>
                                              applied
                                            </span>
                                          ) : (
                                            <span className="text-xs text-amber-600">
                                              not applied{g.not_applied_reason ? `: ${g.not_applied_reason}` : ""}
                                            </span>
                                          )}
                                          <span className="text-xs text-slate-400">
                                            verified {new Date(g.last_verified_at).toLocaleDateString()}
                                          </span>
                                          {activeSuppression ? (
                                            <button
                                              type="button"
                                              className="rounded border px-2 py-0.5 text-xs underline"
                                              style={{ borderColor: "var(--dt-border-base)" }}
                                              onClick={() =>
                                                runDerivedAction(userDetail.id, () =>
                                                  api.liftDerivedAccessSuppression(headers, activeSuppression.id)
                                                )
                                              }
                                            >
                                              Lift suppression
                                            </button>
                                          ) : (
                                            <button
                                              type="button"
                                              className="rounded border px-2 py-0.5 text-xs underline"
                                              style={{ borderColor: "var(--dt-border-base)" }}
                                              onClick={() => {
                                                const reason = window.prompt(
                                                  "Reason for suppressing this derived access (required):"
                                                );
                                                if (!reason || !reason.trim()) return;
                                                runDerivedAction(userDetail.id, () =>
                                                  api.suppressDerivedAccess(headers, {
                                                    source_key: g.source_key,
                                                    reason: reason.trim(),
                                                  })
                                                );
                                              }}
                                            >
                                              Suppress
                                            </button>
                                          )}
                                        </li>
                                      );
                                    })}
                                  </ul>
                                )}
                              </div>
                            </div>
                          )}
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))
              )}
            </tbody>
          </table>
        </div>

        {/* Shared pager (same component as Assigned Team, Leave, the Data
            Explorer and Audit history); it renders nothing at one page. */}
        <div className="mt-3">
          <Pagination page={usersPage} totalPages={totalUserPages} onChange={setUserPage} />
        </div>
        </div>

        {usersSubView === "byRole" && (
          <ByRoleView users={users} canManage={canManageFunctionRoles} onManageAccess={manageRolesFor} />
        )}

        <EffectiveAccessPanel headers={headers} users={users} canManage={canManageFunctionRoles} />
      </section>

      {/* ---------------- Relationships ---------------- */}
      <section
        id="admin-relationships"
        hidden={activeCategory !== SECTION_CATEGORY["admin-relationships"]}
        role="tabpanel"
        aria-labelledby="admin-tab-access"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Relationships (Client User / Client Manager / Diji CS)
        </h2>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!grantUserId || !grantClientId) return;
            runAction(
              () =>
                api.grantRelationship(headers, {
                  user_id: grantUserId,
                  client_id: grantClientId,
                  assignment_type: grantType,
                  manager_scope: grantType === "CLIENT_MANAGER" ? grantManagerScope : null,
                }),
              MUTATION_KEYS.relationships,
            );
          }}
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="User">
            <Combobox
              label="Grant relationship: user"
              value={grantUserId}
              onChange={setGrantUserId}
              options={[{ value: "", label: "Select…" }, ...userPickerOptions(users)]}
              placeholder="Select…"
              menuWidth={320}
            />
          </Field>
          <Field label="Client">
            <Combobox
              label="Grant relationship: client"
              value={grantClientId}
              onChange={setGrantClientId}
              options={[{ value: "", label: "Select…" }, ...clients.map((c) => ({ value: c.id, label: c.name }))]}
              placeholder="Select…"
            />
          </Field>
          <Field label="Type">
            <select value={grantType} onChange={(e) => setGrantType(e.target.value)} className={selectCls}>
              {ASSIGNMENT_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
          </Field>
          {grantType === "CLIENT_MANAGER" && (
            <Field label="Manager scope">
              <select value={grantManagerScope} onChange={(e) => setGrantManagerScope(e.target.value)} className={selectCls}>
                {MANAGER_SCOPES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <button type="submit" disabled={!grantUserId || !grantClientId} className={primaryBtnCls}>
            Grant
          </button>
        </form>

        <Table
          headers={["User", "Client", "Type", "Scope", "Source", "Status", ""]}
          rows={relationships.map((r) => [
            r.user_email,
            r.client_name,
            r.assignment_type,
            r.manager_scope ?? "—",
            <SourceBadge key="source" source={r.source} />,
            r.status === "REVOKED" && r.revoked_at
              ? `REVOKED ${new Date(r.revoked_at).toLocaleDateString()}`
              : r.status,
            r.status === "ACTIVE" ? (
              <button
                key="revoke"
                type="button"
                onClick={() =>
                  confirmedAction(
                    `Revoke ${r.user_email}'s ${r.assignment_type} relationship with ${r.client_name}?`,
                    () => api.revokeRelationship(headers, r.id),
                    MUTATION_KEYS.relationships,
                  )
                }
                className="text-red-700 underline"
              >
                Revoke
              </button>
            ) : null,
          ])}
          emptyMessage="No relationships yet."
        />
      </section>

      {/* ---------------- Derived Access Control Centre ---------------- */}
      <section
        id="admin-derived-access"
        hidden={activeCategory !== SECTION_CATEGORY["admin-derived-access"]}
        role="tabpanel"
        aria-labelledby="admin-tab-access"
      >
        <DerivedAccessSection
          headers={headers}
          active={activeCategory === SECTION_CATEGORY["admin-derived-access"]}
          onStatusChange={setDerivedStatusOverview}
        />
      </section>

      {/* ---------------- Team members (TEAM_SCOPED managers) ---------------- */}
      <section
        id="admin-team"
        hidden={activeCategory !== SECTION_CATEGORY["admin-team"]}
        role="tabpanel"
        aria-labelledby="admin-tab-team"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Team-member assignment (team-scoped managers)
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Adding a member outside the manager&apos;s own client is rejected server-side (same-client validation).
        </p>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!teamAssignmentId || !teamEmployeeId) return;
            runAction(
              () => api.addTeamMember(headers, teamAssignmentId, teamEmployeeId),
              MUTATION_KEYS.team,
            );
          }}
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="Team-scoped manager relationship">
            <Combobox
              label="Team assignment: team-scoped manager relationship"
              value={teamAssignmentId}
              onChange={setTeamAssignmentId}
              options={[
                { value: "", label: "Select…" },
                ...teamScopedRelationships.map((r) => {
                  const managerName = users.find((u) => u.id === r.user_id)?.display_name;
                  const hasName = Boolean(managerName && managerName.trim() && managerName !== r.user_email);
                  return {
                    value: r.id,
                    label: hasName ? `${managerName} — ${r.client_name}` : `${r.user_email} — ${r.client_name}`,
                    sublabel: hasName ? r.user_email : undefined,
                    searchText: `${managerName ?? ""} ${r.user_email} ${r.client_name}`,
                  };
                }),
              ]}
              placeholder="Select…"
              menuWidth={320}
            />
          </Field>
          <Field label="Employee">
            <Combobox
              label="Team assignment: employee"
              value={teamEmployeeId}
              onChange={setTeamEmployeeId}
              options={[
                { value: "", label: "Select…" },
                ...employees.map((emp) => ({
                  value: emp.id,
                  label: emp.display_name,
                  sublabel: emp.client_name ?? "No client",
                  // raw legal + preferred names too, so a person shown by
                  // their Preferred Name is still findable by legal name.
                  searchText: `${emp.display_name} ${emp.first_name} ${emp.last_name} ${emp.preferred_name} ${emp.employee_number} ${emp.client_name ?? ""}`,
                })),
              ]}
              placeholder="Select…"
              menuWidth={320}
            />
          </Field>
          <button type="submit" disabled={!teamAssignmentId || !teamEmployeeId} className={primaryBtnCls}>
            Add to team
          </button>
        </form>
      </section>

      {/* ---------------- Portal preassignments ---------------- */}
      <section
        id="admin-preassignments"
        hidden={activeCategory !== SECTION_CATEGORY["admin-preassignments"]}
        role="tabpanel"
        aria-labelledby="admin-tab-team"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Portal preassignments
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Approved access intent for a person who hasn&apos;t signed in yet — activated automatically on their first Entra login.
        </p>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (!preEmail) return;
            runAction(() =>
              api.createPreassignment(headers, {
                email: preEmail,
                intended_role: preRole,
                client_id_hint: preClientId || null,
              })
            ).then(() => setPreEmail(""));
          }}
          className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          <Field label="Email">
            <input
              type="email"
              value={preEmail}
              onChange={(e) => setPreEmail(e.target.value)}
              // Wide enough to show a real work address without truncating
              // mid-domain; matches the Combobox's own sm:w-56 sibling.
              className="w-full dt-control sm:w-72"
              placeholder="new.hire@example.com"
            />
          </Field>
          <Field label="Intended role">
            <select value={preRole} onChange={(e) => setPreRole(e.target.value)} className={selectCls}>
              {PREASSIGNMENT_ROLES.map((r) => (
                <option key={r} value={r}>
                  {r}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Client hint (optional)">
            <Combobox
              label="Preassignment: client hint"
              value={preClientId}
              onChange={setPreClientId}
              options={[{ value: "", label: "None" }, ...clients.map((c) => ({ value: c.id, label: c.name }))]}
              placeholder="None"
            />
          </Field>
          <button type="submit" disabled={!preEmail} className={primaryBtnCls}>
            Create
          </button>
        </form>

        <Table
          headers={["Email", "Intended role", "Status", ""]}
          rows={preassignments.map((p) => [
            p.email,
            p.intended_role,
            p.status,
            p.status === "PENDING" ? (
              <div key="actions" className="flex gap-2">
                <button
                  type="button"
                  onClick={() =>
                    runAction(
                      () => api.patchPreassignment(headers, p.id, "APPROVED"),
                      MUTATION_KEYS.preassignments,
                    )
                  }
                  className="text-emerald-700 underline"
                >
                  Approve
                </button>
                <button
                  type="button"
                  onClick={() =>
                    confirmedAction(`Reject the preassignment for ${p.email}?`, () =>
                      api.patchPreassignment(headers, p.id, "REJECTED")
                    )
                  }
                  className="text-red-700 underline"
                >
                  Reject
                </button>
              </div>
            ) : null,
          ])}
          emptyMessage="No preassignments yet."
        />
      </section>

      {/* ---------------- Announcements ---------------- */}
      <section
        id="admin-announcements"
        hidden={activeCategory !== SECTION_CATEGORY["admin-announcements"]}
        role="tabpanel"
        aria-labelledby="admin-tab-content"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Dashboard content management
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Manage the hero carousel and news feed shown on the Dashboard. Scheduling uses start/end date; a live
          preview of how each card renders is shown below the table.
        </p>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (isRichTextEmpty(annTitle)) return;
            const body = {
              title: annTitle,
              subtitle: annSubtitle,
              cta_label: annCtaLabel,
              cta_url: annCtaUrl,
              image_url: annImageUrl,
              alt_text: annAltText,
              attachment_url: annAttachmentUrl,
              attachment_name: annAttachmentName,
              attachment_mime: annAttachmentMime,
              display_area: annArea,
              sort_order: annSortOrder,
              start_date: annStartDate || null,
              end_date: annEndDate || null,
            };
            const action = annEditingId
              ? () => api.updateAnnouncement(headers, annEditingId, body)
              : () => api.createAnnouncement(headers, { ...body, is_active: true });
            // A successful save means any staged upload is now persisted -
            // clear the form WITHOUT cleaning up staged files (that would
            // delete the file the announcement now references). A failed
            // save leaves the staged file and the form exactly as-is so
            // the admin can fix the error and retry.
            runAction(action).then(() => clearAnnouncementFormFields());
          }}
          data-testid="announcement-form"
          /*
           * Grouped into labelled rows rather than one long `flex-wrap`
           * line. Previously every field - two rich-text editors, six
           * inputs, a select, two uploads and the submit - shared a single
           * wrapping row, so the layout re-flowed arbitrarily with the
           * viewport and related fields (CTA label/URL, image/alt text,
           * the four scheduling controls) could land in different rows.
           * Each group below is its own grid; all still collapse to a
           * single column on mobile.
           */
          className="mt-3 space-y-4 rounded-lg border p-4"
          style={{ borderColor: "var(--dt-border-base)" }}
        >
          {/* (a) Headline pair - equal height, Title given the slightly
              wider track. Both keep their full rich-text toolbars. */}
          <div className="grid gap-3 sm:grid-cols-[1.1fr_1fr]">
            <div className="min-w-0">
              <label className="dt-control-label">Title</label>
              <RichTextEditor
                value={annTitle}
                onChange={setAnnTitle}
                ariaLabel="Announcement title"
                minHeight="4rem"
                placeholder="Announcement title — emoji welcome 🎉"
              />
            </div>
            <div className="min-w-0">
              <label className="dt-control-label">Subtitle</label>
              <RichTextEditor
                value={annSubtitle}
                onChange={setAnnSubtitle}
                ariaLabel="Announcement subtitle"
                minHeight="4rem"
                placeholder="Optional supporting text"
              />
            </div>
          </div>

          {/* (b) Call to action - the URL needs far more room than its label. */}
          <div className="grid gap-3 sm:grid-cols-[1fr_2fr]">
            <Field label="CTA label" className="min-w-0">
              <input
                value={annCtaLabel}
                onChange={(e) => setAnnCtaLabel(e.target.value)}
                className="w-full dt-control"
              />
            </Field>
            <Field label="CTA URL" className="min-w-0">
              <input
                value={annCtaUrl}
                onChange={(e) => setAnnCtaUrl(e.target.value)}
                placeholder="https://…"
                className="w-full dt-control"
              />
            </Field>
          </div>

          {/* (c) Imagery - source/upload/preview beside a genuinely usable
              alt-text field (it was previously the same narrow width as a
              date picker). */}
          <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
          <Field label="Image" className="min-w-0">
            <div className="flex items-start gap-2">
              {annImageUrl && (
                <div className="flex flex-col items-center gap-1">
                  <AuthenticatedImage
                    src={annImageUrl}
                    alt="Preview"
                    className="h-12 w-12 rounded object-cover"
                  />
                  <button
                    type="button"
                    onClick={() => {
                      // Only eagerly delete if this was uploaded THIS
                      // session and never saved - an already-persisted
                      // image is left alone here; the save endpoint's
                      // own diff cleanup handles it once actually saved.
                      if (annStagedImageUrl === annImageUrl) {
                        cleanupStagedUpload(annStagedImageUrl);
                        setAnnStagedImageUrl(null);
                      }
                      setAnnImageUrl("");
                    }}
                    className="text-xs text-red-700 underline"
                  >
                    Remove
                  </button>
                </div>
              )}
              <div className="flex min-w-0 flex-1 flex-col gap-1">
                <input
                  value={annImageUrl}
                  onChange={(e) => setAnnImageUrl(e.target.value)}
                  placeholder="https://… or upload"
                  className="w-full dt-control"
                />
                <label className="cursor-pointer rounded-md border px-2 py-1 text-center text-xs font-medium" style={{ borderColor: "var(--dt-border-medium)" }}>
                  {annUploading ? "Uploading…" : "Upload image"}
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/gif,image/webp"
                    className="hidden"
                    disabled={annUploading}
                    onChange={async (e) => {
                      const file = e.target.files?.[0];
                      e.target.value = "";
                      if (!file) return;
                      setAnnUploading(true);
                      setActionError(null);
                      try {
                        const { url } = await api.uploadAnnouncementMedia(headers, file);
                        // Replacing an already-staged (not-yet-saved)
                        // upload cleans up the one it's replacing.
                        if (annStagedImageUrl) cleanupStagedUpload(annStagedImageUrl);
                        setAnnStagedImageUrl(url);
                        setAnnImageUrl(url);
                      } catch (err) {
                        setActionError(err instanceof ApiError ? err.message : "Image upload failed");
                      } finally {
                        setAnnUploading(false);
                      }
                    }}
                  />
                </label>
              </div>
            </div>
          </Field>
          <Field label="Image alt text" className="min-w-0">
            <input
              value={annAltText}
              onChange={(e) => setAnnAltText(e.target.value)}
              placeholder="Describes the image for screen readers"
              className="w-full dt-control"
            />
          </Field>
          </div>

          {/* (d) Placement and scheduling - the four fields that decide
              where and when the card appears, kept together on one row. */}
          <div className="grid gap-3 sm:grid-cols-4">
            <Field label="Area" className="min-w-0">
              <select value={annArea} onChange={(e) => setAnnArea(e.target.value)} className={`w-full ${selectCls}`}>
                <option value="Hero">Hero</option>
                <option value="News">News</option>
              </select>
            </Field>
            <Field label="Sort order" className="min-w-0">
              <input
                type="number"
                value={annSortOrder}
                onChange={(e) => setAnnSortOrder(Number(e.target.value))}
                className="w-full dt-control"
              />
            </Field>
            <Field label="Start date" className="min-w-0">
              <input
                type="date"
                value={annStartDate}
                onChange={(e) => setAnnStartDate(e.target.value)}
                className="w-full dt-control"
              />
            </Field>
            <Field label="End date" className="min-w-0">
              <input
                type="date"
                value={annEndDate}
                onChange={(e) => setAnnEndDate(e.target.value)}
                className="w-full dt-control"
              />
            </Field>
          </div>

          {/* (e) Attachment + the form's primary action, separated by a
              rule so Create/Save reads as the end of the form rather than
              as one more field in a wrapping row. */}
          <div
            className="flex flex-wrap items-end justify-between gap-3 border-t pt-4"
            style={{ borderColor: "var(--dt-border-base)" }}
          >
          <Field label="Attachment (PDF)">
            <div className="flex flex-col gap-1">
              {annAttachmentUrl && (
                <div className="flex items-center gap-2 text-xs">
                  <span className="truncate" style={{ maxWidth: "8rem" }}>
                    {annAttachmentName || "attachment.pdf"}
                  </span>
                  {annEditingId && (
                    <button
                      type="button"
                      disabled={annDownloading}
                      onClick={async () => {
                        setAnnDownloading(true);
                        setActionError(null);
                        try {
                          const res = await fetch(
                            `${config.apiBaseUrl}/api/v1/dashboard/announcements/${annEditingId}/attachment`,
                            { headers: headers ?? undefined }
                          );
                          if (!res.ok) throw new Error(`Download failed (${res.status})`);
                          const blob = await res.blob();
                          const objectUrl = URL.createObjectURL(blob);
                          const a = document.createElement("a");
                          a.href = objectUrl;
                          a.download = annAttachmentName || "attachment.pdf";
                          document.body.appendChild(a);
                          a.click();
                          a.remove();
                          URL.revokeObjectURL(objectUrl);
                        } catch (err) {
                          setActionError(err instanceof Error ? err.message : "Attachment download failed");
                        } finally {
                          setAnnDownloading(false);
                        }
                      }}
                      className="text-blue-700 underline"
                    >
                      {annDownloading ? "Downloading…" : "Download"}
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => {
                      if (annStagedAttachmentUrl === annAttachmentUrl) {
                        cleanupStagedUpload(annStagedAttachmentUrl);
                        setAnnStagedAttachmentUrl(null);
                      }
                      setAnnAttachmentUrl("");
                      setAnnAttachmentName("");
                      setAnnAttachmentMime("");
                    }}
                    className="text-red-700 underline"
                  >
                    Remove
                  </button>
                </div>
              )}
              <label className="cursor-pointer rounded-md border px-2 py-1 text-center text-xs font-medium" style={{ borderColor: "var(--dt-border-medium)" }}>
                {annAttachmentUploading ? "Uploading…" : "Upload PDF"}
                <input
                  type="file"
                  accept="application/pdf"
                  className="hidden"
                  disabled={annAttachmentUploading}
                  onChange={async (e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (!file) return;
                    setAnnAttachmentUploading(true);
                    setActionError(null);
                    try {
                      const result = await api.uploadAnnouncementAttachment(headers, file);
                      if (annStagedAttachmentUrl) cleanupStagedUpload(annStagedAttachmentUrl);
                      setAnnStagedAttachmentUrl(result.url);
                      setAnnAttachmentUrl(result.url);
                      setAnnAttachmentName(result.name);
                      setAnnAttachmentMime(result.mime);
                    } catch (err) {
                      setActionError(err instanceof ApiError ? err.message : "Attachment upload failed");
                    } finally {
                      setAnnAttachmentUploading(false);
                    }
                  }}
                />
              </label>
            </div>
          </Field>
            <div className="flex items-center gap-3">
              {annEditingId && (
                <button type="button" onClick={resetAnnouncementForm} className={filterOutlineBtnCls}>
                  Cancel edit
                </button>
              )}
              <button type="submit" disabled={isRichTextEmpty(annTitle)} className={primaryBtnCls}>
                {annEditingId ? "Save changes" : "Create"}
              </button>
            </div>
          </div>
        </form>

        <AnnouncementsTable
          announcements={announcements}
          statusOf={announcementStatus}
          statusBadgeCls={announcementStatusBadgeCls}
          onEdit={beginEditAnnouncement}
          onToggleActive={(a) =>
            runAction(
              () => api.updateAnnouncement(headers, a.id, { is_active: !a.is_active }),
              MUTATION_KEYS.announcements,
            )
          }
          onDelete={(a) =>
            confirmedAction(
              `Delete the announcement "${richTextToPlain(a.title)}"? This cannot be undone.`,
              () => api.deleteAnnouncement(headers, a.id)
            )
          }
        />
      </section>

      {/* ---------------- Impersonation (audited view-as) ---------------- */}
      <section
        id="admin-viewas"
        hidden={activeCategory !== SECTION_CATEGORY["admin-viewas"]}
        role="tabpanel"
        aria-labelledby="admin-tab-impersonation"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Impersonate a user
        </h2>
        <p className="mt-1 max-w-2xl text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Pick any portal user below to see the portal exactly as they would - Client User, Client
          Manager, Diji CS, Business Partner, or any other role, computed by the same authorization rules
          that apply to them. This is entirely read-only (write actions are blocked while active),
          time-limited, and every session is recorded in the Audit Log. Each option shows that
          user&apos;s current client relationship(s), if any.
        </p>

        {activeViewAsSession ? (
          <div
            className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border p-4 text-sm"
            style={
              activeViewAsSession.is_prospective
                ? { borderColor: "#c7d2fe", background: "#e0e7ff" }
                : { borderColor: "#fde68a", background: "#fffbeb" }
            }
          >
            <span>
              <strong>{activeViewAsSession.is_prospective ? "Previewing (not yet signed in)" : "Viewing as"}</strong>{" "}
              <strong>{activeViewAsSession.target_display_name || activeViewAsSession.target_email}</strong> (
              {activeViewAsSession.target_email}) — expires{" "}
              {new Date(activeViewAsSession.expires_at).toLocaleTimeString(undefined, {
                hour: "2-digit",
                minute: "2-digit",
              })}
            </span>
            <button
              type="button"
              onClick={() =>
                runAction(() => api.endViewAs(headers, activeViewAsSession.id)).then(() => {
                  setViewAsKey(null);
                  setActiveViewAsSession(null);
                })
              }
              className="text-red-700 underline"
            >
              {activeViewAsSession.is_prospective ? "End preview" : "End view-as"}
            </button>
          </div>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const candidate = viewAsCandidates.find((c) => c.email_normalized === viewAsTarget);
              if (!candidate || !candidate.eligible || !viewAsReason.trim()) return;
              runAction(async () => {
                const session = await api.startViewAs(
                  headers,
                  candidate.target_user_id
                    ? { userId: candidate.target_user_id }
                    : { email: candidate.email_normalized },
                  viewAsReason.trim()
                );
                // Order matters: the session key is stored/activated first
                // (it also persists to sessionStorage - lib/useAuth.ts), so
                // the Dashboard we navigate to below immediately sends
                // X-View-As-Session and renders under the target's scope
                // with the banner visible. Only reached on success - a
                // failed startViewAs throws out of here, runAction shows
                // the error, and no navigation / partial state occurs.
                if (session.session_key) setViewAsKey(session.session_key);
                setActiveViewAsSession(session);
                setViewAsReason("");
                setViewAsTarget("");
                // Skip the intermediate Admin "Access denied" a non-admin
                // target would hit - go straight to the Dashboard under the
                // impersonated identity. Client-side nav preserves the
                // View-As session; Exit View-As restores the admin as
                // normal.
                router.push("/");
              });
            }}
            className="mt-3 flex flex-wrap items-end gap-3 rounded-lg border p-4"
            style={{ borderColor: "var(--dt-border-base)" }}
          >
            <Field label="Target person">
              <Combobox
                label="View-As: target person"
                value={viewAsTarget}
                onChange={setViewAsTarget}
                options={[{ value: "", label: "Select…" }, ...viewAsCandidateOptions(viewAsCandidates)]}
                placeholder="Search by name, email, or role…"
                menuWidth={420}
              />
            </Field>
            <Field label="Reason (mandatory)">
              <input
                value={viewAsReason}
                onChange={(e) => setViewAsReason(e.target.value)}
                className={`${CONTROL_HEIGHT_CLS} w-64 rounded-md border px-3 text-sm`}
                style={{ borderColor: "var(--dt-border-medium)" }}
                placeholder="e.g. support ticket #123"
              />
            </Field>
            <button
              type="submit"
              disabled={
                !viewAsTarget ||
                !viewAsReason.trim() ||
                !viewAsCandidates.find((c) => c.email_normalized === viewAsTarget)?.eligible
              }
              className={primaryBtnCls}
            >
              {viewAsCandidates.find((c) => c.email_normalized === viewAsTarget)?.target_user_id
                ? "Start view-as"
                : "Start preview"}
            </button>
          </form>
        )}
        {viewAsTarget &&
          (() => {
            const candidate = viewAsCandidates.find((c) => c.email_normalized === viewAsTarget);
            if (!candidate || candidate.eligible) return null;
            return (
              <p className="mt-2 text-sm text-red-700">
                Not eligible: {ineligibleReasonLabel(candidate.ineligible_reason)}
              </p>
            );
          })()}
      </section>

      {/* ---------------- Sync runs ---------------- */}
      <section
        id="admin-sync"
        hidden={activeCategory !== SECTION_CATEGORY["admin-sync"]}
        role="tabpanel"
        aria-labelledby="admin-tab-sync"
      >
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          BambooHR synchronization
        </h2>
        <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
          Read-only against BambooHR. Dry run reports counts without writing. A live run is idempotent - re-running
          it never creates duplicates.
        </p>

        <div className="mt-3 flex flex-wrap items-center gap-3 rounded-lg border p-4" style={{ borderColor: "var(--dt-border-base)" }}>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={syncDryRun} onChange={(e) => setSyncDryRun(e.target.checked)} />
            Dry run (no writes)
          </label>
          <button
            type="button"
            disabled={syncRunning}
            onClick={() => {
              const message = syncDryRun
                ? "Run a read-only BambooHR dry-run sync now?"
                : "Run a LIVE BambooHR sync now? This will create/update records in the portal database.";
              if (window.confirm(message)) runSync();
            }}
            className={primaryBtnCls}
          >
            {syncRunning ? "Running…" : "Run sync now"}
          </button>
        </div>

        {lastSyncResult && (
          <div
            className="mt-3 rounded-lg border p-4 text-sm"
            style={{
              borderColor: lastSyncResult.status === "SUCCESS" ? "var(--dt-border-base)" : "#fca5a5",
              background: lastSyncResult.status === "SUCCESS" ? "var(--dt-surface-50)" : "#fef2f2",
            }}
          >
            <div className="font-medium">
              {lastSyncResult.mode} sync {lastSyncResult.status === "SUCCESS" ? "succeeded" : "failed"}
            </div>
            {lastSyncResult.status !== "SUCCESS" && lastSyncResult.sanitized_error && (
              <div className="mt-1 text-red-800">{lastSyncResult.sanitized_error}</div>
            )}
            {Object.keys(lastSyncResult.step_results ?? {}).length > 0 && (
              <dl className="mt-2 grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-2 lg:grid-cols-3">
                {Object.entries(lastSyncResult.step_results).map(([stage, counts]) => (
                  <div key={stage} className="min-w-0">
                    <dt className="text-xs text-slate-500">{stage}</dt>
                    <dd className="font-mono text-xs break-all whitespace-pre-wrap">
                      {JSON.stringify(counts, null, 1)}
                    </dd>
                  </div>
                ))}
              </dl>
            )}
          </div>
        )}

        <Table
          headers={["Started", "Completed", "Duration", "Source", "Mode", "Status", "Run ID"]}
          rows={syncRuns.map((run) => [
            <span key="s" className="whitespace-nowrap">{formatTimestamp(run.started_at)}</span>,
            <span key="c" className="whitespace-nowrap">{run.completed_at ? formatTimestamp(run.completed_at) : "—"}</span>,
            formatDurationBetween(run.started_at, run.completed_at),
            friendlySource(run.source),
            friendlyMode(run.mode),
            <span key="status" className={statusBadgeCls(run.status)}>
              {friendlyStatus(run.status)}
            </span>,
            <span key="id" className="font-mono text-xs" title={run.id}>
              {run.id.slice(0, 8)}
            </span>,
          ])}
          emptyMessage="No sync runs yet."
        />
      </section>

      {/* ---------------- Audit history ---------------- */}
      <section
        id="admin-audit"
        hidden={activeCategory !== SECTION_CATEGORY["admin-audit"]}
        role="tabpanel"
        aria-labelledby="admin-tab-audit"
      >
        <AuditHistorySection
          headers={headers}
          users={users}
          active={activeCategory === SECTION_CATEGORY["admin-audit"]}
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

/*
 * Every control that can appear in an admin filter row or form now sizes
 * itself from globals.css's `.dt-control` / `.dt-btn` (both driven by
 * --dt-control-height), rather than each site inventing its own
 * `px-2 py-1`. Before this, a single `items-end` row could contain a
 * 42px Combobox, a ~30px <select>, a ~30px <input> and a ~36px submit
 * button; they now share height, radius, border colour, padding and
 * font-size, so labels and baselines line up across the whole row.
 *
 * Plain <input>s apply `.dt-control` directly at the call site (often
 * alongside a width utility); `selectCls` stays a named constant only
 * because <select>s reference it in several places.
 */
const selectCls = "dt-control";
const primaryBtnCls =
  "admin-primary-btn dt-btn text-white disabled:opacity-40 bg-[var(--dt-brand-red)]";
// Compact row-action button variants (table rows need a tighter footprint than
// the full-width form-submit primaryBtnCls above, but the same visual
// vocabulary): filled-primary for the one constructive action per row,
// bordered-neutral/-danger for everything else - never a bare underlined link.
const rowPrimaryBtnCls =
  "admin-primary-btn rounded-md px-3 py-1 text-xs font-medium text-white disabled:opacity-40 bg-[var(--dt-brand-red)]";
const neutralOutlineBtnCls = "rounded-md border border-slate-300 px-3 py-1 text-xs font-medium text-slate-700";
// The same neutral outline, but sized to --dt-control-height so it can sit
// in a filter row next to inputs/selects/comboboxes without being the one
// short element in an `items-end` line (e.g. "Reset filters").
const filterOutlineBtnCls = "dt-btn border border-slate-300 text-slate-700";
const destructiveOutlineBtnCls = "rounded-md border border-red-300 px-3 py-1 text-xs font-medium text-red-700";

/**
 * Derived display status (Scheduled/Live/Expired/Inactive) - never
 * stored, computed from is_active + start/end date vs today, so there's
 * no second source of truth that could drift from the actual scheduling
 * fields (matches the Dashboard's own eligibility rule in
 * app/repositories/announcements.py). No separate "Draft" state exists -
 * the model has no draft/published/archived field (a deliberate scope
 * decision to avoid a redundant second status alongside is_active/dates,
 * see docs/DELIVERY_STATUS.md); an admin creates an announcement already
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
function userPickerOptions(users: AdminUser[], extra?: (userId: string) => string): ComboboxOption[] {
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

const ROLE_BADGE_LABELS: Record<string, string> = {
  BUSINESS_PARTNER: "Business Partner",
  CLIENT_MANAGER: "Client Manager",
  CLIENT_USER: "Client User",
  DIJI_CS: "Diji CS",
  PORTAL_ADMIN: "Portal Admin",
};

const INELIGIBLE_REASON_LABELS: Record<string, string> = {
  blank_or_malformed_email: "invalid email",
  ambiguous_identity: "email matches more than one identity",
  portal_admin_preview_unsupported: "Portal Admin preview is not supported before first login",
  no_effective_scope: "no eligible Business Partner, Client Manager, or pre-assigned access",
  inactive: "account is deactivated",
  quarantined: "identity is currently quarantined",
};

function ineligibleReasonLabel(reason: string | null): string {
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
function viewAsCandidateOptions(candidates: ViewAsCandidate[]): ComboboxOption[] {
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

function announcementStatus(a: PortalAnnouncementAdmin): "Scheduled" | "Live" | "Expired" | "Inactive" {
  if (!a.is_active) return "Inactive";
  const today = new Date().toISOString().slice(0, 10);
  if (a.start_date && a.start_date > today) return "Scheduled";
  if (a.end_date && a.end_date < today) return "Expired";
  return "Live";
}

function announcementStatusBadgeCls(status: ReturnType<typeof announcementStatus>): string {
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

type AnnouncementStatus = ReturnType<typeof announcementStatus>;
type AnnSortKey = "sort_order" | "title" | "display_area" | "status" | "start_date" | "end_date";

/**
 * Dashboard-content table: the hero/news announcements with sortable
 * headers, a text search (title + subtitle, markup stripped), and
 * area/status filters. Read-only presentation of what the API returns -
 * every mutation still goes through the parent's handlers.
 */
function AnnouncementsTable({
  announcements,
  statusOf,
  statusBadgeCls,
  onEdit,
  onToggleActive,
  onDelete,
}: {
  announcements: PortalAnnouncementAdmin[];
  statusOf: (a: PortalAnnouncementAdmin) => AnnouncementStatus;
  statusBadgeCls: (s: AnnouncementStatus) => string;
  onEdit: (a: PortalAnnouncementAdmin) => void;
  onToggleActive: (a: PortalAnnouncementAdmin) => void;
  onDelete: (a: PortalAnnouncementAdmin) => void;
}) {
  const [query, setQuery] = useState("");
  const [area, setArea] = useState<"All" | "Hero" | "News">("All");
  const [statusFilter, setStatusFilter] = useState<"All" | AnnouncementStatus>("All");
  const [sortKey, setSortKey] = useState<AnnSortKey>("sort_order");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  function toggleSort(k: AnnSortKey) {
    if (k === sortKey) {
      setSortDir((d) => (d === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(k);
      setSortDir("asc");
    }
  }

  const filtersActive = query.trim() !== "" || area !== "All" || statusFilter !== "All";

  const visible = useMemo(() => {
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

  const th = (label: string, key: AnnSortKey, extra?: string) => (
    <th className={`px-3 py-2 whitespace-nowrap ${extra ?? ""}`}>
      <button
        type="button"
        onClick={() => toggleSort(key)}
        className="inline-flex items-center gap-1 font-semibold hover:underline"
      >
        {label}
        <span aria-hidden="true" className="text-[10px]" style={{ color: "var(--dt-text-muted)" }}>
          {sortKey === key ? (sortDir === "asc" ? "▲" : "▼") : "↕"}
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
            value={query}
            onChange={(e) => setQuery(e.target.value)}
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
            value={area}
            onChange={(e) => setArea(e.target.value as typeof area)}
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
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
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
              setQuery("");
              setArea("All");
              setStatusFilter("All");
            }}
            className={filterOutlineBtnCls}
          >
            Clear filters
          </button>
        )}
        <span className="ml-auto text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {visible.length} of {announcements.length}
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
                  {announcements.length === 0 ? "No announcements yet." : "No announcements match the current filters."}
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
function friendlyMode(mode: string | null | undefined): string {
  if (mode === "DRY_RUN") return "Dry Run";
  if (mode === "LIVE") return "Live";
  return "—";
}

function friendlyStatus(status: string | null | undefined): string {
  if (status === "SUCCESS") return "Success";
  if (status === "FAILED") return "Failed";
  if (status === "RUNNING") return "Running";
  return "—";
}

function friendlySource(source: string | null | undefined): string {
  if (source === "scheduled") return "Scheduled";
  if (source === "manual") return "Manual";
  return "—";
}

function statusBadgeCls(status: string | null | undefined): string {
  const base = "inline-block rounded-full px-2 py-0.5 text-xs font-medium";
  if (status === "SUCCESS") return `${base} bg-green-100 text-green-800`;
  if (status === "FAILED") return `${base} bg-red-100 text-red-800`;
  if (status === "RUNNING") return `${base} bg-blue-100 text-blue-800`;
  return `${base} bg-slate-100 text-slate-500`;
}

/** "1m 13s" style human duration - null when either timestamp is missing (still-running run). */
function formatDurationBetween(startedAt: string, completedAt: string | null): string {
  if (!completedAt) return "—";
  const ms = new Date(completedAt).getTime() - new Date(startedAt).getTime();
  if (!Number.isFinite(ms) || ms < 0) return "—";
  return formatDurationSeconds(ms / 1000);
}

function formatDurationSeconds(totalSeconds: number | null | undefined): string {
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
function ActorLabel({ actorType, label }: { actorType: "user" | "system"; label: string }) {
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
function Field({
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

const ASSIGNABLE_ROLE_KEYS: readonly string[] = ASSIGNABLE_ROLES.map((r) => r.key);

// One-line "what this role is for" text under each checkbox in the editor -
// enough context to pick correctly without leaving the row.
const ROLE_EDITOR_HINTS: Record<string, string> = {
  org_wide_viewer:
    "Manager-equivalent read of every external client. No Management access.",
  portal_content_editor: "Manage the Dashboard hero carousel and news content.",
  portal_operations_manager:
    "Monitor and trigger BambooHR sync; view the operational audit log.",
  portal_administrator: "Full portal administration. Every permission, unrestricted data.",
};

// Short phrases describing what each role grants, for the editor's live
// "effective access" summary. Mirrors the backend's fixed, rarely-changing
// role -> permission catalogue (app/models/rbac.py's ROLE_PERMISSIONS) - a
// small, deliberate frontend duplication of stable facts, same pattern
// ROLE_EDITOR_HINTS above already uses. Portal Administrator implies every
// other role's grants, so it short-circuits the summary on its own.
const ROLE_ACCESS_SUMMARY: Record<string, string> = {
  org_wide_viewer: "read of every external client (no personal detail)",
  portal_content_editor: "Dashboard content management",
  portal_operations_manager: "BambooHR sync + operational audit log",
  portal_administrator: "full portal administration - every permission, unrestricted data",
};

/** Live "what would checking these roles actually grant" summary - computed
 *  from the draft selection, before Save, so an admin sees the consequence of
 *  a change before committing it. Never a stored fact - purely derived. */
function effectiveAccessSummary(selected: Set<string>): string {
  if (selected.size === 0) return "Baseline Portal User access only (Dashboard, Assigned Team, Leave, Calendar).";
  if (selected.has("portal_administrator")) return `Grants: ${ROLE_ACCESS_SUMMARY.portal_administrator}.`;
  const parts = ASSIGNABLE_ROLE_KEYS.filter((k) => selected.has(k) && k !== "portal_administrator").map(
    (k) => ROLE_ACCESS_SUMMARY[k],
  );
  return `Grants: ${parts.join(" · ")} (plus baseline Portal User access).`;
}

/** The assignable function-role keys a user currently holds (portal_administrator
 *  included whenever is_portal_admin is set - the backend already folds that in). */
function assignedRoleKeys(u: AdminUser): string[] {
  return (u.roles ?? []).filter((k) => ASSIGNABLE_ROLE_KEYS.includes(k));
}

function isEffectiveAdmin(u: AdminUser): boolean {
  return u.is_portal_admin || (u.roles ?? []).includes("portal_administrator");
}

/** Count of users who would still be an active Portal Administrator - by
 *  either signal. Used only to pre-disable the last-admin case in the UI;
 *  the backend 409 remains authoritative. */
function activeAdminCount(users: AdminUser[]): number {
  return users.filter((u) => u.is_active && isEffectiveAdmin(u)).length;
}

/** Compact, readable role badges for the Users table's "Assigned roles"
 *  column. Empty roles renders the implicit baseline persona label. */
function RoleBadges({ roles }: { roles: string[] }) {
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

/**
 * Role-first reverse lookup ("who currently holds this role") - the
 * complement to the user-first table above. Reads only the already-fetched
 * `users` array (every user's `roles` is already on that response, PR #21) -
 * no additional API call. Portal Administrator gets the same warm-orange
 * accent already used for its badge (RoleBadges above), not a new colour
 * system, so privilege is signalled the same way everywhere in this view.
 */
function ByRoleView({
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

type RoleSaveOutcome = { key: string; action: "grant" | "revoke"; ok: boolean; error?: string };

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
function UserRoleEditor({
  user,
  allUsers,
  currentUserId,
  headers,
  onClose,
  onChanged,
}: {
  user: AdminUser;
  allUsers: AdminUser[];
  currentUserId: string | null | undefined;
  headers: AuthHeaders;
  onClose: () => void;
  onChanged: () => void;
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

  async function applyOne(key: string, action: "grant" | "revoke"): Promise<RoleSaveOutcome> {
    try {
      if (key === "portal_administrator") {
        // Keep BOTH admin signals in step during the is_portal_admin
        // compatibility window: grant sets the role row + the legacy
        // boolean; revoke clears the role row first (that call carries the
        // protected-owner / self / last-admin guards) and only then the
        // boolean, so a blocked revoke never half-removes admin access.
        if (action === "grant") {
          await api.grantUserRole(headers, user.id, key);
          if (!user.is_portal_admin) await api.setUserPortalAdmin(headers, user.id, true);
        } else {
          await api.revokeUserRole(headers, user.id, key);
          if (user.is_portal_admin) await api.setUserPortalAdmin(headers, user.id, false);
        }
      } else if (action === "grant") {
        await api.grantUserRole(headers, user.id, key);
      } else {
        await api.revokeUserRole(headers, user.id, key);
      }
      return { key, action, ok: true };
    } catch (e) {
      return { key, action, ok: false, error: e instanceof ApiError ? e.message : "request failed" };
    }
  }

  async function save() {
    const toGrant = ASSIGNABLE_ROLE_KEYS.filter((k) => draft.has(k) && !baseline.has(k));
    const toRevoke = ASSIGNABLE_ROLE_KEYS.filter((k) => !draft.has(k) && baseline.has(k));
    if (toGrant.length === 0 && toRevoke.length === 0) return;

    setSaving(true);
    setNotice(null);
    const outcomes: RoleSaveOutcome[] = [];
    // Sequential so the last-admin / self-demotion guards evaluate against a
    // settled state, and a failure doesn't race a sibling change.
    for (const k of toRevoke) outcomes.push(await applyOne(k, "revoke"));
    for (const k of toGrant) outcomes.push(await applyOne(k, "grant"));

    // Rebuild the known-persisted set from what actually succeeded.
    const persisted = new Set(baseline);
    for (const o of outcomes) {
      if (!o.ok) continue;
      if (o.action === "grant") persisted.add(o.key);
      else persisted.delete(o.key);
    }
    setBaseline(persisted);
    setDraft(new Set(persisted));
    setSaving(false);
    onChanged(); // refresh the table so the badges reflect reality

    const failed = outcomes.filter((o) => !o.ok);
    if (failed.length === 0) {
      onClose();
      return;
    }
    const okCount = outcomes.length - failed.length;
    const parts = failed.map((o) => `${roleLabel(o.key)} (${o.action}) — ${o.error}`);
    setNotice({
      kind: okCount > 0 ? "warning" : "error",
      text:
        (okCount > 0 ? `${okCount} change${okCount === 1 ? "" : "s"} applied. ` : "") +
        `Not applied: ${parts.join("; ")}. The roles above now show the saved state.`,
    });
  }

  function cancel() {
    setDraft(new Set(baseline));
    setNotice(null);
    onClose();
  }

  return (
    <div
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
          {saving ? "Saving…" : "Save roles"}
        </button>
        <button type="button" onClick={cancel} disabled={saving} className={neutralOutlineBtnCls}>
          Cancel
        </button>
        {dirty && !saving && (
          <span className="text-xs font-medium" style={{ color: "#9a3412" }}>
            Unsaved changes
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
function WidgetError({ message, onRetry }: { message: string; onRetry: () => void }) {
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

function Table({
  headers,
  rows,
  emptyMessage,
}: {
  headers: string[];
  rows: React.ReactNode[][];
  emptyMessage: string;
}) {
  return (
    <div className="mt-4 overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
      <table className="w-full text-left text-sm">
        <thead style={{ background: "var(--dt-surface-50)" }}>
          <tr>
            {headers.map((h, i) => (
              <th key={i} className="px-4 py-2 whitespace-nowrap">
                {h}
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

const DATA_EXPLORER_PAGE_SIZE = 25;
// Same page size as the Data Explorer above, for one consistent "a page of
// rows is 25" rule across the admin console.
const USERS_PAGE_SIZE = 25;

function derivedStatusTone(state: DerivedAccessStatus["display_state"]): { bg: string; fg: string; label: string } {
  switch (state) {
    case "Active":
      return { bg: "#dcfce7", fg: "#166534", label: "Active" };
    case "Paused":
      return { bg: "#fef9c3", fg: "#854d0e", label: "Paused" };
    case "Error":
      return { bg: "#fee2e2", fg: "#991b1b", label: "Error" };
    default:
      return { bg: "#e0e7ff", fg: "#3730a3", label: "Reconciliation required" };
  }
}

/**
 * Derived Access Control Centre (Portal Administration - Access &
 * Relationships). Plain-English status plus the guided workflow
 * Preview -> Reconcile all users -> Review -> Activate -> Automatic
 * maintenance, and Pause / Emergency rollback.
 *
 * This component only calls the allowlisted
 * /api/v1/admin/derived-access/* endpoints and greys buttons out
 * according to the `can_*` hints the status endpoint returns. The real
 * enforcement of the workflow order (and the Production confirmation
 * phrase) is server-side in app/services/derived_access_workflow.py /
 * app/api/v1/admin.py - this UI is a convenience, not the gate. See
 * docs/DERIVED_ACCESS_CONTROL_CENTRE.md.
 */
function DerivedAccessSection({
  headers,
  active,
  onStatusChange,
}: {
  headers: AuthHeaders;
  active: boolean;
  // Lifts the latest known status to the Overview tab's status strip -
  // no separate/duplicate fetch there, just whatever this section (the
  // single source of truth for derived-access status) has loaded so far.
  onStatusChange?: (status: DerivedAccessStatus | null) => void;
}) {
  const [status, setStatus] = useState<DerivedAccessStatus | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [lastPreview, setLastPreview] = useState<Record<string, unknown> | null>(null);
  const hasLoaded = useRef(false);

  function applyResult(res: DerivedAccessActionResult) {
    setStatus(res.status);
    onStatusChange?.(res.status);
    setNotice(res.message || null);
    setActionError(null);
  }

  function loadStatus() {
    if (!headers) return;
    api
      .getDerivedAccessStatus(headers)
      .then((s) => {
        setStatus(s);
        onStatusChange?.(s);
        setLoadError(null);
      })
      .catch((err) => {
        // Allow a retry on the next tab open if the very first load failed.
        if (!status) hasLoaded.current = false;
        setLoadError(err instanceof ApiError ? err.message : "Failed to load derived access status.");
      });
  }

  useEffect(() => {
    if (!active || hasLoaded.current || !headers) return;
    hasLoaded.current = true;
    loadStatus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, headers]);

  async function run(key: string, fn: () => Promise<DerivedAccessActionResult>) {
    if (!headers) return;
    setBusy(key);
    setActionError(null);
    setNotice(null);
    try {
      const res = await fn();
      applyResult(res);
      // The preview panel only ever reflects an actual Preview run - clear
      // it after any state-changing action so stale numbers don't linger.
      setLastPreview(key === "preview" ? (res.reconcile_result ?? {}) : null);
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Action failed.");
      // A rejected transition can mean our view of the phase is stale
      // (another admin/tab changed it) - resync so the buttons re-gate.
      loadStatus();
    } finally {
      setBusy(null);
    }
  }

  function onActivate() {
    if (!status) return;
    if (status.environment === "prod") {
      const phrase = status.activation_confirmation_phrase || "ACTIVATE DERIVED ACCESS IN PRODUCTION";
      const entered = window.prompt(
        `You are about to activate derived access in PRODUCTION.\n\nType the confirmation phrase exactly to proceed:\n${phrase}`
      );
      if (entered === null) return;
      void run("activate", () => api.activateDerivedAccess(headers, entered));
      return;
    }
    if (window.confirm("Activate derived access? Portal authorization will start honouring reconciled Business Partner / Client Manager grants.")) {
      void run("activate", () => api.activateDerivedAccess(headers));
    }
  }

  if (loadError) {
    return (
      <>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Derived Access Control Centre
        </h2>
        <p className="mt-3 text-sm text-red-600">{loadError}</p>
      </>
    );
  }
  if (!status) {
    return (
      <>
        <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
          Derived Access Control Centre
        </h2>
        <p className="mt-3 text-sm text-slate-500">Loading status…</p>
      </>
    );
  }

  const tone = derivedStatusTone(status.display_state);
  const secondaryBtn =
    "rounded-md border px-3 py-2 text-sm font-medium disabled:opacity-40 border-[var(--dt-border-base)]";

  return (
    <>
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Derived Access Control Centre
      </h2>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Automatic Business Partner (BambooHR &ldquo;Reports&nbsp;To&rdquo;) and Client Manager (BambooHR Client
        Details) access. Work through the guided steps: preview, reconcile everyone, review, activate, then turn on
        automatic maintenance.
      </p>

      {status.emergency_disable_active && (
        <div className="mt-3 rounded-lg border p-3 text-sm" style={{ borderColor: "#fca5a5", background: "#fef2f2" }}>
          <strong>Emergency disable is set</strong> (<code>DERIVED_ACCESS_EMERGENCY_DISABLE</code>). Derived access is
          fully off and the Activate / automatic-maintenance actions are blocked until the environment override is
          cleared. Reconcile and Emergency rollback still work.
        </div>
      )}

      {status.view_as_active && (
        <div className="mt-3 rounded-lg border p-3 text-sm" style={{ borderColor: "#fcd34d", background: "#fffbeb" }}>
          These actions are disabled while View-As is active. Exit View-As to make changes.
        </div>
      )}

      <div className="mt-3 rounded-lg border p-4" style={{ borderColor: "var(--dt-border-base)" }}>
        <div className="flex flex-wrap items-center gap-3">
          <span
            className="rounded-full px-3 py-1 text-xs font-semibold"
            style={{ background: tone.bg, color: tone.fg }}
            data-testid="derived-access-state"
          >
            {status.display_state}
          </span>
          <span className="text-xs text-slate-500">
            environment: <span className="font-mono">{status.environment}</span> · source:{" "}
            <span className="font-mono">{status.config_source}</span>
          </span>
        </div>
        <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-xs text-slate-500">Phase</dt>
            <dd className="font-mono text-xs">{status.phase}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Reading grants</dt>
            <dd>{status.read_enabled ? "Yes" : "No"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Automatic maintenance</dt>
            <dd>{status.auto_maintenance_enabled ? "On" : "Off"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Reconcile on BambooHR sync</dt>
            <dd>{status.sync_reconcile_enabled ? "Yes" : "No"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Reconcile at login</dt>
            <dd>{status.login_reconcile_enabled ? "Yes" : "No"}</dd>
          </div>
          <div>
            <dt className="text-xs text-slate-500">Last reconcile</dt>
            <dd>{status.last_reconcile_at ? new Date(status.last_reconcile_at).toLocaleString() : "Never"}</dd>
          </div>
        </dl>
      </div>

      <div className="mt-3 flex flex-wrap gap-2">
        <button
          type="button"
          className={secondaryBtn}
          disabled={busy !== null || !status.can_preview}
          onClick={() => run("preview", () => api.previewDerivedAccess(headers))}
        >
          {busy === "preview" ? "Previewing…" : "Preview changes"}
        </button>
        <button
          type="button"
          className={secondaryBtn}
          disabled={busy !== null || !status.can_reconcile}
          onClick={() => {
            if (window.confirm("Reconcile all users now? This creates, verifies and revokes derived grants to match BambooHR.")) {
              void run("reconcile", () => api.reconcileDerivedAccess(headers));
            }
          }}
        >
          {busy === "reconcile" ? "Reconciling…" : "Reconcile all users"}
        </button>
        <button
          type="button"
          className={primaryBtnCls}
          disabled={busy !== null || !status.can_activate}
          onClick={onActivate}
        >
          {busy === "activate" ? "Activating…" : "Activate derived access"}
        </button>
        <button
          type="button"
          className={secondaryBtn}
          disabled={busy !== null || !status.can_pause}
          onClick={() => {
            if (window.confirm("Pause derived access? Existing grants are kept but stop being used, and automatic maintenance is switched off.")) {
              void run("pause", () => api.pauseDerivedAccess(headers));
            }
          }}
        >
          {busy === "pause" ? "Pausing…" : "Pause derived access"}
        </button>
        <button
          type="button"
          className={secondaryBtn}
          disabled={busy !== null || (!status.can_enable_auto_maintenance && !status.auto_maintenance_enabled)}
          onClick={() =>
            run("auto", () => api.setDerivedAccessAutoMaintenance(headers, !status.auto_maintenance_enabled))
          }
        >
          {busy === "auto"
            ? "Saving…"
            : status.auto_maintenance_enabled
              ? "Turn off automatic maintenance"
              : "Enable automatic maintenance"}
        </button>
        <button
          type="button"
          className="rounded-md border border-red-300 px-3 py-2 text-sm font-medium text-red-700 disabled:opacity-40"
          disabled={busy !== null || !status.can_emergency_rollback}
          onClick={() => {
            if (
              window.confirm(
                "EMERGENCY ROLLBACK: immediately pause derived access and switch automatic maintenance off. Grants and audit history are kept. Continue?"
              )
            ) {
              void run("rollback", () => api.emergencyRollbackDerivedAccess(headers));
            }
          }}
        >
          {busy === "rollback" ? "Rolling back…" : "Emergency rollback"}
        </button>
      </div>

      {notice && <p className="mt-3 text-sm text-green-700">{notice}</p>}
      {actionError && <p className="mt-3 text-sm text-red-600">{actionError}</p>}

      {lastPreview && (
        <div className="mt-3 rounded-lg border p-4 text-sm" style={{ borderColor: "var(--dt-border-base)", background: "var(--dt-surface-50)" }}>
          <div className="font-medium">Last preview (nothing was changed)</div>
          <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-3">
            {Object.entries(lastPreview).map(([k, v]) => (
              <div key={k}>
                <dt className="text-xs text-slate-500">{k}</dt>
                <dd className="font-mono text-xs">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
    </>
  );
}

/**
 * Read-only browser for the platform's underlying tables (Portal
 * Administration - Data Explorer). Backed entirely by the allowlisted
 * apps/api/app/api/v1/data_explorer.py endpoints - this component never
 * decides which tables/columns are visible, it only renders whatever the
 * server-side allowlist returns; server-side enforcement (require_portal_admin,
 * GET-only routes) is the real access control, this UI is a convenience,
 * not the gate. Self-contained state so it only fetches once the Data
 * Explorer tab is actually opened, not on every /admin page load.
 */
const AUDIT_CATEGORY_TABS: { key: AuditCategory | "all"; label: string }[] = [
  { key: "all", label: "All Activity" },
  { key: "users_access", label: "Users & Access" },
  { key: "sync_operations", label: "Sync & Operations" },
  { key: "dashboard_content", label: "Dashboard Content" },
];

// Coarser client-side sub-grouping of the Users & Access category's ~33
// action kinds into 7 human labels, purely for the in-tab "Event type"
// filter - not a UI category of its own (see the investigation report
// §2.2/§2.6). Sent to the server as an exact-match `action` filter, so it
// still applies to the caller's FULL authorized history, not just the
// currently-loaded page.
const USERS_ACCESS_EVENT_TYPES: { label: string; actions: string[] }[] = [
  {
    label: "Role & Permission",
    actions: ["role.granted", "role.revoked", "user.portal_admin_granted", "user.portal_admin_revoked"],
  },
  {
    label: "Access & Relationships",
    actions: [
      "user_client_assignment.grant", "user_client_assignment.revoke",
      "manager_employee_assignment.grant", "manager_employee_assignment.revoke",
    ],
  },
  {
    label: "Preassignments",
    actions: ["preassignment.create", "preassignment.approved", "preassignment.rejected", "preassignment.reopen", "preassignment.convert"],
  },
  { label: "Impersonation", actions: ["view_as.start", "view_as.end", "view_as.expired"] },
  {
    label: "Derived Access",
    actions: [
      "derived_access.create", "derived_access.reactivate", "derived_access.revoke",
      "derived_access.suppress", "derived_access.unsuppress", "derived_access.reconciliation_failed",
      "derived_access_config.activate", "derived_access_config.pause", "derived_access_config.emergency_rollback",
      "derived_access_config.auto_maintenance_enabled", "derived_access_config.auto_maintenance_disabled",
    ],
  },
  {
    label: "Identity & Account",
    actions: ["user.activate", "user.deactivate", "user.owner_protection_enforced", "identity.email_updated", "identity.duplicate_email_detected", "employee.purge"],
  },
  { label: "Data Explorer", actions: ["data_explorer.view"] },
];

/** Short "what kind of access event is this" label for the Users & Access
 *  tab's Role/Access-type column - role.granted/.revoked show the actual
 *  role name (reusing the existing auditRoleKey/roleLabel from PR #21);
 *  everything else shows which USERS_ACCESS_EVENT_TYPES group it belongs
 *  to, falling back to a generic humanized prefix for anything unmapped
 *  (never blank, never a raw action key). */
function accessTypeLabel(entry: AuditTimelineEntry): string {
  const roleKey = auditRoleKey(entry);
  if (roleKey) return roleLabel(roleKey);
  if (!entry.action) return "—";
  const group = USERS_ACCESS_EVENT_TYPES.find((g) => g.actions.includes(entry.action!));
  if (group) return group.label;
  return entry.action.split(".")[0].replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

const AUDIT_PAGE_SIZE = 50;

/**
 * Audit History - category tabs (All Activity / Users & Access / Sync &
 * Operations / Dashboard Content) over GET /admin/audit-timeline, replacing
 * the old single always-em-dash-heavy table. Self-contained state/fetch
 * (same pattern as DataExplorerSection below) so it only loads once this
 * tab is open, and re-fetches server-side on every filter/page change -
 * category, actor, date range and search are all applied by the API, never
 * just a client-side slice of an earlier, differently-filtered fetch (see
 * the investigation report §2.5 for why that distinction matters here).
 *
 * The operational_audit.view/security_audit.view permission split is
 * enforced entirely server-side and transparently to this component - it
 * only ever renders whatever rows the API actually returns.
 */
function AuditHistorySection({
  headers,
  users,
  active,
}: {
  headers: AuthHeaders;
  users: AdminUser[];
  active: boolean;
}) {
  const [tab, setTab] = useState<AuditCategory | "all">("all");
  const [search, setSearch] = useState("");
  const [actorId, setActorId] = useState("");
  const [since, setSince] = useState("");
  const [until, setUntil] = useState("");
  const [sortOrder, setSortOrder] = useState<"desc" | "asc">("desc");
  const [eventType, setEventType] = useState(""); // USERS_ACCESS_EVENT_TYPES label, "" = all
  // Sync & Operations-only, client-side (no server column to filter these
  // cheaply against for both real and synthesized rows in one query).
  const [statusFilter, setStatusFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");
  const [modeFilter, setModeFilter] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<AuditTimelinePage | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);

  function resetFilters() {
    setSearch("");
    setActorId("");
    setSince("");
    setUntil("");
    setEventType("");
    setStatusFilter("");
    setSourceFilter("");
    setModeFilter("");
    setPage(1);
  }

  useEffect(() => {
    if (!active || !headers) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    const eventTypeActions = USERS_ACCESS_EVENT_TYPES.find((g) => g.label === eventType)?.actions;
    api
      .listAuditTimeline(headers, {
        category: tab === "all" ? undefined : tab,
        action: tab === "users_access" && eventTypeActions ? eventTypeActions : undefined,
        actor_user_id: actorId || undefined,
        since: since ? new Date(since).toISOString() : undefined,
        until: until ? new Date(until + "T23:59:59").toISOString() : undefined,
        q: search.trim() || undefined,
        page,
        page_size: AUDIT_PAGE_SIZE,
      })
      .then((res) => {
        if (cancelled) return;
        const entries = [...res.entries].sort((a, b) => {
          const diff = new Date(a.timestamp).getTime() - new Date(b.timestamp).getTime();
          return sortOrder === "desc" ? -diff : diff;
        });
        setData({ ...res, entries });
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof ApiError ? err.message : "Could not load the audit history.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [active, headers, tab, search, actorId, since, until, eventType, page, sortOrder, retryTick]);

  const visibleEntries = (data?.entries ?? []).filter((e) => {
    if (tab !== "sync_operations") return true;
    if (statusFilter && e.status !== statusFilter) return false;
    if (sourceFilter && e.source !== sourceFilter) return false;
    if (modeFilter && e.mode !== modeFilter) return false;
    return true;
  });

  const hasActiveFilters = !!(search || actorId || since || until || eventType || statusFilter || sourceFilter || modeFilter);
  const totalPages = data ? Math.max(1, Math.ceil(data.total / AUDIT_PAGE_SIZE)) : 1;
  const actorOptions: ComboboxOption[] = [
    { value: "", label: "All actors" },
    ...users.map((u) => ({ value: u.id, label: u.display_name || u.email, sublabel: u.email })),
  ];

  function columnsFor(category: AuditCategory | "all"): string[] {
    if (category === "sync_operations") return ["When", "Actor", "Source", "Mode", "Status", "Duration", "Target"];
    if (category === "dashboard_content") return ["When", "Actor", "Action", "Target"];
    if (category === "users_access") return ["When", "Actor", "Action", "Role / Access type", "Target"];
    return ["When", "Actor", "Category", "Action", "Target"];
  }

  function rowFor(entry: AuditTimelineEntry): React.ReactNode[] {
    const when = <span key="ts" className="whitespace-nowrap">{formatTimestamp(entry.timestamp)}</span>;
    const actor = <ActorLabel key="actor" actorType={entry.actor_type} label={entry.actor_label} />;
    const target = entry.target_label ?? (entry.target_type ? `${entry.target_type}:${entry.target_id}` : "—");
    if (tab === "sync_operations") {
      return [
        when,
        actor,
        friendlySource(entry.source),
        entry.mode ? friendlyMode(entry.mode) : "—",
        entry.status ? (
          <span key="status" className={statusBadgeCls(entry.status)}>
            {friendlyStatus(entry.status)}
          </span>
        ) : (
          "—"
        ),
        formatDurationSeconds(entry.duration_seconds),
        target,
      ];
    }
    if (tab === "dashboard_content") {
      return [when, actor, entry.action_label, target];
    }
    if (tab === "users_access") {
      return [when, actor, entry.action_label, accessTypeLabel(entry), target];
    }
    const categoryLabel = AUDIT_CATEGORY_TABS.find((t) => t.key === entry.category)?.label ?? entry.category;
    return [when, actor, categoryLabel, entry.action_label, target];
  }

  return (
    <div>
      <h2 className="text-lg font-semibold" style={{ color: "var(--dt-text-primary)" }}>
        Audit history
      </h2>
      <p className="mt-1 text-sm" style={{ color: "var(--dt-text-muted)" }}>
        Every manual admin action alongside automatic BambooHR scheduled synchronization runs.
      </p>

      <div role="tablist" aria-label="Audit history category" className="admin-nav-grid admin-audit-nav-grid mt-3">
        {AUDIT_CATEGORY_TABS.map((t) => {
          const count = data?.category_counts[t.key as AuditCategory];
          const countSuffix = t.key !== "all" && count !== undefined ? ` (${count})` : "";
          return (
            <button
              key={t.key}
              type="button"
              role="tab"
              aria-selected={tab === t.key}
              aria-label={`${t.label}${countSuffix}`}
              onClick={() => {
                setTab(t.key);
                setPage(1);
                if (t.key !== "users_access") setEventType("");
              }}
              className="admin-nav-tab flex items-center justify-center rounded-full px-3 py-1.5 text-sm font-medium"
              style={
                tab === t.key
                  ? { background: "var(--dt-pill-active-bg)", borderColor: "var(--dt-pill-active-border)", border: "1px solid", color: "var(--dt-pill-active-text)" }
                  : { color: "var(--dt-text-secondary)", border: "1px solid transparent" }
              }
            >
              <span className="truncate">
                {t.label}
                {countSuffix}
              </span>
            </button>
          );
        })}
      </div>

      <div className="mt-3 flex flex-wrap items-end gap-3">
        <Field label="Search">
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Action or actor…"
            aria-label="Search audit history"
            className="w-56 dt-control"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </Field>
        {/* Uses the same <Field> wrapper as every other filter in this row
            so the caption sits on the shared baseline (it previously
            hand-rolled a span with its own `mb-1`, putting it a few pixels
            out of step). The Combobox names itself to assistive tech via
            its own `label` prop, so this caption is presentational. */}
        <Field label="Actor">
          <Combobox
            label="Filter by actor"
            value={actorId}
            onChange={(v) => {
              setActorId(v);
              setPage(1);
            }}
            options={actorOptions}
            placeholder="All actors"
          />
        </Field>
        <Field label="Since">
          <input
            type="date"
            value={since}
            onChange={(e) => {
              setSince(e.target.value);
              setPage(1);
            }}
            aria-label="Audit history date range start"
            className="dt-control"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </Field>
        <Field label="Until">
          <input
            type="date"
            value={until}
            onChange={(e) => {
              setUntil(e.target.value);
              setPage(1);
            }}
            aria-label="Audit history date range end"
            className="dt-control"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </Field>
        {tab === "users_access" && (
          <Field label="Event type">
            <Combobox
              label="Filter by event type"
              value={eventType}
              onChange={(v) => {
                setEventType(v);
                setPage(1);
              }}
              options={[
                { value: "", label: "All types" },
                ...USERS_ACCESS_EVENT_TYPES.map((g) => ({ value: g.label, label: g.label })),
              ]}
              placeholder="All types"
            />
          </Field>
        )}
        {tab === "sync_operations" && (
          <>
            <Field label="Status">
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                aria-label="Filter by status"
                className={selectCls}
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                <option value="">All statuses</option>
                <option value="RUNNING">Running</option>
                <option value="SUCCESS">Success</option>
                <option value="FAILED">Failed</option>
              </select>
            </Field>
            <Field label="Source">
              <select
                value={sourceFilter}
                onChange={(e) => setSourceFilter(e.target.value)}
                aria-label="Filter by source"
                className={selectCls}
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                <option value="">All sources</option>
                <option value="scheduled">Scheduled</option>
                <option value="manual">Manual</option>
              </select>
            </Field>
            <Field label="Mode">
              <select
                value={modeFilter}
                onChange={(e) => setModeFilter(e.target.value)}
                aria-label="Filter by mode"
                className={selectCls}
                style={{ borderColor: "var(--dt-border-medium)" }}
              >
                <option value="">All modes</option>
                <option value="LIVE">Live</option>
                <option value="DRY_RUN">Dry run</option>
              </select>
            </Field>
          </>
        )}
        <Field label="Order">
          <select
            value={sortOrder}
            onChange={(e) => setSortOrder(e.target.value as "desc" | "asc")}
            aria-label="Sort order"
            className={selectCls}
            style={{ borderColor: "var(--dt-border-medium)" }}
          >
            <option value="desc">Newest first</option>
            <option value="asc">Oldest first</option>
          </select>
        </Field>
        {hasActiveFilters && (
          <button
            type="button"
            onClick={resetFilters}
            className={filterOutlineBtnCls}
          >
            Reset filters
          </button>
        )}
      </div>

      {data && (
        <p className="mt-2 text-xs" style={{ color: "var(--dt-text-muted)" }}>
          {data.total} result{data.total === 1 ? "" : "s"}
        </p>
      )}

      {error && <WidgetError message={error} onRetry={() => setRetryTick((t) => t + 1)} />}
      {loading && !data && <p className="mt-3 text-sm text-slate-500">Loading audit history…</p>}

      {(!loading || data) && !error && (
        <Table headers={columnsFor(tab)} rows={visibleEntries.map(rowFor)} emptyMessage="No audit activity yet." />
      )}

      {data && totalPages > 1 && (
        <div className="mt-3">
          <Pagination page={page} totalPages={totalPages} onChange={setPage} />
        </div>
      )}
    </div>
  );
}

function DataExplorerSection({ headers, active }: { headers: AuthHeaders; active: boolean }) {
  const [tables, setTables] = useState<DataExplorerTable[] | null>(null);
  const [tablesError, setTablesError] = useState<string | null>(null);
  const [selectedTable, setSelectedTable] = useState<string>("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState<DataExplorerRows | null>(null);
  const [rowsLoading, setRowsLoading] = useState(false);
  const [rowsError, setRowsError] = useState<string | null>(null);
  const hasLoadedTables = useRef(false);

  // Fetch the table list once, the first time this tab is opened.
  useEffect(() => {
    if (!active || hasLoadedTables.current || !headers) return;
    hasLoadedTables.current = true;
    api
      .listDataExplorerTables(headers)
      .then((res) => {
        setTables(res.tables);
        if (res.tables.length > 0) setSelectedTable(res.tables[0].key);
      })
      .catch((err) => setTablesError(err instanceof ApiError ? err.message : "Failed to load table list."));
  }, [active, headers]);

  // Fetch the current page of rows whenever the table/search/page changes.
  useEffect(() => {
    if (!active || !selectedTable || !headers) return;
    let cancelled = false;
    setRowsLoading(true);
    setRowsError(null);
    api
      .getDataExplorerRows(headers, selectedTable, { page, page_size: DATA_EXPLORER_PAGE_SIZE, q: search || undefined })
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) setRowsError(err instanceof ApiError ? err.message : "Failed to load rows.");
      })
      .finally(() => {
        if (!cancelled) setRowsLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [active, headers, selectedTable, search, page]);

  function formatCell(value: unknown): string {
    if (value === null || value === undefined) return "—";
    if (typeof value === "boolean") return value ? "Yes" : "No";
    if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}([T ]\d{2}:\d{2}:\d{2})?/.test(value)) {
      const d = new Date(value);
      if (!Number.isNaN(d.getTime())) {
        return value.length > 10 ? d.toLocaleString() : d.toLocaleDateString();
      }
    }
    return String(value);
  }

  if (tablesError) {
    return <p className="mt-4 text-sm text-red-600">{tablesError}</p>;
  }
  if (!tables) {
    return <p className="mt-4 text-sm text-slate-500">Loading tables…</p>;
  }

  const totalPages = data ? Math.max(1, Math.ceil(data.total / DATA_EXPLORER_PAGE_SIZE)) : 1;

  return (
    <div className="mt-4">
      <div className="flex flex-wrap items-end gap-3">
        <Field label="Table">
          <select
            value={selectedTable}
            onChange={(e) => {
              setSelectedTable(e.target.value);
              setPage(1);
            }}
            className={selectCls}
            style={{ borderColor: "var(--dt-border-medium)" }}
            aria-label="Data Explorer table"
          >
            {tables.map((t) => (
              <option key={t.key} value={t.key}>
                {t.label}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Search">
          <input
            type="search"
            value={search}
            onChange={(e) => {
              setSearch(e.target.value);
              setPage(1);
            }}
            placeholder="Search…"
            aria-label="Search Data Explorer rows"
            className="w-56 dt-control"
            style={{ borderColor: "var(--dt-border-medium)" }}
          />
        </Field>
        {data && (
          <p className="pb-1.5 text-xs text-slate-500">
            {data.total} row{data.total === 1 ? "" : "s"} total
          </p>
        )}
      </div>

      {rowsError && <p className="mt-3 text-sm text-red-600">{rowsError}</p>}

      {rowsLoading && !data ? (
        <p className="mt-4 text-sm text-slate-500">Loading rows…</p>
      ) : data ? (
        <>
          <div className="mt-3 max-w-full overflow-x-auto rounded-lg border" style={{ borderColor: "var(--dt-border-base)" }}>
            <table className="w-full text-left text-sm">
              <thead style={{ background: "var(--dt-surface-50)" }}>
                <tr>
                  {data.columns.map((col) => (
                    <th key={col.key} className="px-4 py-2 whitespace-nowrap">
                      {col.label}
                      {col.diagnostic && <span className="ml-1 text-[10px] font-normal text-slate-400">(diagnostic)</span>}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.rows.length === 0 ? (
                  <tr>
                    <td colSpan={data.columns.length} className="px-4 py-4 text-center text-slate-500">
                      No rows found.
                    </td>
                  </tr>
                ) : (
                  data.rows.map((row, ri) => (
                    <tr key={ri} className="border-t" style={{ borderColor: "var(--dt-border-base)" }}>
                      {data.columns.map((col) => (
                        <td key={col.key} className="px-4 py-2 whitespace-nowrap">
                          {formatCell(row[col.key])}
                        </td>
                      ))}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="mt-3 flex items-center gap-3">
            <button
              type="button"
              className={selectCls}
              disabled={page <= 1 || rowsLoading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              Previous
            </button>
            <span className="text-xs text-slate-500">
              Page {data.page} of {totalPages}
            </span>
            <button
              type="button"
              className={selectCls}
              disabled={page >= totalPages || rowsLoading}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              Next
            </button>
          </div>
        </>
      ) : null}
    </div>
  );
}
