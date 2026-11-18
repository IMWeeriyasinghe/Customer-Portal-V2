import { clientServiceClientIds, type ClientServiceKey, type Me } from "@/lib/api";

export interface NavItem {
  href: string;
  label: string;
  /** Plain emoji, matching legacy's nav icon convention (docs/qa/CORE_UI_PARITY.md "Application shell"). */
  icon: string;
  /**
   * Shown only when the caller holds at least one Management permission
   * (RBAC - architecture plan §8). Replaces the old boolean `adminOnly`:
   * the "/admin" area is no longer Portal-Admin-only, it is visible to any
   * delegated Management role (Content Editor, Operations Manager, ...).
   */
  managementOnly?: boolean;
  /**
   * Shown only when /api/v1/me reports at least one Client Service the
   * (View-As-aware) identity is eligible for. The API applies the same rule
   * on every Client Services endpoint, so hiding here is cosmetic only.
   */
  clientServicesOnly?: boolean;
  /**
   * Sub-entries rendered indented beneath this item (expanded sidebar and
   * mobile drawer). Each is shown only when /api/v1/me reports that service
   * for the identity - see visibleNavChildren().
   */
  children?: NavChild[];
}

export interface NavChild {
  href: string;
  label: string;
  /** Omitted for entries every holder of the parent sees (e.g. the hub overview). */
  service?: ClientServiceKey;
}

/**
 * Legacy live nav order/labels (Home.en-US.webpage.custom_javascript.js
 * `tabs` array, docs/qa/CORE_UI_PARITY.md): Dashboard, "Assigned Team", Leave,
 * Calendar, then an admin-only divider + Admin. The visible label is
 * "Assigned Team" in legacy even though the route/section id is
 * "AssignedStaff" - V2 keeps its own established route (/staff) and page
 * heading ("Assigned Staff", a deliberate prior-pass choice) but follows
 * the legacy nav *label* here per this pass's explicit instruction to use
 * the terminology confirmed from legacy evidence.
 */
export const NAV_ITEMS: NavItem[] = [
  { href: "/", label: "Dashboard", icon: "🏠" },
  { href: "/staff", label: "Assigned Team", icon: "👥" },
  { href: "/leave", label: "Leave", icon: "🏖️" },
  { href: "/calendar", label: "Calendar", icon: "📆" },
  {
    href: "/services",
    label: "Client Services",
    icon: "🧰",
    clientServicesOnly: true,
    children: [
      { href: "/services", label: "Overview" },
      { href: "/services/brochures", label: "Brochures & Documents", service: "brochures" },
      { href: "/services/merchandise", label: "Merchandise Requests", service: "merchandise" },
    ],
  },
  { href: "/admin", label: "Management", icon: "⚙️", managementOnly: true },
];

export function isNavItemActive(pathname: string | null, href: string): boolean {
  if (!pathname) return false;
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}

/** A parent with sub-entries is "current" only on its own page; its children own their routes. */
export function isNavParentActive(pathname: string | null, item: NavItem): boolean {
  return item.children?.length ? false : isNavItemActive(pathname, item.href);
}

/** The sub-entries this identity may use (same /me eligibility the API enforces). */
export function visibleNavChildren(item: NavItem, me: Me | null | undefined): NavChild[] {
  return (item.children ?? []).filter(
    (child) => !child.service || clientServiceClientIds(me, child.service).length > 0,
  );
}

/** A grouped item is expanded automatically on any of its own routes. */
export function isInNavSection(pathname: string | null, item: NavItem): boolean {
  return isNavItemActive(pathname, item.href);
}
