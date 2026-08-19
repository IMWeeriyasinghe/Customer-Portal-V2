import { test, expect, type Page } from "@playwright/test";

/**
 * Application-shell (top header + left sidebar / mobile drawer) e2e
 * coverage, run against the same synthetic seed database as
 * role_visibility.spec.ts. See that file's header comment for the dev
 * identity mechanism.
 */

async function selectDevIdentity(page: Page, email: string) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: email });
}

async function hasHorizontalOverflow(page: Page): Promise<boolean> {
  return page.evaluate(() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1);
}

test.describe("Desktop shell (>= 1280px)", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("sidebar is expanded by default with all pages for a Portal Admin", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });
    await expect(sidebar.getByRole("link", { name: "Dashboard" })).toBeVisible();
    await expect(sidebar.getByRole("link", { name: "Assigned Team" })).toBeVisible();
    await expect(sidebar.getByRole("link", { name: "Leave" })).toBeVisible();
    await expect(sidebar.getByRole("link", { name: "Calendar" })).toBeVisible();
    await expect(sidebar.getByRole("link", { name: "Admin" })).toBeVisible();
    // Expanded state shows the top-of-sidebar hamburger toggle labeled "Collapse sidebar".
    await expect(page.getByRole("button", { name: "Collapse sidebar" })).toBeVisible();
  });

  test("navigates to each page via the sidebar", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });

    await sidebar.getByRole("link", { name: "Assigned Team" }).click();
    await expect(page).toHaveURL(/\/staff$/);

    await sidebar.getByRole("link", { name: "Leave" }).click();
    await expect(page).toHaveURL(/\/leave$/);

    await sidebar.getByRole("link", { name: "Calendar" }).click();
    await expect(page).toHaveURL(/\/calendar$/);
    await expect(page.getByRole("heading", { name: "Calendar" })).toBeVisible();

    await sidebar.getByRole("link", { name: "Admin" }).click();
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByRole("heading", { name: "Admin" })).toBeVisible();

    await sidebar.getByRole("link", { name: "Dashboard" }).click();
    await expect(page).toHaveURL(/\/$/);
  });

  test("collapsing the sidebar persists across a reload", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("button", { name: "Collapse sidebar" }).click();
    await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();

    await page.reload();
    await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
    // Nav items are still present and reachable, just icon-only.
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });
    await expect(sidebar.getByRole("link", { name: "Leave" })).toBeVisible();
  });

  test("marks the current page active", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });
    await sidebar.getByRole("link", { name: "Leave" }).click();
    await expect(sidebar.getByRole("link", { name: "Leave" })).toHaveAttribute("aria-current", "page");
    await expect(sidebar.getByRole("link", { name: "Dashboard" })).not.toHaveAttribute("aria-current", "page");
  });

  test("user menu shows the signed-in name and can sign out", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("button", { name: "User menu" }).click();
    const menu = page.getByRole("menu", { name: "User" });
    await expect(menu).toBeVisible();
    await menu.getByRole("menuitem", { name: "Sign out" }).click();
    // Dev-mode sign-out clears the selected identity and returns to the sign-in screen.
    await expect(page.getByRole("heading", { name: "Sign in required" })).toBeVisible();
  });

  test("no horizontal overflow", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("link", { name: "Admin" }).click();
    await expect(page.getByRole("heading", { name: "Admin" })).toBeVisible();
    expect(await hasHorizontalOverflow(page)).toBe(false);
  });
});

test.describe("Narrow desktop / tablet (1024-1279px)", () => {
  test.use({ viewport: { width: 1150, height: 900 } });

  test("sidebar defaults to collapsed", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeVisible();
  });

  test("no horizontal overflow", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    expect(await hasHorizontalOverflow(page)).toBe(false);
  });
});

test.describe("Mobile drawer (< 1024px)", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("sidebar is hidden; opens as an overlay drawer from the hamburger", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await expect(page.getByRole("complementary", { name: "Sidebar" })).toHaveCount(0);

    const menuButton = page.getByRole("button", { name: "Open navigation" });
    await menuButton.click();
    const dialog = page.getByRole("dialog", { name: "Navigation" });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByRole("link", { name: "Leave" })).toBeVisible();
  });

  test("closes via the close button and returns focus to the hamburger", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    const menuButton = page.getByRole("button", { name: "Open navigation" });
    await menuButton.click();
    await page.getByRole("button", { name: "Close navigation" }).click();
    await expect(page.getByRole("dialog", { name: "Navigation" })).toHaveCount(0);
    await expect(menuButton).toBeFocused();
  });

  test("closes via Escape", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog", { name: "Navigation" })).toHaveCount(0);
  });

  test("closes via backdrop click", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("button", { name: "Open navigation" }).click();
    // The drawer panel is w-72 (288px) wide - click well to the right of
    // it, still inside the 390px viewport, to hit only the backdrop.
    await page.locator('[aria-hidden="true"].absolute.inset-0').click({ position: { x: 350, y: 400 } });
    await expect(page.getByRole("dialog", { name: "Navigation" })).toHaveCount(0);
  });

  test("closes automatically after selecting a route", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("button", { name: "Open navigation" }).click();
    const dialog = page.getByRole("dialog", { name: "Navigation" });
    await dialog.getByRole("link", { name: "Leave" }).click();
    await expect(page).toHaveURL(/\/leave$/);
    await expect(page.getByRole("dialog", { name: "Navigation" })).toHaveCount(0);
  });

  test("no horizontal overflow on Calendar", async ({ page }) => {
    await selectDevIdentity(page, "admin@dijitalteam.example");
    await page.getByRole("button", { name: "Open navigation" }).click();
    await page.getByRole("dialog", { name: "Navigation" }).getByRole("link", { name: "Calendar" }).click();
    await expect(page.getByRole("heading", { name: "Calendar" })).toBeVisible();
    expect(await hasHorizontalOverflow(page)).toBe(false);
  });
});
