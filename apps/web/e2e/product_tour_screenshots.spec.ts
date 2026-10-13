import { test, type Page } from "@playwright/test";

/**
 * Round 4 Product Tour spec, items 18/26 - real Dev/test-data screenshots
 * for the User Guide and visual QA evidence, captured against the local
 * dev.db seed database (synthetic, no client-confidential data), the
 * same pattern already established by dashboard_screenshots.spec.ts.
 * Written to apps/web/public/docs/screenshots/ so they ship as static
 * assets inside the canonical repo and are referenced directly from
 * lib/docs/sections/*.ts DocSection.images.
 */

const ADMIN = "admin@dijitalteam.example";

async function selectDevIdentity(page: Page, email: string) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: email });
  // A fresh identity with no UserTourState rows auto-offers its onboarding
  // tour, whose modal scrim genuinely blocks the rest of the page - exactly
  // the behaviour this round built. Dismiss it so feature screenshots can
  // interact with the real UI underneath (the tour's own visuals are
  // captured separately, deliberately, below). The overlay mounts a beat
  // after /me + /me/tours resolve, so poll for it rather than a single
  // immediate check.
  const skipBtn = page.getByRole("button", { name: "Skip this tour" });
  try {
    await skipBtn.click({ timeout: 3000 });
    await page.waitForTimeout(200);
  } catch {
    // No tour was offered for this identity - nothing to dismiss.
  }
}

async function shot(page: Page, name: string) {
  await page.waitForLoadState("networkidle");
  await page.waitForTimeout(300);
  await page.screenshot({ path: `public/docs/screenshots/${name}.png`, fullPage: false });
}

test.describe("User Guide feature screenshots (admin identity, 1440x900)", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("dashboard", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await shot(page, "dashboard");
  });

  test("assigned-team", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Assigned Team" }).click();
    await shot(page, "assigned-team");
  });

  test("leave", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" }).click();
    await shot(page, "leave");
  });

  test("calendar", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Calendar" }).click();
    await shot(page, "calendar");
  });

  test("access-relationships", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Access & Relationships" }).click();
    await shot(page, "access-relationships");
  });

  test("team-assignments", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Team Assignments" }).click();
    await shot(page, "team-assignments");
  });

  test("access-lookup", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Team Assignments" }).click();
    const lookup = page.locator('[data-tour="access-lookup"]');
    try {
      await lookup.scrollIntoViewIfNeeded({ timeout: 5000 });
    } catch {
      // Falls back to whatever's in view - still a real, useful screenshot of the tab.
    }
    await shot(page, "access-lookup");
  });

  test("portal-invitations", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Portal Invitations" }).click();
    await shot(page, "portal-invitations");
  });

  test("entra-directory-refresh", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Portal Invitations" }).click();
    const refresh = page.locator('[data-tour="invitations-refresh-directory"]');
    await refresh.scrollIntoViewIfNeeded();
    await shot(page, "entra-directory-refresh");
  });

  test("impersonation", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    const tab = page.getByRole("tab", { name: "Impersonation" });
    if (await tab.count()) {
      await tab.click();
      await shot(page, "impersonation");
    }
  });

  test("dashboard-content", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    const tab = page.getByRole("tab", { name: "Dashboard Content" });
    if (await tab.count()) {
      await tab.click();
      await shot(page, "dashboard-content");
    }
  });

  test("data-synchronization", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    const tab = page.getByRole("tab", { name: "Data Synchronization" });
    if (await tab.count()) {
      await tab.click();
      await shot(page, "data-synchronization");
    }
  });

  test("data-explorer", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    const tab = page.getByRole("tab", { name: "Data Explorer" });
    if (await tab.count()) {
      await tab.click();
      await shot(page, "data-explorer");
    }
  });

  test("audit-log", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    const tab = page.getByRole("tab", { name: "Audit Log" });
    if (await tab.count()) {
      await tab.click();
      await shot(page, "audit-log");
    }
  });
});

test.describe("User Guide role-filtered views", () => {
  test("client user - filtered guide", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await selectDevIdentity(page, "client.user.a@acme.example");
    await page.goto("/help");
    await shot(page, "help-client-user");
  });

  test("admin - full guide", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await page.goto("/help");
    await shot(page, "help-admin");
  });

  test("help search", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await page.goto("/help");
    const search = page.getByLabel("Search the user guide").first();
    await search.fill("leave balance");
    await shot(page, "help-search");
  });
});

test.describe("Product Tours library", () => {
  test("product tours menu panel", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("button", { name: "User menu" }).click();
    await page.getByRole("menuitem", { name: /Product Tours/ }).click();
    await shot(page, "product-tours-library");
  });
});

test.describe("Tour popover visual QA - desktop, low-height, mobile", () => {
  async function startAdminOnboarding(page: Page) {
    await selectDevIdentity(page, ADMIN);
    await page.evaluate(() => sessionStorage.clear());
    await page.reload();
    await page.waitForLoadState("networkidle");
    await page.waitForTimeout(800); // let auto-offer effect run and the overlay mount
  }

  test("desktop 1440x900 - onboarding tour visible", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await startAdminOnboarding(page);
    await shot(page, "tour-desktop-1440x900");
  });

  test("1366x768 - Next button visible", async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await startAdminOnboarding(page);
    await shot(page, "tour-1366x768");
  });

  test("low-height 1024x480 - sticky footer stays reachable", async ({ page }) => {
    await page.setViewportSize({ width: 1024, height: 480 });
    await startAdminOnboarding(page);
    await shot(page, "tour-low-height-1024x480");
  });

  test("mobile 390w - bottom sheet", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await startAdminOnboarding(page);
    await shot(page, "tour-mobile-390w");
  });
});
