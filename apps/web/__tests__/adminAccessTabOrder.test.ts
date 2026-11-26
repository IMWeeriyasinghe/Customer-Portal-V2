import { describe, it, expect } from "vitest";
import { ACCESS_SUBTAB_PERMISSIONS, ACCESS_SUBTAB_ORDER } from "@/components/AdminView";

// v2.10.0 (approved plan §1): Access & Relationships sub-tab reorder
// (Access Lookup, Users, Relationships, Effective Access, Derived Access)
// touches TWO independent orderings in AdminView.tsx -
// ACCESS_SUBTAB_PERMISSIONS's object-key order (drives permittedAccessSubtabs
// and therefore which tab is auto-selected when the current one becomes
// unavailable) and ACCESS_SUBTAB_ORDER (drives the rendered JSX tab array).
// They agreed before this release and must keep agreeing - this is a
// permanent regression guard against the two ever drifting apart again,
// not a one-time migration check.
describe("AdminView Access & Relationships tab order", () => {
  it("ACCESS_SUBTAB_ORDER matches ACCESS_SUBTAB_PERMISSIONS's key order exactly", () => {
    expect(ACCESS_SUBTAB_ORDER).toEqual(Object.keys(ACCESS_SUBTAB_PERMISSIONS));
  });

  it("Access Lookup is first in both orderings (v2.10.0 reorder)", () => {
    expect(ACCESS_SUBTAB_ORDER[0]).toBe("lookup");
    expect(Object.keys(ACCESS_SUBTAB_PERMISSIONS)[0]).toBe("lookup");
  });

  it("is exactly: Access Lookup, Users, Relationships, Effective Access, Derived Access", () => {
    expect(ACCESS_SUBTAB_ORDER).toEqual(["lookup", "users", "relationships", "effective", "derived"]);
  });
});
