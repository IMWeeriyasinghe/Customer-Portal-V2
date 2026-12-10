import { describe, expect, it } from "vitest";

import {
  ASSIGNABLE_ROLES,
  auditRoleKey,
  hasAnyManagementPermission,
  hasAnyPermission,
  hasPermission,
  MANAGEMENT_PERMISSIONS,
  PERMISSIONS,
  roleLabel,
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

describe("roleLabel", () => {
  it("maps every assignable role key to its display name", () => {
    expect(roleLabel("org_wide_viewer")).toBe("Organisation-wide Viewer");
    expect(roleLabel("portal_content_editor")).toBe("Portal Content Editor");
    expect(roleLabel("portal_operations_manager")).toBe("Portal Operations Manager");
    expect(roleLabel("portal_administrator")).toBe("Portal Administrator");
    for (const r of ASSIGNABLE_ROLES) {
      expect(roleLabel(r.key)).toBe(r.label);
    }
  });

  it("fails safe to a readable Title Case for an unknown/retired key - never blank, never the raw key", () => {
    expect(roleLabel("some_future_role")).toBe("Some Future Role");
    expect(roleLabel("weird")).toBe("Weird");
    expect(roleLabel("")).toBe("");
  });
});

describe("auditRoleKey", () => {
  it("returns details.role for a role event", () => {
    expect(auditRoleKey({ details: { role: "portal_content_editor" } })).toBe("portal_content_editor");
  });

  it("returns null when there is no role in details", () => {
    expect(auditRoleKey({ details: {} })).toBeNull();
    expect(auditRoleKey({ details: { is_portal_admin: true } })).toBeNull();
    expect(auditRoleKey({})).toBeNull();
    expect(auditRoleKey(null)).toBeNull();
    expect(auditRoleKey(undefined)).toBeNull();
  });

  it("ignores a non-string role value", () => {
    expect(auditRoleKey({ details: { role: 123 as unknown as string } })).toBeNull();
  });
});

describe("v2.28.0 Portal Super Administrator", () => {
  it("is an assignable role with its own label", () => {
    expect(ASSIGNABLE_ROLES.find((r) => r.key === "portal_super_administrator")?.label).toBe(
      "Portal Super Administrator",
    );
  });

  it("never treats leave approval or Back of House visibility as Management access", () => {
    expect(MANAGEMENT_PERMISSIONS).not.toContain(PERMISSIONS.leaveApprove);
    expect(MANAGEMENT_PERMISSIONS).not.toContain(PERMISSIONS.leaveApproveAll);
    expect(MANAGEMENT_PERMISSIONS).not.toContain(PERMISSIONS.employeesBackOfHouseView);
  });
});
