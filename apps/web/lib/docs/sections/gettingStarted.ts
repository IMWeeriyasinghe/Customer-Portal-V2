import type { DocSection } from "../types";

export const GETTING_STARTED_SECTIONS: readonly DocSection[] = [
  {
    id: "dashboard",
    title: "Dashboard",
    summary: "Your home base - a quick summary of activity across your clients.",
    category: "getting-started",
    route: "/",
    keywords: ["home", "landing page", "announcements", "news"],
    content: [
      "The Dashboard is the first page you see after signing in. It shows a quick summary of what's happening across the clients you have visibility over, plus the latest Portal announcements in a rotating hero panel.",
    ],
    steps: [
      "Sign in - the Dashboard is always the landing page.",
      "Read the hero panel for the latest announcement; use the dots beneath it to step through older ones manually.",
      "Use the summary tiles to jump straight to Assigned Team, Leave, or Calendar.",
    ],
    notes: ["What appears on the Dashboard (counts, tiles) reflects only what you're actually authorized to see - it never shows totals for clients outside your scope."],
    scenarios: ["You sign in each morning and want a one-glance summary before diving into a specific client's details."],
    relatedSectionIds: ["assigned-team"],
    sortOrder: 1,
  },
  {
    id: "assigned-team",
    title: "Assigned Team",
    summary: "Everyone you have visibility over, in one searchable, sortable list.",
    category: "getting-started",
    route: "/staff",
    keywords: ["staff", "employees", "team directory", "search employee"],
    content: [
      "Assigned Team lists everyone you currently have visibility over. Search by name or email, sort any column, and click a row to open that person's detail panel (contact info, client assignment, leave history).",
      "What you see here depends on your role: a Client User sees their own client's team, a Client Manager sees their scoped team (client-wide or the specific people assigned to them), and Diji CS sees every client they're assigned to.",
    ],
    steps: [
      "Open Assigned Team from the sidebar.",
      "Type a name or email into the search box to narrow the list, or use the client filter if you have more than one.",
      "Click any row to expand the detail panel.",
    ],
    notes: ["A Team-Scoped Client Manager only sees the specific employees assigned to them in Team Assignments, not their whole client - if someone is missing, check with your Portal Admin whether a Team Assignment is needed."],
    scenarios: ["Looking up a specific employee's manager or client before raising a question with them."],
    relatedSectionIds: ["team-assignments", "dashboard"],
    sortOrder: 2,
  },
  {
    id: "leave",
    title: "Leave",
    summary: "Current leave balances and year-to-date usage, synced from BambooHR.",
    category: "leave",
    route: "/leave",
    keywords: ["leave balance", "time off", "pto", "vacation", "bamboohr"],
    content: [
      "The Leave page shows current balances and year-to-date usage for the people you can see, synced from BambooHR on the Portal's regular sync schedule.",
      "Use the client filter and search box to narrow a long list, and export the currently-visible rows to CSV from the toolbar for offline reporting.",
    ],
    steps: [
      "Open Leave from the sidebar.",
      "Optionally filter by client, or search by name.",
      "Click \"Export Leave Balances\" to download the visible rows as CSV.",
    ],
    notes: ["Balances reflect the last successful BambooHR sync, not a live query - if a figure looks stale, check when the last Data Synchronization run completed."],
    limitations: ["Leave requests themselves (approving/rejecting) are managed in BambooHR, not in the Portal - the Portal is a read view of balances and history."],
    relatedSectionIds: ["assigned-team"],
    sortOrder: 3,
  },
  {
    id: "calendar",
    title: "Calendar",
    summary: "Public holidays and approved leave laid out by month.",
    category: "getting-started",
    route: "/calendar",
    keywords: ["holidays", "public holiday", "team availability"],
    content: [
      "Calendar lays out public holidays and approved leave by month, so you can plan around team availability at a glance - useful before scheduling a meeting or deadline.",
    ],
    scenarios: ["Checking whether a given week has reduced team availability before committing to a delivery date."],
    sortOrder: 4,
  },
];
