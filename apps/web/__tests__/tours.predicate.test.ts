import { describe, it, expect } from "vitest";
import type { Me } from "@/lib/api";
import { evaluateTourApplicability, resolveEligibleTours, resolveTourSteps } from "@/lib/tours/predicate";
import type { TourDefinition } from "@/lib/tours/types";

function me(overrides: Partial<Me> = {}): Me {
  return {
    user_id: "u1",
    email: "a@example.com",
    display_name: "A",
    is_portal_admin: false,
    client_relationships: [],
    visible_client_count: 0,
    visible_employee_count: 0,
    represented_client_count: 0,
    client_scope_kind: "client",
    is_business_partner: false,
    viewing_as: null,
    roles: [],
    permissions: [],
    ...overrides,
  };
}

// The core proof required by the plan: a step whose permission predicate
// fails must be REMOVED from the sequence entirely (never merely hidden)
// - the resolved length drops, and the step after it becomes adjacent to
// the step before it.
describe("resolveTourSteps - permission removal, not hiding", () => {
  const tour: TourDefinition = {
    tour_id: "test-fixture",
    title: "Fixture",
    type: "onboarding",
    introduced_in: "0.0.0",
    category: "getting-started",
    steps: [
      { id: "s1", target: "t1", heading: "One", body: "b" },
      { id: "s2", target: "t2", heading: "Two", body: "b", permission: { any: ["x.manage"] } },
      { id: "s3", target: "t3", heading: "Three", body: "b" },
    ],
  };

  it("drops the gated step for a viewer lacking the permission", () => {
    const resolved = resolveTourSteps(me(), tour);
    expect(resolved.map((s) => s.id)).toEqual(["s1", "s3"]);
    expect(resolved.length).toBe(2);
  });

  it("keeps all three for a viewer holding the permission", () => {
    const resolved = resolveTourSteps(me({ permissions: ["x.manage"] }), tour);
    expect(resolved.map((s) => s.id)).toEqual(["s1", "s2", "s3"]);
  });
});

describe("evaluateTourApplicability", () => {
  it("matches by assignment type", () => {
    const applicability = { assignmentTypes: ["CLIENT_MANAGER"] as const };
    const manager = me({
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_MANAGER", manager_scope: "CLIENT_WIDE" }],
    });
    const user = me({ client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_USER", manager_scope: null }] });
    expect(evaluateTourApplicability(manager, applicability)).toBe(true);
    expect(evaluateTourApplicability(user, applicability)).toBe(false);
  });

  it("matches a pure Business Partner (zero relationships) only on isBusinessPartner", () => {
    const bp = me({ is_business_partner: true, client_relationships: [] });
    expect(evaluateTourApplicability(bp, { isBusinessPartner: true })).toBe(true);
    expect(evaluateTourApplicability(bp, { assignmentTypes: ["CLIENT_USER"] })).toBe(false);
  });

  it("an admin-only tour is unavailable to a non-admin, and vice versa", () => {
    expect(evaluateTourApplicability(me({ is_portal_admin: true }), { isPortalAdmin: true })).toBe(true);
    expect(evaluateTourApplicability(me({ is_portal_admin: false }), { isPortalAdmin: true })).toBe(false);
  });
});

describe("resolveEligibleTours", () => {
  const admin: TourDefinition = {
    tour_id: "a",
    title: "A",
    type: "onboarding",
    introduced_in: "0",
    category: "getting-started",
    applicability: { isPortalAdmin: true },
    steps: [{ id: "s", target: "t", heading: "h", body: "b" }],
  };
  const everyone: TourDefinition = {
    tour_id: "b",
    title: "B",
    type: "release",
    introduced_in: "0",
    releasedAt: "2026-10-13",
    category: "whats-new",
    steps: [{ id: "s", target: "t", heading: "h", body: "b" }],
  };

  it("a tour whose overall applicability fails is excluded even if its steps would resolve", () => {
    const result = resolveEligibleTours(me({ is_portal_admin: false }), [admin, everyone]);
    expect(result.map((t) => t.tour_id)).toEqual(["b"]);
  });

  it("a tour with zero resolved steps (every step gated out) is excluded too", () => {
    const gatedAway: TourDefinition = {
      tour_id: "c",
      title: "C",
      type: "release",
      introduced_in: "0",
      releasedAt: "2026-10-13",
      category: "whats-new",
      steps: [{ id: "s", target: "t", heading: "h", body: "b", permission: { any: ["nobody.has.this"] } }],
    };
    const result = resolveEligibleTours(me(), [gatedAway]);
    expect(result).toEqual([]);
  });
});
