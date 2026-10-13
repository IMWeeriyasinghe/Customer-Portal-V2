import { test, expect, type Page } from "@playwright/test";

/**
 * Portal Invitations "Eligible recipients" toolbar: a two-row layout
 * (operational row: search/Refresh/Refresh directory/Entra sync status
 * text; filter row: Role/Signed in/Entra match/Invitation/Sort/Clear).
 * The Entra sync status was originally a hover-only info icon with a
 * popover that referenced undefined CSS tokens (rendered near-
 * transparent/black-bordered); it is now a permanently-visible, muted
 * text line next to "Refresh directory" - no hover required, works
 * identically on touch devices. These tests cover the Clear button's
 * reset behaviour and the status text's visibility/placement.
 */

const ADMIN = "admin@dijitalteam.example";

async function openInvitations(page: Page) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: ADMIN });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible();
  // A fresh identity may be auto-offered an unseen tour (e.g. the
  // What's New: Product Tours/Help release tour) - dismiss it so it
  // doesn't block the rest of this test's navigation.
  const skipButton = page.getByRole("button", { name: "Skip this tour" });
  await skipButton.waitFor({ state: "visible", timeout: 3000 }).catch(() => {});
  if (await skipButton.isVisible()) {
    await skipButton.click();
  }
  await page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Management" }).click();
  await page.getByRole("tab", { name: "Portal Invitations" }).click();
  await expect(page).toHaveURL(/tab=invitations/);
  await expect(page.getByRole("heading", { name: "Eligible recipients" })).toBeVisible({ timeout: 10000 });
}

test.describe("Portal Invitations toolbar", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("Clear resets search and filters, and is disabled at defaults", async ({ page }) => {
    await openInvitations(page);
    const clearBtn = page.getByRole("button", { name: "Clear" });
    await expect(clearBtn).toBeDisabled();

    const roleSelect = page.locator('[data-tour="invitations-filter-row"] label', { hasText: "Role" }).locator("select");
    await page.getByLabel("Search recipients").fill("acme");
    await roleSelect.selectOption({ index: 1 });
    await expect(clearBtn).toBeEnabled();

    await clearBtn.click();
    await expect(page.getByLabel("Search recipients")).toHaveValue("");
    await expect(roleSelect).toHaveValue("");
    await expect(clearBtn).toBeDisabled();
  });

  test("Entra sync status is a permanently-visible muted text line attached to Refresh directory, no hover needed", async ({ page }) => {
    await openInvitations(page);
    const refreshDirectoryGroup = page.locator('[data-tour="invitations-refresh-directory"]');
    const status = refreshDirectoryGroup.getByLabel("Entra matching sync status");

    // Visible immediately, without any hover/click interaction.
    await expect(status).toBeVisible();
    await expect(status).toContainText("Entra matching");
    await expect(status).toContainText("runs daily");

    // Stays visually attached to the Refresh directory button, not floating
    // down near the Role filter in the row below.
    const groupBox = await refreshDirectoryGroup.boundingBox();
    const statusBox = await status.boundingBox();
    expect(groupBox).not.toBeNull();
    expect(statusBox).not.toBeNull();
    if (groupBox && statusBox) {
      expect(statusBox.y).toBeLessThan(groupBox.y + groupBox.height + 10);
    }
  });
});
