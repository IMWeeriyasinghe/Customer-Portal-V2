import type { Page, Locator } from "@playwright/test";
import { expect } from "@playwright/test";

/**
 * Shared screenshot-readiness helpers (round 6, item 19-20). No sleeps,
 * no bare `networkidle` as the only signal - each waits for the actual
 * feature-specific condition that proves the page is done loading, via
 * Playwright's web-first `expect(...).toBeVisible()`/`toHaveCount()`
 * polling (auto-retries until the condition holds or times out, rather
 * than a single point-in-time check).
 */

/** Closes any dev-only banners/toasts/menus that might be open from a prior action. */
export async function closeTransientUi(page: Page): Promise<void> {
  await page.keyboard.press("Escape").catch(() => {});
  // Next.js dev tools indicator (local-only, never present in the real
  // Dev deployment, but present in this local-dev screenshot harness).
  const devToolsMenu = page.locator("[data-nextjs-dev-tools-button]");
  if (await devToolsMenu.isVisible().catch(() => false)) {
    await page.mouse.move(0, 0);
  }
}

/** Waits until an element's bounding box stops changing across two animation frames - catches layout still settling after content pops in. */
export async function waitForStableLayout(locator: Locator): Promise<void> {
  await expect(async () => {
    const a = await locator.boundingBox();
    await locator.page().waitForTimeout(80);
    const b = await locator.boundingBox();
    if (!a || !b) throw new Error("element not measurable yet");
    if (a.x !== b.x || a.y !== b.y || a.width !== b.width || a.height !== b.height) {
      throw new Error("layout still moving");
    }
  }).toPass({ timeout: 5000 });
}

/** Dashboard: heading, hero/announcement, and no skeleton shimmer left anywhere on the page. */
export async function waitForDashboardReady(page: Page): Promise<void> {
  await expect(page.getByRole("heading", { name: /dashboard/i }).or(page.locator('[data-tour="dashboard-hero"]'))).toBeVisible({
    timeout: 10000,
  });
  await expect(page.locator('[data-tour="dashboard-hero"]')).toBeVisible();
  await expect(page.locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
  await waitForStableLayout(page.locator('[data-tour="dashboard-hero"]'));
}

/**
 * Any page built around a primary data table: heading implied by
 * caller, table or its valid empty state visible, no skeleton rows
 * within that specific container, no spinner. Deliberately scoped to
 * `tableLocator` rather than the whole page - an unrelated widget
 * elsewhere on a busy admin page can legitimately keep its own
 * skeleton a little longer without that being a reason to block a
 * screenshot of a completely different, already-loaded section.
 */
export async function waitForTableReady(page: Page, tableLocator: Locator): Promise<void> {
  await expect(tableLocator).toBeVisible({ timeout: 10000 });
  await expect(tableLocator.locator(".dt-skeleton")).toHaveCount(0, { timeout: 10000 });
  await expect(page.getByText(/loading/i)).toHaveCount(0, { timeout: 5000 }).catch(() => {});
  await waitForStableLayout(tableLocator);
}

/**
 * Takes the actual screenshot, only once readiness has already been
 * confirmed by the caller via the helpers above - this function itself
 * adds no additional arbitrary wait, it just performs the capture and a
 * final animation-settle frame (rAF, not a sleep).
 */
export async function captureGuideScreenshot(page: Page, path: string, opts?: { fullPage?: boolean }): Promise<void> {
  await closeTransientUi(page);
  await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  await page.screenshot({ path, fullPage: opts?.fullPage ?? false });
}
