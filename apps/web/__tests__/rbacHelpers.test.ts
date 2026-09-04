import { describe, expect, it } from "vitest";

import {
  hasAnyManagementPermission,
  hasAnyPermission,
  hasPermission,
  MANAGEMENT_PERMISSIONS,
  PERMISSIONS,
  type Me,
} from "@/lib/api";

function me(permissions?: string[]): Me {
  return {
    user_id: "u1",
    email: "x@example.com",
    display_name: "X",
    is_portal_admin: false,
    client_relationships: [],
    visible_client_count: 0,
    visible_employee_count: 0,
    represented_client_count: 0,
    client_scope_kind: "client",
    is_business_partner: false,
    viewing_as: null,
    permissions,
  };
}

describe("RBAC permission helpers", () => {
  it("hasPermission is false when permissions is missing (deny by default)", () => {
    expect(hasPermission(me(undefined), PERMISSIONS.accessManage)).toBe(false);
    expect(hasPermission(null, PERMISSIONS.accessManage)).toBe(false);
  });

  it("hasPermission matches an exact key", () => {
    expect(hasPermission(me(["access.manage"]), PERMISSIONS.accessManage)).toBe(true);
    expect(hasPermission(me(["access.manage"]), PERMISSIONS.syncView)).toBe(false);
  });

  it("hasAnyPermission is an OR over the given keys", () => {
    expect(hasAnyPermission(me(["sync.view"]), [PERMISSIONS.syncView, PERMISSIONS.syncRun])).toBe(true);
    expect(hasAnyPermission(me(["dashboard.view"]), [PERMISSIONS.syncView, PERMISSIONS.syncRun])).toBe(false);
    expect(hasAnyPermission(me([]), MANAGEMENT_PERMISSIONS)).toBe(false);
  });

  it("hasAnyManagementPermission ignores the four baseline *.view permissions", () => {
    // A plain authenticated user holds only the baseline - not "Management".
    expect(hasAnyManagementPermission(me(["dashboard.view", "staff.view", "leave.view", "calendar.view"]))).toBe(
      false,
    );
    expect(hasAnyManagementPermission(me(["dashboard_content.view"]))).toBe(true);
    expect(hasAnyManagementPermission(me(["operational_audit.view"]))).toBe(true);
  });

  it("MANAGEMENT_PERMISSIONS excludes every baseline permission", () => {
    for (const baseline of ["dashboard.view", "staff.view", "leave.view", "calendar.view"]) {
      expect(MANAGEMENT_PERMISSIONS).not.toContain(baseline);
    }
  });
});
