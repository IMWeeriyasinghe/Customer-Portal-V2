import { test, expect, type Page } from "@playwright/test";

/**
 * Round 7: Portal Invitations "Eligible recipients" toolbar was split into
 * two rows (operational row: search/Refresh/Refresh directory/Entra info;
 * filter row: Role/Signed in/Entra match/Invitation/Sort/Clear) and the
 * Entra info popover's styling was fixed (it referenced undefined
 * --dt-surface/--dt-border tokens, rendering as a near-transparent,
 * black-bordered box). These tests cover the Clear button's reset
 * behaviour and the popover's visible, opaque rendering.
 */

const ADMIN = "admin@dijitalteam.example";

async function openInvitations(page: Page) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: ADMIN });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible();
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

  test("Entra info popover renders as an opaque, Portal-styled surface attached to Refresh directory", async ({ page }) => {
    await openInvitations(page);
    const refreshDirectoryGroup = page.locator('[data-tour="invitations-refresh-directory"]');
    const infoButton = refreshDirectoryGroup.getByRole("button", { name: "Entra matching sync status" });
    await expect(infoButton).toBeVisible();

    await infoButton.hover();
    const popover = page.getByRole("tooltip");
    await expect(popover).toBeVisible();
    await expect(popover).toContainText("Entra matching");

    const bg = await popover.evaluate((el) => getComputedStyle(el).backgroundColor);
    // Must be fully opaque (alpha 1 / no alpha channel), not transparent.
    expect(bg === "rgb(255, 255, 255)" || /rgba?\([^)]*,\s*1\)$/.test(bg)).toBeTruthy();

    // Popover stays visually attached to the Refresh directory control, not
    // floating down near the Role filter in the row below.
    const groupBox = await refreshDirectoryGroup.boundingBox();
    const popoverBox = await popover.boundingBox();
    expect(groupBox).not.toBeNull();
    expect(popoverBox).not.toBeNull();
    if (groupBox && popoverBox) {
      expect(popoverBox.y).toBeLessThan(groupBox.y + groupBox.height + 40);
    }
  });
});
