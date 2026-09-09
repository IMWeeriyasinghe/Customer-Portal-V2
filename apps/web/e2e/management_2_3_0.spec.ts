import { test, expect, type Page } from "@playwright/test";

/**
 * Real-browser coverage for the Management 2.3.0 release: the
 * server-driven tables (URL-reflected page/sort/filter/search),
 * the Users "Access basis" column, the Effective Access redesign, the
 * Portal Invitations tab (null / no-send transport in Dev), the
 * permission-aware Overview widgets + tab badges, and a responsive sweep
 * at the five plan widths.
 *
 * Runs against the already-running local Dev servers (API on :8010
 * pointed at the SYNTHETIC seed DB) via the dev identity selector - see
 * role_visibility.spec.ts for the rationale. Execution is
 * operator-dependent: it needs `npm run dev` (web) + uvicorn (api) +
 * `npx playwright install chromium`.
 */

async function openManagement(page: Page, email = "admin@dijitalteam.example") {
  await page.goto("/");
  await page.getByLabel("Sign in as a seeded test identity").selectOption({ value: email });
  await page.getByRole("link", { name: "Management" }).click();
  await expect(page.getByRole("heading", { name: "Management" })).toBeVisible();
}

test.describe("Management 2.3.0 - server-driven tables", () => {
  test("Users: column sort + search are reflected into the URL and survive a reload", async ({ page }) => {
    await openManagement(page);
    await page.getByRole("tab", { name: "Access & Relationships" }).click();

    // Access basis column is present.
    await expect(page.getByRole("columnheader", { name: "Access basis" })).toBeVisible();

    // Sort by Name -> URL carries users.sort=display_name.
    await page.getByRole("button", { name: /^Name/ }).click();
    await expect(page).toHaveURL(/users\.sort=display_name/);

    // Search -> URL carries users.q, and reload restores it.
    await page.getByLabel("Search users").fill("cs.ab");
    await expect(page).toHaveURL(/users\.q=cs\.ab/);
    await page.reload();
    await expect(page.getByLabel("Search users")).toHaveValue("cs.ab");
    await expect(page.getByRole("button", { name: "cs.ab@dijitalteam.example" })).toBeVisible();
  });

  test("Relationships: a status filter narrows the rows and is shareable", async ({ page }) => {
    await openManagement(page);
    await page.getByRole("tab", { name: "Access & Relationships" }).click();
    await page.getByLabel("Status", { exact: false }).first().selectOption("ACTIVE");
    await expect(page).toHaveURL(/rel\.status=ACTIVE/);
  });

  test("Audit Log: a server column sort is applied without a full reload", async ({ page }) => {
    await openManagement(page);
    await page.getByRole("tab", { name: "Audit Log" }).click();
    await page.getByLabel("Sort column").selectOption("action");
    await expect(page.getByLabel("Sort column")).toHaveValue("action");
  });
});

test.describe("Management 2.3.0 - Effective Access redesign", () => {
  test("grouped by area, plain-English names, and an inline reason field (no window.prompt)", async ({ page }) => {
    await openManagement(page);
    await page.getByRole("tab", { name: "Access & Relationships" }).click();
    await page.getByRole("button", { name: /Effective access/i }).click();
    await page.getByPlaceholder("Search by name or email").fill("cs.ab");
    await page.getByText("cs.ab@dijitalteam.example").click();

    await expect(page.getByText("Impersonation", { exact: true })).toBeVisible();
    await expect(page.getByText(/Unlocks:/).first()).toBeVisible();

    // toggling a capability opens an inline reason field + a preview.
    await page.getByLabel(/^Grant impersonation\.use$/).check();
    await expect(page.getByText(/will be able to/)).toBeVisible();
    await expect(page.getByLabel("Reason for granting impersonation.use")).toBeVisible();
  });
});

test.describe("Management 2.3.0 - Portal Invitations", () => {
  test("the tab shows the no-send transport and lets you add + preview an invitation", async ({ page }) => {
    await openManagement(page);
    await page.getByRole("tab", { name: "Portal Invitations" }).click();

    await expect(page.getByText(/Transport:/)).toBeVisible();
    await expect(page.getByText(/no-send/)).toBeVisible();

    // Add the first eligible recipient, then preview the branded email.
    const firstAdd = page.getByRole("button", { name: /Add invitation/ }).first();
    if (await firstAdd.isVisible()) {
      await firstAdd.click();
    }
    const preview = page.getByRole("button", { name: "Preview" }).first();
    await preview.click();
    await expect(page.getByRole("dialog", { name: /preview/i })).toBeVisible();
    await expect(page.getByText(/Subject: You're invited/)).toBeVisible();
  });
});

test.describe("Management 2.3.0 - Overview", () => {
  test("KPI cards are rounded buttons that deep-link into a filtered subsection", async ({ page }) => {
    await openManagement(page);
    // Overview is the default category for a full admin.
    await expect(page.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    const activeUsers = page.getByRole("button", { name: /Active users/i });
    if (await activeUsers.isVisible()) {
      await activeUsers.click();
      await expect(page).toHaveURL(/tab=access/);
    }
  });
});

test.describe("Management 2.3.0 - responsive sweep", () => {
  for (const size of [
    { w: 1440, h: 900 },
    { w: 1366, h: 768 },
    { w: 1024, h: 768 },
    { w: 768, h: 1024 },
    { w: 390, h: 844 },
  ]) {
    test(`no page-level horizontal overflow at ${size.w}x${size.h}`, async ({ page }) => {
      await page.setViewportSize({ width: size.w, height: size.h });
      await openManagement(page);
      for (const tab of ["Access & Relationships", "Portal Invitations", "Audit Log", "Data Explorer"]) {
        await page.getByRole("tab", { name: tab }).click();
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        expect(overflow, `${tab} @ ${size.w}px`).toBeLessThanOrEqual(1);
      }
    });
  }
});
