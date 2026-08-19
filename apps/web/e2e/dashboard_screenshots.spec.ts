import { test, type Page } from "@playwright/test";

/**
 * UAT Round 3 Gate 7 - mandatory screenshot capture for direct visual
 * review (Gate 8). Captures the Dashboard for all 5 required roles at
 * all 5 required breakpoints, plus Assigned Team/Leave/Calendar/Admin at
 * one representative breakpoint each. Screenshots are written to
 * test-results/ and reviewed directly afterward via the Read tool.
 */

const BREAKPOINTS: { name: string; width: number; height: number }[] = [
  { name: "1440x900", width: 1440, height: 900 },
  { name: "1366x768", width: 1366, height: 768 },
  { name: "1024x768", width: 1024, height: 768 },
  { name: "768w", width: 768, height: 1024 },
  { name: "390w", width: 390, height: 844 },
];

const ROLES: { key: string; email: string }[] = [
  { key: "portal-admin", email: "admin@dijitalteam.example" },
  { key: "client-user", email: "client.user.a@acme.example" },
  { key: "client-manager", email: "manager.wide.a@acme.example" },
  { key: "diji-cs", email: "cs.ab@dijitalteam.example" },
  { key: "diji-bp", email: "bp@dijitalteam.example" },
];

async function selectDevIdentity(page: Page, email: string) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: email });
  await page.waitForTimeout(500);
}

test.describe("Dashboard screenshots - all roles x all breakpoints", () => {
  for (const role of ROLES) {
    for (const bp of BREAKPOINTS) {
      test(`dashboard ${role.key} @ ${bp.name}`, async ({ page }) => {
        await page.setViewportSize({ width: bp.width, height: bp.height });
        await selectDevIdentity(page, role.email);
        await page.waitForLoadState("networkidle");
        await page.waitForTimeout(300);
        await page.screenshot({
          path: `test-results/screenshots/dashboard-${role.key}-${bp.name}.png`,
          fullPage: true,
        });
      });
    }
  }
});

test.describe("Other pages - one representative breakpoint each", () => {
  test("assigned team @ 1440x900", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Assigned Team" }).click();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(300);
    await page.screenshot({ path: "test-results/screenshots/assigned-team-1440x900.png", fullPage: true });
  });

  test("leave @ 1440x900", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" }).click();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(300);
    await page.screenshot({ path: "test-results/screenshots/leave-1440x900.png", fullPage: true });
  });

  test("calendar @ 1440x900", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Calendar" }).click();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(300);
    await page.screenshot({ path: "test-results/screenshots/calendar-1440x900.png", fullPage: true });
  });

  test("admin overview @ 1440x900", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Admin" }).click();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(300);
    await page.screenshot({ path: "test-results/screenshots/admin-overview-1440x900.png", fullPage: true });
  });

  test("admin access & relationships @ 1440x900 (relationship source badges)", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Admin" }).click();
    await page.getByRole("tab", { name: "Access & Relationships" }).click();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(300);
    await page.screenshot({
      path: "test-results/screenshots/admin-access-relationships-1440x900.png",
      fullPage: true,
    });
  });

  test("dashboard mobile 390w with News editorial layout", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(300);
    await page.screenshot({ path: "test-results/screenshots/dashboard-mobile-390.png", fullPage: true });
  });
});
