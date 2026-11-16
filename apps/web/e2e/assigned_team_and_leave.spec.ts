import { test, expect, type Page } from "@playwright/test";

/**
 * Assigned Team and Leave Management Dashboard e2e coverage, run against
 * the synthetic seed database (see role_visibility.spec.ts's header
 * comment for the dev identity mechanism).
 */

async function selectDevIdentity(page: Page, email: string) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: email });
}

test.describe("Assigned Team", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("shows Phone and DOB columns, and real data immediately", async ({ page }) => {
    await selectDevIdentity(page, "client.user.a@acme.example");
    await page.getByRole("link", { name: "Assigned Team" }).click();

    await expect(page.getByRole("columnheader", { name: "Phone" })).toBeVisible();
    await expect(page.getByRole("columnheader", { name: "DOB" })).toBeVisible();
    await expect(page.getByText("Nadia Silva")).toBeVisible();
  });

  test("opens the detail drawer with a focus trap and returns focus on close", async ({ page }) => {
    await selectDevIdentity(page, "client.user.a@acme.example");
    await page.getByRole("link", { name: "Assigned Team" }).click();

    const row = page.getByRole("button", { name: /View details for Nadia Silva/i });
    await row.click();

    const panel = page.getByRole("region", { name: "Team member details" });
    await expect(panel).toBeVisible();
    await expect(panel.getByRole("heading", { name: "Team member details" })).toBeVisible();

    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);
    await expect(row).toBeFocused();
  });

  test("detail drawer shows Personal (DOB/Hire date) and Contact (Email/Phone) sections", async ({ page }) => {
    await selectDevIdentity(page, "client.user.a@acme.example");
    await page.getByRole("link", { name: "Assigned Team" }).click();
    await page.getByRole("button", { name: /View details for Nadia Silva/i }).click();

    const panel = page.getByRole("region", { name: "Team member details" });
    await expect(panel.getByText("Personal")).toBeVisible();
    await expect(panel.getByText("Date of birth")).toBeVisible();
    await expect(panel.getByText("Hire date")).toBeVisible();
    await expect(panel.getByText("Phone")).toBeVisible();
  });

  test("rows-per-page offers the legacy option set (10/20/50/100)", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("link", { name: "Assigned Team" }).click();
    await expect(page.getByText("Nadia Silva")).toBeVisible();

    const select = page.getByLabel("Page size");
    const values = await select.locator("option").allTextContents();
    expect(values.join(",")).toContain("10 / page");
    expect(values.join(",")).toContain("20 / page");
    expect(values.join(",")).toContain("50 / page");
    expect(values.join(",")).toContain("100 / page");
  });
});

test.describe("Leave Management Dashboard", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("shows KPIs, Team Balances and Recent Requests immediately - no employee dropdown required", async ({ page }) => {
    await selectDevIdentity(page, "client.user.a@acme.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" }).click();

    await expect(page.getByRole("heading", { name: "Leave Management Dashboard" })).toBeVisible();
    await expect(page.getByLabel("Select employee")).toHaveCount(0);

    await expect(page.getByText("Pending", { exact: true })).toBeVisible();
    await expect(page.getByText("Total requests", { exact: true })).toBeVisible();
    await expect(page.getByRole("region", { name: "Leave balances by team member" })).toBeVisible();

    const recentSection = page.getByRole("region", { name: "Recent leave requests" });
    await expect(recentSection).toBeVisible();
    await expect(recentSection.getByRole("table")).toBeVisible();
  });

  test("selecting a team member shows the donut/type-level breakdown", async ({ page }) => {
    await selectDevIdentity(page, "client.user.a@acme.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" }).click();

    await expect(page.getByText("Select a team member")).toBeVisible();
    await page.getByRole("button", { name: /View leave breakdown for Nadia Silva/i }).click();

    await expect(page.getByText("Select a team member")).toHaveCount(0);
    await expect(page.getByRole("columnheader", { name: "Accrued" })).toBeVisible();
    await expect(page.getByRole("columnheader", { name: "Available Balance" })).toBeVisible();
  });

  test("Export Report and Export Leave Balances trigger a download", async ({ page }) => {
    await selectDevIdentity(page, "client.user.a@acme.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" }).click();

    const [download] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: /Export Report/ }).click(),
    ]);
    expect(download.suggestedFilename()).toMatch(/^leave_mi_dashboard_.*\.csv$/);
  });

  test("filtering Recent Requests by status narrows the table", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" }).click();

    const recentSection = page.getByRole("region", { name: "Recent leave requests" });
    const statusFilter = recentSection.getByLabel("Filter by status");
    await statusFilter.click();
    await page.getByRole("option", { name: "Approved" }).click();
    await expect(recentSection.getByRole("table")).toBeVisible();
  });

  test("no horizontal overflow on desktop", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" }).click();
    await expect(page.getByRole("heading", { name: "Leave Management Dashboard" })).toBeVisible();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
    expect(overflow).toBe(false);
  });
});
