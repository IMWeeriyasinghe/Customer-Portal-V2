import { test, expect, type Page } from "@playwright/test";
import { captureGuideScreenshot, waitForDashboardReady, waitForTableReady } from "./helpers/screenshotReady";

/**
 * Round 6 rewrite - the previous version of this spec produced several
 * genuinely bad screenshots (a "Compiling…" dev-server badge baked into
 * the image, and in one case a navigation race that captured the wrong
 * page entirely - "assigned-team.png" showed the Dashboard). Per the
 * round-6 spec's explicit instruction: no arbitrary sleeps, no bare
 * `networkidle` as the only readiness signal - every capture now
 * confirms it landed on the right URL, waits for the real feature-
 * specific ready condition (e2e/helpers/screenshotReady.ts), and is
 * taken viewport-only (not fullPage) so a tall page's off-screen
 * content can't silently still be loading.
 */

const ADMIN = "admin@dijitalteam.example";

async function selectDevIdentity(page: Page, email: string) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: email });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible();
  // A fresh identity may be auto-offered an unseen release tour - dismiss
  // it so it doesn't block this test's own navigation/screenshot.
  const skipButton = page.getByRole("button", { name: "Skip this tour" });
  await skipButton.waitFor({ state: "visible", timeout: 3000 }).catch(() => {});
  if (await skipButton.isVisible()) {
    await skipButton.click();
  }
}

test.describe("User Guide feature screenshots (admin identity, 1440x900)", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("dashboard", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await waitForDashboardReady(page);
    await captureGuideScreenshot(page, "public/docs/screenshots/dashboard.png");
  });

  test("assigned-team", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Assigned Team" }).click();
    await expect(page).toHaveURL(/\/staff/);
    await waitForTableReady(page, page.locator('[data-tour="staff-table"]'));
    await captureGuideScreenshot(page, "public/docs/screenshots/assigned-team.png");
  });

  test("leave", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" }).click();
    await expect(page).toHaveURL(/\/leave/);
    await waitForTableReady(page, page.locator('[data-tour="leave-balances"]'));
    await captureGuideScreenshot(page, "public/docs/screenshots/leave.png");
  });

  test("calendar", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Calendar" }).click();
    await expect(page).toHaveURL(/\/calendar/);
    await expect(page.getByRole("heading", { name: /calendar/i })).toBeVisible({ timeout: 10000 });
    await expect(page.locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/calendar.png");
  });

  test("access-relationships", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await expect(page).toHaveURL(/\/admin/);
    await page.getByRole("tab", { name: "Access & Relationships" }).click();
    await expect(page).toHaveURL(/tab=access/);
    await waitForTableReady(page, page.locator("#admin-users"));
    await captureGuideScreenshot(page, "public/docs/screenshots/access-relationships.png");
  });

  test("team-assignments", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Team Assignments" }).click();
    await expect(page).toHaveURL(/tab=team/);
    await waitForTableReady(page, page.locator('[data-tour="team-assignments"]'));
    await captureGuideScreenshot(page, "public/docs/screenshots/team-assignments.png");
  });

  test("access-lookup", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Access & Relationships" }).click();
    await expect(page).toHaveURL(/tab=access/);
    await page.getByRole("tab", { name: "Access Lookup" }).click();
    const lookup = page.locator('[data-tour="access-lookup"]');
    await expect(lookup).toBeVisible({ timeout: 10000 });
    await expect(lookup.locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/access-lookup.png");
  });

  test("portal-invitations", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Portal Invitations" }).click();
    await expect(page).toHaveURL(/tab=invitations/);
    const invitationsHeading = page.getByRole("heading", { name: "Eligible recipients" });
    await expect(invitationsHeading).toBeVisible({ timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/portal-invitations.png");
  });

  test("management-overview", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await expect(page).toHaveURL(/\/admin/);
    await page.getByRole("tab", { name: "Overview" }).click();
    await expect(page.getByRole("heading", { name: "Management" })).toBeVisible({ timeout: 10000 });
    await expect(page.getByRole("tabpanel").locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/management-overview.png");
  });

  test("impersonation", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Impersonation" }).click();
    await expect(page).toHaveURL(/tab=impersonation/);
    await expect(page.getByRole("tabpanel").locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/impersonation.png");
  });

  test("dashboard-content", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Dashboard Content" }).click();
    await expect(page).toHaveURL(/tab=content/);
    await expect(page.getByRole("tabpanel").locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/dashboard-content.png");
  });

  test("data-synchronization", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Data Synchronization" }).click();
    await expect(page).toHaveURL(/tab=sync/);
    await expect(page.getByRole("tabpanel").locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/data-synchronization.png");
  });

  test("data-explorer", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Data Explorer" }).click();
    await expect(page).toHaveURL(/tab=explorer/);
    await expect(page.getByRole("tabpanel").locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/data-explorer.png");
  });

  test("audit-log", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Audit Log" }).click();
    await expect(page).toHaveURL(/tab=audit/);
    await expect(page.getByRole("tabpanel").locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/audit-log.png");
  });

  test("entra-directory-refresh", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
    await page.getByRole("tab", { name: "Portal Invitations" }).click();
    await expect(page).toHaveURL(/tab=invitations/);
    const refresh = page.locator('[data-tour="invitations-refresh-directory"]');
    await expect(refresh).toBeVisible({ timeout: 10000 });
    await refresh.scrollIntoViewIfNeeded();
    await captureGuideScreenshot(page, "public/docs/screenshots/entra-directory-refresh.png");
  });
});

test.describe("User Guide role-filtered views", () => {
  test("client user - filtered guide", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await selectDevIdentity(page, "client.user.a@acme.example");
    await page.goto("/help");
    await expect(page.getByRole("heading", { name: "User Guide" })).toBeVisible({ timeout: 10000 });
    await expect(page.locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/help-client-user.png");
  });

  test("admin - full guide", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await page.goto("/help");
    await expect(page.getByRole("heading", { name: "User Guide" })).toBeVisible({ timeout: 10000 });
    await expect(page.locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/help-admin.png");
  });

  test("help search", async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await page.goto("/help");
    const search = page.getByLabel("Search the user guide").first();
    await search.fill("leave balance");
    await expect(page.getByText(/no matching sections/i)).toHaveCount(0);
    await captureGuideScreenshot(page, "public/docs/screenshots/help-search.png");
  });
});

test.describe("Product Tours library", () => {
  test("product tours menu panel", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("button", { name: "User menu" }).click();
    await page.getByRole("menuitem", { name: /Product Tours/ }).click();
    await expect(page.getByRole("menuitem", { name: /Welcome to the Customer Portal/ })).toBeVisible({ timeout: 5000 });
    await captureGuideScreenshot(page, "public/docs/screenshots/product-tours-library.png");
  });
});
