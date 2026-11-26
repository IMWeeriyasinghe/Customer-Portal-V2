// @vitest-environment node
import { describe, it, expect } from "vitest";
import { readFileSync } from "fs";
import { join } from "path";
import { ALL_TOURS } from "@/lib/tours/definitions";

const ROOT = join(__dirname, "..");

/**
 * Static target-existence check (round 3's "no missing features"
 * requirement §9): every `target` a shipped tour step references must
 * actually exist as a `data-tour` value somewhere in the app source -
 * literal attributes (grepped directly) plus the two known
 * dynamically-generated sources (Sidebar's per-nav-item map, AdminView's
 * per-category-tab template). Runs as plain Node `fs` reads - no jsdom,
 * no component render, so it can't be derailed by this sandbox's
 * jsdom-related worker instability, and it fails loudly (not silently)
 * the moment a tour step's target no longer exists anywhere.
 */
function literalDataTourTargets(): Set<string> {
  const files = [
    "components/StaffTable.tsx",
    "components/DashboardView.tsx",
    "components/LeaveView.tsx",
    "components/shell/UserMenu.tsx",
    "components/admin/AccessLookupSection.tsx",
    "components/admin/TeamAssignmentsSection.tsx",
    "components/admin/InvitationsSection.tsx",
  ];
  const targets = new Set<string>();
  for (const file of files) {
    const src = readFileSync(join(ROOT, file), "utf-8");
    for (const m of src.matchAll(/data-tour="([a-zA-Z0-9_-]+)"/g)) {
      targets.add(m[1]);
    }
  }
  return targets;
}

/** Sidebar.tsx's DATA_TOUR_BY_HREF map is template-interpolated at render time, so it won't show up in the literal grep above - read its values directly. */
function sidebarNavTargets(): Set<string> {
  const src = readFileSync(join(ROOT, "components/shell/Sidebar.tsx"), "utf-8");
  const block = src.match(/DATA_TOUR_BY_HREF[^{]*\{([\s\S]*?)\};/);
  if (!block) throw new Error("DATA_TOUR_BY_HREF block not found in Sidebar.tsx - has it been renamed?");
  const targets = new Set<string>();
  for (const m of block[1].matchAll(/"([a-zA-Z0-9_-]+)",?\s*$/gm)) {
    targets.add(m[1]);
  }
  return targets;
}

/** AdminView.tsx's category tabs render data-tour={`admin-${c.id}`} - derive the set from ADMIN_CATEGORIES' own ids rather than hardcoding them. */
function adminTabTargets(): Set<string> {
  const src = readFileSync(join(ROOT, "components/AdminView.tsx"), "utf-8");
  const block = src.match(/const ADMIN_CATEGORIES = \[([\s\S]*?)\n\];/);
  if (!block) throw new Error("ADMIN_CATEGORIES block not found in AdminView.tsx - has it been renamed/restructured?");
  const targets = new Set<string>();
  for (const m of block[1].matchAll(/id:\s*"([a-zA-Z0-9_-]+)"/g)) {
    targets.add(`admin-${m[1]}`);
  }
  return targets;
}

const ALL_KNOWN_TARGETS = new Set<string>([
  ...literalDataTourTargets(),
  ...sidebarNavTargets(),
  ...adminTabTargets(),
]);

describe("tour target coverage - no tour step may reference a target that doesn't exist", () => {
  for (const tour of ALL_TOURS) {
    for (const step of tour.steps) {
      it(`${tour.tour_id} / ${step.id} -> target "${step.target}" exists in source`, () => {
        expect(ALL_KNOWN_TARGETS.has(step.target)).toBe(true);
      });
    }
  }
});

describe("tour route coverage - every step's route points at a route that actually exists", () => {
  const KNOWN_ROUTES = ["/", "/staff", "/leave", "/calendar", "/admin"];
  for (const tour of ALL_TOURS) {
    for (const step of tour.steps) {
      if (!step.route) continue;
      const [path] = step.route.split("?");
      it(`${tour.tour_id} / ${step.id} -> route "${path}" is a real app route`, () => {
        expect(KNOWN_ROUTES).toContain(path);
      });
    }
  }
});
