/**
 * Maps the current page to Help feature ids, used only to rank suggestions.
 * The API ignores any id the viewer cannot access, so this grants nothing.
 */
const MANAGEMENT_TABS: Record<string, string[]> = {
  overview: ["management-overview"],
  access: ["access-lookup", "users", "relationships", "effective-access", "derived-access"],
  team: ["team-assignments", "preassignments"],
  invitations: ["eligible-recipients", "invitation-history"],
  impersonation: ["impersonation"],
  content: ["dashboard-content"],
  documents: ["client-documents"],
  catalogue: ["merchandise-catalogue"],
  merchandise: ["merchandise-admin", "merchandise-settings"],
  sync: ["data-sync"],
  explorer: ["data-explorer"],
  audit: ["audit-log", "audit-retention"],
};

const INVITATION_TABS: Record<string, string> = {
  eligible: "eligible-recipients",
  history: "invitation-history",
  controls: "delivery-controls",
  test: "delivery-test",
};

/** Sub-tab parameter and its feature for each value, per Management tab. */
const SUBTABS: Record<string, { param: string; features: Record<string, string> }> = {
  access: {
    param: "acctab",
    features: {
      lookup: "access-lookup",
      users: "users",
      relationships: "relationships",
      effective: "effective-access",
      derived: "derived-access",
    },
  },
  team: { param: "teamtab", features: { assignments: "team-assignments", preassignments: "preassignments" } },
  invitations: { param: "invtab", features: INVITATION_TABS },
  merchandise: { param: "merchtab", features: { requests: "merchandise-admin", settings: "merchandise-settings" } },
  audit: { param: "audittab", features: { events: "audit-log", retention: "audit-retention" } },
};

const PAGES: Record<string, string[]> = {
  "/": ["dashboard"],
  "/staff": ["assigned-team"],
  "/leave": ["leave"],
  "/calendar": ["calendar"],
  "/services": ["client-services", "brochures", "merchandise"],
  "/services/brochures": ["brochures"],
  "/whats-new": ["whats-new"],
  "/help": ["help-centre"],
};

export function contextFeatureIds(pathname: string | null, search: string): string[] {
  const params = new URLSearchParams(search);
  if (pathname === "/admin") {
    const tab = params.get("tab") ?? "overview";
    const subtab = SUBTABS[tab];
    const feature = subtab?.features[params.get(subtab.param) ?? ""];
    return feature ? [feature] : (MANAGEMENT_TABS[tab] ?? []);
  }
  if (pathname === "/services/merchandise") {
    return [params.get("tab") === "requests" ? "my-requests" : "merchandise"];
  }
  return PAGES[pathname ?? ""] ?? [];
}

/** Only fixed in-portal paths are ever followed, even though they come from our own API. */
export function isPortalPath(href: string): boolean {
  return href.startsWith("/") && !href.startsWith("//") && !href.includes("\\");
}
