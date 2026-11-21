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
  /** The What's New entry (2.23.0): always shown to signed-in users, with a "New" badge while unread announcements exist. */
  whatsNew?: boolean;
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
  // A single link: individual services are reached through the /services
  // hub cards, and the item stays highlighted on every /services/* route.
  { href: "/services", label: "Client Services", icon: "🧰", clientServicesOnly: true },
  // Last item of the main group, before the Management divider.
  { href: "/whats-new", label: "What's New", icon: "✨", whatsNew: true },
  { href: "/admin", label: "Management", icon: "⚙️", managementOnly: true },
];

export function isNavItemActive(pathname: string | null, href: string): boolean {
  if (!pathname) return false;
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}
