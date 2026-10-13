import { PERMISSIONS } from "../../api";
import type { DocSection } from "../types";

export const TEAM_ACCESS_SECTIONS: readonly DocSection[] = [
  {
    id: "access-lookup",
    title: "Access Lookup",
    category: "team-access",
    route: "/admin?tab=team",
    applicability: { requiresAnyPermission: [PERMISSIONS.accessLookupView] },
    content: [
      "Access Lookup lets you check exactly who can see a given employee, and why - which relationship or assignment is granting that visibility.",
      "Useful for answering 'why can't this manager see this person' or confirming a visibility change actually took effect.",
    ],
    sortOrder: 1,
  },
  {
    id: "team-assignments",
    title: "Team Assignments",
    category: "team-access",
    route: "/admin?tab=team",
    applicability: { requiresAnyPermission: [PERMISSIONS.teamAssignmentsView, PERMISSIONS.teamAssignmentsManage] },
    content: [
      "Team Assignments connects employees to team-scoped Client Managers, so a Manager with TEAM_SCOPED visibility sees only the people explicitly assigned to them, not their whole client.",
      "An assignment affects only that one record - removing it doesn't touch the employee's underlying client relationship.",
    ],
    sortOrder: 2,
  },
  {
    id: "team-exclusions",
    title: "Exclusions",
    category: "team-access",
    route: "/admin?tab=team",
    applicability: { requiresAnyPermission: [PERMISSIONS.teamAssignmentsManageExclusions] },
    content: [
      "Exclusions let you remove one specific employee from a manager's visibility without changing anything else about their assignment - useful for a sensitive case-by-case restriction.",
      "A restored exclusion returns the employee to exactly the visibility they had before.",
    ],
    sortOrder: 3,
  },
];
