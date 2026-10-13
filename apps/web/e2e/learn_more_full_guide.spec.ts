import { test, expect, type Page } from "@playwright/test";

/**
 * Round 9: "Learn more" -> "Open full guide" previously closed the Help
 * drawer but never actually navigated to /help - TourRuntimeContext's
 * own navigate-wait-show effect (still driving the active tour's route)
 * snapped the URL straight back to the tour step's route on the very
 * next render, because the tour itself was never ended. Fixed by having
 * "Open full guide" end the active tour (skip) before navigating.
 */

const ADMIN = "admin@dijitalteam.example";

async function selectDevIdentity(page: Page, email: string) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: email });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible();
}

async function startTourViaReplay(page: Page) {
  await page.getByRole("button", { name: "User menu" }).click();
  await page.getByRole("menuitem", { name: /Product Tours/ }).click();
  await page.getByRole("menuitem", { name: /Welcome to the Customer Portal/ }).click();
}

test.describe("Learn more -> Open full guide", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("navigates to the full guide, ends the tour, and leaves no stale overlay", async ({ page }) => {
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);

    const learnMore = page.getByRole("button", { name: "Learn more" });
    await expect(learnMore).toBeVisible({ timeout: 5000 });
    await learnMore.click();

    const openFullGuide = page.getByRole("link", { name: "Open full guide" });
    await expect(openFullGuide).toBeVisible();
    await openFullGuide.click();

    // The actual bug: the URL must genuinely land on /help and stay
    // there - not snap back to the tour's own route a moment later.
    await expect(page).toHaveURL(/\/help\?section=/);
    await page.waitForTimeout(300);
    await expect(page).toHaveURL(/\/help\?section=/);

    // The tour overlay (dialog + full-viewport scrim) must be gone -
    // ended, not just visually hidden behind the help page.
    await expect(page.getByRole("dialog")).toHaveCount(0);

    // The full guide page itself must be interactive (nothing from the
    // tour left blocking clicks).
    await expect(page.getByRole("heading", { name: "User Guide" })).toBeVisible();
    const search = page.getByLabel("Search the user guide").first();
    await search.click();
    await search.fill("dashboard");
    await expect(search).toHaveValue("dashboard");
  });
});
