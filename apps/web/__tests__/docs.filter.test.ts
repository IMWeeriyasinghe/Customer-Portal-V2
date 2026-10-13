import { describe, it, expect } from "vitest";
import type { Me } from "@/lib/api";
import { resolveEligibleDocSections } from "@/lib/docs/filter";
import { ALL_DOC_SECTIONS } from "@/lib/docs/sections";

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

describe("resolveEligibleDocSections", () => {
  it("a standard Client User sees baseline sections but never Management docs", () => {
    const user = me({
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_USER", manager_scope: null }],
      permissions: [],
    });
    const sections = resolveEligibleDocSections(user, ALL_DOC_SECTIONS);
    const ids = sections.map((s) => s.id);
    expect(ids).toEqual(expect.arrayContaining(["dashboard", "assigned-team", "leave", "calendar"]));
    expect(ids).not.toContain("management-overview");
    expect(ids).not.toContain("portal-invitations");
    expect(ids).not.toContain("access-relationships");
    expect(ids).not.toContain("data-explorer");
  });

  it("a Portal Admin sees the full manual including admin-only sections", () => {
    const admin = me({ is_portal_admin: true, permissions: ["access_users.view", "portal_invitations.manage", "data_explorer.view"] });
    const ids = resolveEligibleDocSections(admin, ALL_DOC_SECTIONS).map((s) => s.id);
    expect(ids).toContain("management-overview");
    expect(ids).toContain("dashboard");
  });

  it("a Client Manager sees baseline sections plus only the team-access sections their permissions actually grant", () => {
    const manager = me({
      client_relationships: [{ client_id: "c1", assignment_type: "CLIENT_MANAGER", manager_scope: "TEAM_SCOPED" }],
      permissions: ["team_assignments.view"],
    });
    const ids = resolveEligibleDocSections(manager, ALL_DOC_SECTIONS).map((s) => s.id);
    expect(ids).toContain("team-assignments");
    expect(ids).not.toContain("access-lookup"); // requires access_lookup.view, not held here
    expect(ids).not.toContain("portal-invitations");
  });

  it("filters Diji CS and a pure Diji BP the same way as any other non-admin without the matching permission", () => {
    const cs = me({ client_relationships: [{ client_id: "c1", assignment_type: "DIJI_CS", manager_scope: null }] });
    const bp = me({ is_business_partner: true, client_relationships: [] });
    for (const viewer of [cs, bp]) {
      const ids = resolveEligibleDocSections(viewer, ALL_DOC_SECTIONS).map((s) => s.id);
      expect(ids).not.toContain("management-overview");
      expect(ids).toContain("dashboard");
    }
  });

  it("is sorted by sortOrder within the returned list", () => {
    const admin = me({ is_portal_admin: true, permissions: ["access_users.view", "portal_invitations.manage", "data_explorer.view"] });
    const sections = resolveEligibleDocSections(admin, ALL_DOC_SECTIONS);
    // Not globally monotonic across categories (sortOrder is per-category), but
    // within the Getting Started group it must be ascending.
    const gettingStarted = sections.filter((s) => s.category === "getting-started").map((s) => s.sortOrder);
    expect(gettingStarted).toEqual([...gettingStarted].sort((a, b) => a - b));
  });
});
