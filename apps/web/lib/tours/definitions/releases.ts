import { PERMISSIONS } from "../../api";
import type { TourDefinition } from "../types";

export const RELEASE_2_10_0_TEAM_VISIBILITY: TourDefinition = {
  tour_id: "release-2.10.0-team-visibility",
  title: "What's new: Team Visibility controls",
  type: "release",
  introduced_in: "2.10.0",
  releasedAt: "2026-09-15",
  category: "whats-new",
  applicability: { requiresAnyPermission: [PERMISSIONS.accessLookupView, PERMISSIONS.teamAssignmentsView] },
  steps: [
    {
      id: "intro",
      route: "/admin?tab=team",
      target: "nav-management",
      heading: "What's new in Team Visibility",
      body: "A quick look at the new tools for seeing - and adjusting - who can see which employees.",
      placement: "right",
    },
    {
      id: "access-lookup",
      route: "/admin?tab=team",
      target: "access-lookup",
      heading: "Access Lookup",
      body: "Look up exactly who can see a given employee, and why.",
      placement: "bottom",
      learnMoreSectionId: "access-lookup",
    },
    {
      id: "team-assignments",
      route: "/admin?tab=team",
      target: "team-assignments",
      heading: "Team Assignments",
      body: "Review manager-to-team visibility in one place.",
      placement: "bottom",
      learnMoreSectionId: "team-assignments",
    },
    {
      id: "team-assignments-exclusions",
      route: "/admin?tab=team",
      target: "team-assignments-exclusions",
      heading: "Exclusions",
      body: "Remove a specific employee from a manager's visibility without changing their underlying assignment.",
      placement: "bottom",
      permission: { any: [PERMISSIONS.teamAssignmentsManageExclusions] },
      learnMoreSectionId: "team-exclusions",
    },
  ],
};

export const RELEASE_2_13_0_ENTRA_DIRECTORY_MATCH: TourDefinition = {
  tour_id: "release-2.13.0-entra-directory-match",
  title: "What's new: Entra Directory Match",
  type: "release",
  introduced_in: "2.13.0",
  releasedAt: "2026-10-12",
  category: "whats-new",
  applicability: { requiresAnyPermission: [PERMISSIONS.portalInvitationsManage] },
  steps: [
    {
      id: "intro",
      route: "/admin?tab=invitations",
      target: "nav-management",
      heading: "What's new: Entra Directory Match",
      body: "Portal Invitations can now check Microsoft Entra directly to confirm a recipient's identity before you send them an invitation.",
      placement: "right",
    },
    {
      id: "refresh-directory",
      route: "/admin?tab=invitations",
      target: "invitations-refresh-directory",
      heading: "Refresh directory",
      body: "Checks Microsoft Entra for current identities on demand. A scheduled sync also runs automatically, so this is for when you need up-to-the-minute data right now.",
      placement: "bottom",
      learnMoreSectionId: "entra-match",
    },
    {
      id: "entra-match-filter",
      route: "/admin?tab=invitations",
      target: "invitations-entra-match-filter",
      heading: "Entra match states",
      body: "Matched by ID is the strongest signal; Matched by email is a fallback. Not checked means the directory has never synced since this person appeared - it's never shown as a false None. None means a sync genuinely found no match for them.",
      placement: "bottom",
      learnMoreSectionId: "entra-match",
    },
  ],
};

export const RELEASE_2_14_0_PRODUCT_TOURS_HELP: TourDefinition = {
  tour_id: "release-2.14.0-product-tours-help",
  title: "What's new: Product Tours / Help",
  type: "release",
  introduced_in: "2.14.0",
  releasedAt: "2026-10-13",
  category: "whats-new",
  steps: [
    {
      id: "intro",
      route: "/",
      target: "nav-dashboard",
      heading: "Introducing Product Tours / Help",
      body: "Guided, step-by-step walkthroughs for the Portal's features, plus a full searchable User Guide - find both from the user menu, any time.",
      placement: "right",
    },
    {
      id: "find-it",
      route: "/",
      target: "user-menu-product-tours",
      heading: "Where to find it",
      body: "Open your profile menu and choose \"Product Tours / Help\" - every guided tour and User Guide section you're eligible for, grouped by area. Completing or skipping a tour only stops it being auto-offered again; it stays here permanently for replay.",
      placement: "bottom",
      learnMoreSectionId: "product-tours-help",
    },
  ],
};

export const RELEASE_TOURS: readonly TourDefinition[] = [
  RELEASE_2_10_0_TEAM_VISIBILITY,
  RELEASE_2_13_0_ENTRA_DIRECTORY_MATCH,
  RELEASE_2_14_0_PRODUCT_TOURS_HELP,
];
