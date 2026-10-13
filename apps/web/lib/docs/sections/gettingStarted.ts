import type { DocSection } from "../types";

export const GETTING_STARTED_SECTIONS: readonly DocSection[] = [
  {
    id: "dashboard",
    title: "Dashboard",
    category: "getting-started",
    route: "/",
    content: [
      "The Dashboard is your home base. It shows a quick summary of what's happening across the clients you have visibility over, plus the latest Portal announcements.",
      "Announcements rotate through a hero panel - use the dots beneath it to step through them manually.",
    ],
    sortOrder: 1,
  },
  {
    id: "assigned-team",
    title: "Assigned Team",
    category: "getting-started",
    route: "/staff",
    content: [
      "Assigned Team lists everyone you currently have visibility over. Search by name or email, and click any row to open their detail panel.",
      "What you see here depends on your role: a Client User sees their own client's team, a Client Manager sees their scoped team, and Diji CS sees every client they're assigned to.",
    ],
    sortOrder: 2,
  },
  {
    id: "leave",
    title: "Leave",
    category: "leave",
    route: "/leave",
    content: [
      "The Leave page shows current balances and year-to-date usage for the people you can see, synced from BambooHR.",
      "Use the client filter and search box to narrow a long list, and export the visible rows to CSV from the toolbar.",
    ],
    sortOrder: 3,
  },
  {
    id: "calendar",
    title: "Calendar",
    category: "getting-started",
    route: "/calendar",
    content: [
      "Calendar lays out public holidays and approved leave by month, so you can plan around team availability at a glance.",
    ],
    sortOrder: 4,
  },
];
