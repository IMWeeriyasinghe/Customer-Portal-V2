"use client";

import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useAuthContext } from "@/lib/AuthContext";
import { useMe } from "@/lib/MeContext";
import {
  api,
  ApiError,
  hasAnyManagementPermission,
  hasAnyPermission,
  hasPermission,
  PERMISSIONS,
  type AdminClient,
  type AdminEmployee,
  type AdminUser,
  type AdminUserDetail,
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
import { useMutation } from "@/lib/useMutation";
import {
  ByRoleView,
  destructiveOutlineBtnCls,
  neutralOutlineBtnCls,
  primaryBtnCls,
  RoleBadges,
  rowPrimaryBtnCls,
  USERS_PAGE_SIZE,
  UserRoleEditor,
} from "./admin/adminShared";
import { AnnouncementsSection } from "./admin/AnnouncementsSection";
import { ImpersonationSection } from "./admin/ImpersonationSection";
import { PreassignmentsSection } from "./admin/PreassignmentsSection";
import { RelationshipsSection } from "./admin/RelationshipsSection";
import { TeamAssignmentsSection } from "./admin/TeamAssignmentsSection";
import { AuditHistorySection } from "./admin/AuditHistorySection";
import { DataExplorerSection } from "./admin/DataExplorerSection";
import { DerivedAccessSection } from "./admin/DerivedAccessSection";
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
import { ManagementLoader, type LoadStage } from "./admin/ManagementLoader";
import { OverviewSection } from "./admin/OverviewSection";
import { RetentionPanel } from "./admin/RetentionPanel";
import { SyncHistoryPanel } from "./admin/SyncHistoryPanel";
import { AuthErrorState } from "./AuthErrorState";
// (Combobox now used only by the extracted section components)
import { Pagination } from "./ui/Pagination";
import { Avatar } from "./ui/Avatar";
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
  // `access` also opens for a Portal Operations Manager (derived_access.*) so
  // they can reach the Derived Access sub-section; the Users / Relationships
  // sub-sections stay independently gated on access.manage in their own markup.
  access: [PERMISSIONS.accessManage, PERMISSIONS.derivedAccessView, PERMISSIONS.derivedAccessManage],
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
  // Per-row mutation state (inline spinner / disable / error+retry) for the
  // Users table: activate/deactivate and the function-role editor.
  const userMut = useMutation();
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
  const [syncReloadKey, setSyncReloadKey] = useState(0);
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
      { key: "employees", label: "employees", needs: [PERMISSIONS.accessManage, PERMISSIONS.teamAssignmentsManage], categories: ["access", "team"], run: () => api.listAdminEmployees(headers), apply: (v) => setEmployees(v as AdminEmployee[]) },
      { key: "relationships", label: "relationships", needs: PERMISSIONS.accessManage, categories: ["access", "team"], run: () => api.listRelationships(headers), apply: (v) => setRelationships(v as Relationship[]) },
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

  /** Safe confirmation prompt before a destructive/consequential action - never fires the action silently. */
  function confirmedAction(
    message: string,
    action: () => Promise<unknown>,
    keys?: readonly string[],
  ) {
    if (!window.confirm(message)) return;
    runAction(action, keys);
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
        setSyncReloadKey((k) => k + 1);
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
                                disabled={userMut.isPendingId(u.id)}
                                onClick={() => {
                                  if (
                                    !window.confirm(
                                      u.is_active
                                        ? `Deactivate ${u.email}? They will immediately lose the ability to sign in.`
                                        : `Reactivate ${u.email}?`,
                                    )
                                  )
                                    return;
                                  userMut.run(
                                    u.id,
                                    () => api.patchUserActive(headers, u.id, !u.is_active),
                                    {
                                      onSuccess: (updated) => {
                                        setUsers((prev) =>
                                          prev.map((x) => (x.id === updated.id ? updated : x)),
                                        );
                                        bumpOverview();
                                      },
                                    },
                                  );
                                }}
                                className={u.is_active ? destructiveOutlineBtnCls : neutralOutlineBtnCls}
                              >
                                {userMut.isPendingId(u.id)
                                  ? u.is_active
                                    ? "Deactivating…"
                                    : "Activating…"
                                  : u.is_active
                                    ? "Deactivate"
                                    : "Activate"}
                              </button>
                              {userMut.error?.id === u.id && (
                                <span
                                  className="text-xs"
                                  style={{ color: "var(--dt-brand-red)" }}
                                  role="alert"
                                >
                                  {userMut.error.message}{" "}
                                  <button
                                    type="button"
                                    className="underline"
                                    onClick={() =>
                                      userMut.run(
                                        u.id,
                                        () => api.patchUserActive(headers, u.id, !u.is_active),
                                        {
                                          onSuccess: (updated) => {
                                            setUsers((prev) =>
                                              prev.map((x) => (x.id === updated.id ? updated : x)),
                                            );
                                            bumpOverview();
                                          },
                                        },
                                      )
                                    }
                                  >
                                    Retry
                                  </button>
                                </span>
                              )}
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
                            onChanged={(roles) => {
                              const rolesList = [...roles];
                              setUsers((prev) =>
                                prev.map((x) =>
                                  x.id === u.id
                                    ? {
                                        ...x,
                                        roles: rolesList,
                                        is_portal_admin: roles.has("portal_administrator"),
                                      }
                                    : x,
                                ),
                              );
                              bumpOverview();
                              // If the admin edited their own roles, refresh
                              // /me so the nav + Overview reflect the change
                              // without a full-page reload.
                              if (me?.user_id === u.id) refetchMe();
                            }}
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
      <RelationshipsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-relationships"]}
        headers={headers}
        users={users}
        clients={clients}
        relationships={relationships}
        setRelationships={setRelationships}
        runAction={runAction}
      />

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
      <TeamAssignmentsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-team"]}
        headers={headers}
        users={users}
        employees={employees}
        relationships={relationships}
        runAction={runAction}
        teamKeys={MUTATION_KEYS.team}
      />

      {/* ---------------- Portal preassignments ---------------- */}
      <PreassignmentsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-preassignments"]}
        headers={headers}
        clients={clients}
        preassignments={preassignments}
        runAction={runAction}
        confirmedAction={confirmedAction}
        preassignmentKeys={MUTATION_KEYS.preassignments}
      />

      {/* ---------------- Announcements ---------------- */}
      <AnnouncementsSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-announcements"]}
        headers={headers}
        announcements={announcements}
        setAnnouncements={setAnnouncements}
        runAction={runAction}
        confirmedAction={confirmedAction}
        announcementKeys={MUTATION_KEYS.announcements}
        onError={setActionError}
      />

      {/* ---------------- Impersonation (audited view-as) ---------------- */}
      <ImpersonationSection
        hidden={activeCategory !== SECTION_CATEGORY["admin-viewas"]}
        headers={headers}
        viewAsCandidates={viewAsCandidates}
        activeViewAsSession={activeViewAsSession}
        setActiveViewAsSession={setActiveViewAsSession}
        setViewAsKey={setViewAsKey}
        runAction={runAction}
        onNavigateHome={() => router.push("/")}
      />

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

        <SyncHistoryPanel
          headers={headers}
          active={activeCategory === SECTION_CATEGORY["admin-sync"]}
          reloadKey={syncReloadKey}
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
        {hasPermission(me, PERMISSIONS.securityAuditView) && (
          <RetentionPanel
            headers={headers}
            canEdit={me?.roles?.includes("portal_administrator") ?? false}
          />
        )}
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

