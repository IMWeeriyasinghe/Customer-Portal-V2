import { PERMISSIONS } from "../../api";
import type { DocSection } from "../types";

export const TEAM_ACCESS_SECTIONS: readonly DocSection[] = [
  {
    id: "access-lookup",
    title: "Access Lookup",
    summary: "Check exactly who can see a given employee, and why.",
    category: "team-access",
    route: "/admin?tab=team",
    applicability: { requiresAnyPermission: [PERMISSIONS.accessLookupView] },
    keywords: ["who can see", "visibility check", "why can't I see"],
    content: [
      "Access Lookup lets an admin check exactly who can see a given employee, and which relationship or assignment is granting that visibility - a Client relationship, a Team Assignment, or a derived Business Partner grant.",
    ],
    steps: [
      "Open Management → Team Assignments → Access Lookup.",
      "Search for the employee by name or email.",
      "Review the list of people who can currently see them, and the source of each grant.",
    ],
    scenarios: [
      "A manager reports they can't see someone who should be on their team - Access Lookup shows whether the gap is a missing Team Assignment or a genuinely different client.",
      "Confirming a visibility change (e.g. a new Team Assignment) actually took effect.",
    ],
    images: [{ src: "/docs/screenshots/access-lookup.png", alt: "Access Lookup panel within Team Assignments", caption: "Access Lookup" }],
    relatedSectionIds: ["team-assignments", "team-exclusions"],
    sortOrder: 1,
  },
  {
    id: "team-assignments",
    title: "Team Assignments",
    summary: "Connect specific employees to team-scoped Client Managers.",
    category: "team-access",
    route: "/admin?tab=team",
    applicability: { requiresAnyPermission: [PERMISSIONS.teamAssignmentsView, PERMISSIONS.teamAssignmentsManage] },
    keywords: ["team scoped manager", "visibility", "assign employee to manager"],
    content: [
      "Team Assignments connects employees to team-scoped Client Managers, so a Manager with TEAM_SCOPED visibility sees only the people explicitly assigned to them, not their whole client.",
      "A client-wide Manager doesn't need Team Assignments at all - they already see every employee at their client by definition.",
    ],
    steps: [
      "Open Management → Team Assignments.",
      "Pick the Team-Scoped Manager you want to configure.",
      "Add or remove employees from their assigned team using the picker.",
    ],
    notes: ["An assignment affects only that one record - removing it doesn't touch the employee's underlying client relationship, only this manager's visibility into them."],
    scenarios: ["Onboarding a new Team-Scoped Manager and giving them visibility into their specific direct reports, not the entire client."],
    images: [{ src: "/docs/screenshots/team-assignments.png", alt: "Team Assignments tab", caption: "The Team Assignments screen" }],
    relatedSectionIds: ["access-lookup", "team-exclusions", "assigned-team"],
    sortOrder: 2,
  },
  {
    id: "team-exclusions",
    title: "Exclusions",
    summary: "Remove one specific employee from a manager's visibility.",
    category: "team-access",
    route: "/admin?tab=team",
    applicability: { requiresAnyPermission: [PERMISSIONS.teamAssignmentsManageExclusions] },
    keywords: ["hide employee", "remove visibility", "restrict manager"],
    content: [
      "Exclusions let you remove one specific employee from a manager's visibility without changing anything else about their assignment or client relationship - useful for a sensitive, case-by-case restriction.",
    ],
    steps: ["Open the manager's Team Assignments entry.", "Find the employee and choose Hide.", "Restore at any time from the same screen - it returns exactly the visibility they had before."],
    limitations: ["An exclusion only affects the one manager/employee pair it's applied to - it doesn't change anyone else's visibility of that employee."],
    relatedSectionIds: ["team-assignments", "access-lookup"],
    sortOrder: 3,
  },
];
