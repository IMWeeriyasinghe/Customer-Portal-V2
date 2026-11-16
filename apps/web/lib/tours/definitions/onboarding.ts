import type { TourDefinition, TourStep } from "../types";

// Shared by every onboarding tour - every target here is reachable by
// baseline permissions alone, so no step.permission predicate is needed.
const BASELINE_STEPS: readonly TourStep[] = [
  { id: "nav-dashboard", route: "/", target: "nav-dashboard", heading: "Dashboard", body: "Your home base - a quick summary of what's happening across your clients.", placement: "right", learnMoreSectionId: "dashboard" },
  { id: "dashboard-hero", route: "/", target: "dashboard-hero", heading: "What's new", body: "Announcements and release notes show up here first.", placement: "bottom" },
  { id: "nav-staff", route: "/staff", target: "nav-staff", heading: "Assigned Team", body: "Everyone you have visibility over, in one searchable list.", placement: "right", learnMoreSectionId: "assigned-team" },
  { id: "staff-table", route: "/staff", target: "staff-table", heading: "Team directory", body: "Click any row for contact details, client assignment, and leave history.", placement: "top" },
  { id: "nav-leave", route: "/leave", target: "nav-leave", heading: "Leave", body: "Balances and requests for the people you can see.", placement: "right", learnMoreSectionId: "leave" },
  { id: "leave-balances", route: "/leave", target: "leave-balances", heading: "Leave balances", body: "Current balance and leave taken in hours, kept in sync from BambooHR. Click a row for accrued, scheduled and available figures.", placement: "top" },
  { id: "nav-calendar", route: "/calendar", target: "nav-calendar", heading: "Calendar", body: "Public holidays and approved leave laid out by month.", placement: "right", learnMoreSectionId: "calendar" },
];

function finishStep(id: string): TourStep {
  return {
    id,
    target: "user-menu-product-tours",
    heading: "You're all set",
    body: "Revisit this tour, or find anything new, any time from Product Tours in the menu up top.",
    placement: "bottom",
  };
}

export const ONBOARDING_CLIENT_USER: TourDefinition = {
  tour_id: "onboarding-client-user",
  title: "Welcome to the Customer Portal",
  type: "onboarding",
  introduced_in: "2.14.0",
  category: "getting-started",
  applicability: { assignmentTypes: ["CLIENT_USER"] },
  steps: [...BASELINE_STEPS, finishStep("finish-client-user")],
};

export const ONBOARDING_CLIENT_MANAGER: TourDefinition = {
  tour_id: "onboarding-client-manager",
  title: "Welcome to the Customer Portal",
  type: "onboarding",
  introduced_in: "2.14.0",
  category: "getting-started",
  applicability: { assignmentTypes: ["CLIENT_MANAGER"] },
  // Same shape as the Client User tour - a Manager's distinguishing
  // capability is broader visibility scope over these same baseline
  // screens, not a separate UI surface. No step is inserted here solely
  // to demonstrate permission-based auto-skip (see the plan's final
  // amendment); a genuinely Management-only feature a given Manager also
  // holds belongs in the "team-access" library instead.
  steps: [...BASELINE_STEPS, finishStep("finish-client-manager")],
};

export const ONBOARDING_DIJI_CS: TourDefinition = {
  tour_id: "onboarding-diji-cs",
  title: "Welcome to the Customer Portal",
  type: "onboarding",
  introduced_in: "2.14.0",
  category: "getting-started",
  applicability: { assignmentTypes: ["DIJI_CS"] },
  steps: [
    ...BASELINE_STEPS,
    {
      id: "cross-client-visibility",
      target: "nav-staff",
      heading: "Cross-client visibility",
      body: "As Diji CS you see every client you're assigned to from this same team list - use the client filter to narrow it down.",
      placement: "right",
    },
    finishStep("finish-diji-cs"),
  ],
};

export const ONBOARDING_PORTAL_ADMIN: TourDefinition = {
  tour_id: "onboarding-portal-admin",
  title: "Welcome to the Customer Portal",
  type: "onboarding",
  introduced_in: "2.14.0",
  category: "getting-started",
  applicability: { isPortalAdmin: true },
  steps: [
    ...BASELINE_STEPS,
    { id: "nav-management", route: "/admin", target: "nav-management", heading: "Management", body: "Administration lives here - access control, data sync, invitations, and more.", placement: "right" },
    { id: "admin-overview", route: "/admin?tab=overview", target: "admin-overview", heading: "Overview", body: "A snapshot of the whole portal's current state.", placement: "bottom" },
    { id: "admin-access", route: "/admin?tab=access", target: "admin-access", heading: "Access & Relationships", body: "Who can see what - manage client and user relationships here.", placement: "bottom" },
    { id: "admin-team", route: "/admin?tab=team", target: "admin-team", heading: "Team Assignments", body: "Fine-tune team visibility, including per-manager exclusions.", placement: "bottom" },
    finishStep("finish-portal-admin"),
  ],
};

export const ONBOARDING_TOURS: readonly TourDefinition[] = [
  ONBOARDING_PORTAL_ADMIN,
  ONBOARDING_DIJI_CS,
  ONBOARDING_CLIENT_MANAGER,
  ONBOARDING_CLIENT_USER,
];
