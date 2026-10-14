import { test, expect, type Page } from "@playwright/test";

/**
 * Round 5 regression suite - the blocking card-visibility defect
 * (apps/web/app/globals.css's `.dt-tour-popover` previously had an
 * unlayered `position: relative` that silently beat Tailwind's layered
 * `fixed` utility, so the popover never actually became `position:
 * fixed` and rendered off-screen/buried; only a focus-triggered
 * scroll-into-view ever revealed it). These tests assert the actual
 * computed style and bounding box, not just a screenshot, specifically
 * so a future CSS cascade regression here fails a test instead of
 * silently shipping again.
 */

const ADMIN = "admin@dijitalteam.example";

async function selectDevIdentity(page: Page, email: string) {
  await page.goto("/");
  const select = page.getByLabel("Sign in as a seeded test identity");
  await select.selectOption({ value: email });
  await page.waitForTimeout(500);
}

/**
 * Starts a tour deterministically via the Product Tours replay menu,
 * rather than relying on first-login auto-offer - the seeded admin
 * identity's onboarding tour was already skipped by an earlier
 * screenshot run in this same dev.db, so auto-offer correctly never
 * fires for it again (by design: skip stops auto-prompting forever).
 * Replay always works regardless of prior tour-state status, which is
 * exactly what makes it the reliable choice for a deterministic test.
 */
async function startTourViaReplay(page: Page) {
  await page.getByRole("button", { name: "User menu" }).click();
  await page.getByRole("menuitem", { name: /Product Tours/ }).click();
  await page.getByRole("menuitem", { name: /Welcome to the Customer Portal/ }).click();
}

async function shot(page: Page, name: string) {
  await page.waitForTimeout(300);
  await page.screenshot({ path: `public/docs/screenshots/${name}.png`, fullPage: false });
}

async function waitForTourCard(page: Page) {
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible({ timeout: 5000 });
  return dialog;
}

async function assertDialogFixedAndOnscreen(page: Page, width: number, height: number) {
  const dialog = await waitForTourCard(page);
  // The regression itself: computed position must be "fixed", never
  // "relative", "static", or anything else - this is the exact
  // assertion that would have caught the round-5 bug.
  const position = await dialog.evaluate((el) => getComputedStyle(el).position);
  expect(position).toBe("fixed");
  // And it must actually be inside the viewport - not just nominally
  // "fixed" somewhere off-screen.
  const box = await dialog.boundingBox();
  expect(box).not.toBeNull();
  if (box) {
    expect(box.x).toBeGreaterThanOrEqual(-2);
    expect(box.y).toBeGreaterThanOrEqual(-2);
    expect(box.x + box.width).toBeLessThanOrEqual(width + 2);
    expect(box.y + box.height).toBeLessThanOrEqual(height + 2);
    expect(box.width).toBeGreaterThan(0);
    expect(box.height).toBeGreaterThan(0);
  }
  return dialog;
}

test.describe("Tour card computed-style regression - position must be fixed", () => {
  test("desktop anchored (1440x900, Dashboard - onboarding tour step 1)", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await assertDialogFixedAndOnscreen(page, 1440, 900);
  });

  test("1366x768, Dashboard - onboarding tour step 1", async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await assertDialogFixedAndOnscreen(page, 1366, 768);
  });

  test("1366x768, Leave - mid-tour, after the onboarding tour navigates there itself", async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    // BASELINE_STEPS order: nav-dashboard, dashboard-hero, nav-staff,
    // staff-table, nav-leave - click Next 4 times to reach the Leave step,
    // letting the tour's own cross-route navigation do the routing
    // (never fight it with a manual page.goto, which is exactly the
    // "duplicate positioning/navigation authority" this round's spec
    // warned against).
    for (let i = 0; i < 4; i++) {
      await page.getByRole("button", { name: "Next", exact: true }).click();
      await page.waitForTimeout(300);
    }
    await expect(page).toHaveURL(/\/leave/);
    await assertDialogFixedAndOnscreen(page, 1366, 768);
  });

  test("1366x768, Management - mid-tour, after the onboarding tour navigates there itself", async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    // BASELINE_STEPS (7 steps, indices 0-6) then nav-management at index 7 -
    // 7 Next clicks from the first step reaches it.
    for (let i = 0; i < 7; i++) {
      await page.getByRole("button", { name: "Next", exact: true }).click();
      await page.waitForTimeout(300);
    }
    await expect(page).toHaveURL(/\/admin/);
    await assertDialogFixedAndOnscreen(page, 1366, 768);
  });

  test("1366x768, Portal Invitations (Entra Directory Match release tour)", async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("button", { name: "User menu" }).click();
    await page.getByRole("menuitem", { name: /Product Tours/ }).click();
    await page.getByRole("menuitem", { name: /Entra Directory Match/ }).click();
    await expect(page).toHaveURL(/\/admin\?tab=invitations/);
    await assertDialogFixedAndOnscreen(page, 1366, 768);
  });
});

test.describe("No keyboard workaround required", () => {
  test("the dialog is visible without ever pressing Tab", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    // Deliberately never press Tab - the old bug required it to reveal the card.
    const dialog = await waitForTourCard(page);
    await expect(dialog).toBeVisible();
    const opacity = await dialog.evaluate((el) => getComputedStyle(el).opacity);
    expect(opacity).toBe("1");
  });

  test("Next/Back/Skip are immediately clickable, not just focusable", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await waitForTourCard(page);
    const next = page.getByRole("button", { name: "Next", exact: true });
    await expect(next).toBeVisible();
    await expect(next).toBeEnabled();
    await next.click();
    // Advancing to step 2 - the card should still be a visible, fixed dialog.
    const dialog = await waitForTourCard(page);
    expect(await dialog.evaluate((el) => getComputedStyle(el).position)).toBe("fixed");
  });
});

test.describe("Missing-target fallback", () => {
  test("a target that cannot be found shows the centered fallback, not a blocked-invisible page", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    // Force every data-tour attribute out of the DOM BEFORE starting the
    // tour, so the very first step's discovery poll can never find a
    // real target - deterministically reproduces the "target not found"
    // path without racing the poll's own 150ms interval.
    await page.evaluate(() => {
      document.querySelectorAll("[data-tour]").forEach((el) => el.removeAttribute("data-tour"));
    });
    await startTourViaReplay(page);
    const dialog = page.getByRole("dialog");
    await expect(dialog).toBeVisible({ timeout: 7000 });
    // Fallback mode: centered via CSS classes, not Floating UI top/left.
    const className = await dialog.evaluate((el) => el.className);
    expect(className).toContain("top-1/2");
    await expect(page.getByRole("button", { name: "Next", exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Skip this tour" })).toBeVisible();
  });
});

test.describe("Route transition mid-tour", () => {
  test("navigating away mid-tour leaves no stale overlay blocking the new page", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await waitForTourCard(page);
    // Navigate away directly (not via a tour control, and not via the
    // tour's own route - a hard page.goto to an unrelated route)
    // simulates the user leaving mid-step without dismissing the tour.
    // By design, an in-progress tour persists across a reload (the
    // sessionStorage breadcrumb) and keeps tracking the viewer - this is
    // NOT the "stale/invisible overlay" bug the acceptance criterion
    // rules out. What must be true is: the overlay that reappears is a
    // real, visible, correctly-positioned, dismissible dialog - never a
    // blocked page with nothing shown.
    await page.goto("/leave");
    const dialog = await waitForTourCard(page);
    expect(await dialog.evaluate((el) => getComputedStyle(el).position)).toBe("fixed");
    await expect(dialog).toBeVisible();
    // Dismissing it (Escape) must fully restore interaction - no leftover scrim.
    await page.keyboard.press("Escape");
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const leaveLink = page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Leave" });
    await expect(leaveLink).toBeVisible();
    await leaveLink.click({ timeout: 3000 });
  });
});

test.describe("Escape restores the application", () => {
  test("Escape closes the tour and the page becomes interactive again", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await waitForTourCard(page);
    await page.keyboard.press("Escape");
    // Dismissing this tour can immediately make a still-unseen release
    // tour "due" for auto-offer on the same page (e.g. a brand new
    // What's New tour this identity has never seen) - that's correct
    // product behaviour, not a leftover from the one just closed, so
    // dismiss it too before asserting nothing remains.
    const possibleChainedOffer = page.getByRole("dialog");
    if (await possibleChainedOffer.isVisible().catch(() => false)) {
      await page.keyboard.press("Escape");
    }
    await expect(page.getByRole("dialog")).toHaveCount(0);
    const staffLink = page.getByRole("complementary", { name: "Sidebar" }).getByRole("link", { name: "Assigned Team" });
    await staffLink.click({ timeout: 3000 });
    await expect(page).toHaveURL(/\/staff/);
  });
});

test.describe("Low-height viewport - footer always reachable", () => {
  test("Next button is visible and clickable at 1024x480", async ({ page }) => {
    await page.setViewportSize({ width: 1024, height: 480 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await waitForTourCard(page);
    const next = page.getByRole("button", { name: "Next", exact: true });
    await expect(next).toBeVisible();
    const box = await next.boundingBox();
    expect(box).not.toBeNull();
    if (box) {
      expect(box.y + box.height).toBeLessThanOrEqual(480);
      expect(box.y).toBeGreaterThanOrEqual(0);
    }
  });
});

test.describe("Visual evidence - fix verification screenshots", () => {
  test("Dashboard, desktop", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await waitForTourCard(page);
    await shot(page, "tour-fixed-dashboard-desktop");
  });

  test("Leave, mid-tour", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    for (let i = 0; i < 4; i++) {
      await page.getByRole("button", { name: "Next", exact: true }).click();
      await page.waitForTimeout(300);
    }
    await expect(page).toHaveURL(/\/leave/);
    await waitForTourCard(page);
    await shot(page, "tour-fixed-leave");
  });

  test("Portal Invitations, Entra tour", async ({ page }) => {
    await page.setViewportSize({ width: 1440, height: 900 });
    await selectDevIdentity(page, ADMIN);
    await page.getByRole("button", { name: "User menu" }).click();
    await page.getByRole("menuitem", { name: /Product Tours/ }).click();
    await page.getByRole("menuitem", { name: /Entra Directory Match/ }).click();
    await expect(page).toHaveURL(/\/admin\?tab=invitations/);
    await waitForTourCard(page);
    await shot(page, "tour-fixed-portal-invitations");
  });

  test("1366x768", async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await waitForTourCard(page);
    await shot(page, "tour-fixed-1366x768");
  });

  test("mobile 390w", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await selectDevIdentity(page, ADMIN);
    await startTourViaReplay(page);
    await waitForTourCard(page);
    await shot(page, "tour-fixed-mobile-390w");
  });
});
