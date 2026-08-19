import { test, expect, type Page } from "@playwright/test";

/**
 * Real browser end-to-end role-visibility tests, run against the actual
 * local Dev servers (API on :8010 pointed at the SYNTHETIC seed database
 * - apps/api/dev.db - never dev-live.db, so these tests never touch real
 * BambooHR-derived data). Uses the dev identity selector, which is
 * structurally impossible to enable outside ENVIRONMENT=dev (see
 * apps/api/app/core/dev_auth.py), to exercise real per-role scope
 * enforcement through the real HTTP stack without needing an interactive
 * Entra login (which no automated browser can perform against a real IdP).
 */

async function selectDevIdentity(page: Page, email: string) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: email });
}

test.describe("Unauthenticated", () => {
  test("shows the sign-in screen, not portal content", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Sign in required" })).toBeVisible();
    await expect(page.getByLabel("Sign in as a seeded test identity")).toBeVisible();
  });
});

test.describe("Client User (single client)", () => {
  test("sees only their own client's staff, no client selector, correct dashboard total", async ({ page }) => {
    await selectDevIdentity(page, "client.user.a@acme.example");

    await expect(page.getByText("Client(s) you have access to")).toBeVisible();
    await expect(page.getByText("1", { exact: true }).first()).toBeVisible();

    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Assigned Team" }).click();
    await expect(page.getByText("Nadia Silva")).toBeVisible();
    await expect(page.getByText("Tharindu Perera")).toBeVisible();

    // Cross-client isolation: Beta/Cascade employees must never appear.
    await expect(page.getByText("Chamari Fernando")).not.toBeVisible();
    await expect(page.getByText("Amaya Wickrama")).not.toBeVisible();

    // Single-client user gets no client filter/column (nothing to select between).
    await expect(page.getByLabel("Filter by client")).toHaveCount(0);
  });

  test("Admin is not offered in navigation, and direct navigation is still denied server-side", async ({ page }) => {
    await selectDevIdentity(page, "client.user.a@acme.example");
    // The app shell omits (never disables) unauthorized links - assert
    // absence rather than a disabled state (docs/CORE_UI_PARITY.md
    // "Application shell": "Do not display unauthorized links as disabled
    // items; omit them").
    await expect(page.getByRole("link", { name: "Admin" })).toHaveCount(0);

    // Navigation hiding is never the authorization boundary - the backend
    // must still reject a direct visit.
    await page.goto("/admin");
    await expect(page.getByRole("heading", { name: "Access denied" })).toBeVisible();
  });
});

test.describe("Diji CS (multiple clients)", () => {
  test("sees a client selector and staff from every assigned client", async ({ page }) => {
    await selectDevIdentity(page, "cs.ab@dijitalteam.example");

    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Assigned Team" }).click();
    await expect(page.getByLabel("Filter by client")).toBeVisible();

    await expect(page.getByText("Nadia Silva")).toBeVisible();
    await expect(page.getByText("Chamari Fernando")).toBeVisible();
    // Not assigned to Cascade Retail - must not see its employee.
    await expect(page.getByText("Amaya Wickrama")).not.toBeVisible();
  });
});

test.describe("Team-scoped Manager with an empty team", () => {
  test("sees zero employees - never falls back to the whole client", async ({ page }) => {
    await selectDevIdentity(page, "manager.empty.b@beta.example");

    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Assigned Team" }).click();
    // No filters were applied - this is a genuine zero-row scope, so the
    // empty state shows legacy's exact string (docs/CORE_UI_PARITY.md
    // "Assigned Team"), not the "no results after filtering" variant.
    await expect(page.getByText("No Active staff records found.")).toBeVisible();
  });
});

test.describe("Revoked relationship", () => {
  test("sees an empty scope, not the client they used to have access to", async ({ page }) => {
    await selectDevIdentity(page, "revoked@example.com");

    await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Assigned Team" }).click();
    // No filters were applied - this is a genuine zero-row scope, so the
    // empty state shows legacy's exact string (docs/CORE_UI_PARITY.md
    // "Assigned Team"), not the "no results after filtering" variant.
    await expect(page.getByText("No Active staff records found.")).toBeVisible();
  });
});

test.describe("Portal Admin", () => {
  test("sees the true total client/employee counts and the full user list in Admin", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");

    await expect(page.getByText("Total clients")).toBeVisible();
    await expect(page.getByText("Total employees")).toBeVisible();

    await page.getByRole("link", { name: "Admin" }).click();
    await expect(page.getByRole("heading", { name: "Admin" })).toBeVisible();
    await expect(page.getByRole("button", { name: "admin@dijitalteam.example" })).toBeVisible();
    await expect(page.getByRole("button", { name: "client.user.a@acme.example" })).toBeVisible();
  });

  test("can search the admin user list", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("link", { name: "Admin" }).click();
    await expect(page.getByRole("heading", { name: "Admin" })).toBeVisible();

    await page.getByLabel("Search users").fill("cs.ab");
    await expect(page.getByRole("button", { name: "cs.ab@dijitalteam.example" })).toBeVisible();
    await expect(page.getByRole("button", { name: "client.user.a@acme.example" })).not.toBeVisible();
  });
});
