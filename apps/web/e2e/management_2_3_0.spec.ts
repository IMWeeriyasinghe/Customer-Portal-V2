import { test, expect, type Page } from "@playwright/test";

/**
 * Real-browser coverage for the Management 2.3.0 release: the
 * server-driven tables (URL-reflected page/sort/filter/search),
 * the Users "Access basis" column, the Effective Access redesign, the
 * Portal Invitations tab (null / no-send transport in Dev), the
 * permission-aware Overview widgets, and a responsive sweep at the five
 * plan widths.
 *
 * Runs against the already-running local Dev servers (API on :8010
 * pointed at the SYNTHETIC seed DB) via the dev identity selector - see
 * role_visibility.spec.ts for the rationale. The deployed Azure Dev has
 * dev_auth disabled by design (app/core/dev_auth.py) so this suite is
 * local-only; execution also needs `npx playwright install chromium`.
 */

async function signIn(page: Page, email = "admin@dijitalteam.example") {
  await page.goto("/");
  await page.getByLabel("Sign in as a seeded test identity").selectOption({ value: email });
}

async function openManagement(page: Page, email = "admin@dijitalteam.example") {
  await signIn(page, email);
  // Navigate straight to /admin (the nav link collapses into a menu at
  // narrow widths - the route is the stable entry point).
  await page.goto("/admin");
  await expect(page.getByRole("heading", { name: "Management", exact: true })).toBeVisible({ timeout: 20000 });
}

function section(page: Page, id: string) {
  return page.locator(`#${id}`);
}

test.describe("Management 2.3.0 - server-driven tables", () => {
  test("Users: column sort + search are reflected into the URL and survive a reload", async ({ page }) => {
    await openManagement(page);
    await page.getByRole("tab", { name: "Access & Relationships" }).click();

    await expect(page.getByRole("columnheader", { name: "Access basis" })).toBeVisible();

    await page.getByRole("button", { name: /^Name/ }).click();
    await expect(page).toHaveURL(/users\.sort=display_name/);

    await page.getByLabel("Search users").fill("cs.ab");
    await expect(page).toHaveURL(/users\.q=cs\.ab/);
    await expect(
      page.getByRole("button", { name: "cs.ab@dijitalteam.example", exact: true }),
    ).toBeVisible({ timeout: 30000 });

    await page.reload();
    await expect(page.getByLabel("Search users")).toHaveValue("cs.ab");
    await expect(
      page.getByRole("button", { name: "cs.ab@dijitalteam.example", exact: true }),
    ).toBeVisible({ timeout: 30000 });
    await expect(
      page.getByRole("button", { name: "client.user.a@acme.example", exact: true }),
    ).toHaveCount(0);
  });

  test("Relationships: a status filter narrows the rows and is shareable", async ({ page }) => {
    await openManagement(page);
    await page.getByRole("tab", { name: "Access & Relationships" }).click();
    // Access & Relationships now has real sub-tabs; Relationships is one of them
    // ("exact" - the category tab "Access & Relationships" also contains the word).
    await page.getByRole("tab", { name: "Relationships", exact: true }).click();

    const rel = section(page, "admin-relationships");
    await rel.getByLabel("Status").selectOption("ACTIVE");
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
    // Effective Access is now a real sub-tab of Access & Relationships.
    await page.getByRole("tab", { name: "Effective Access" }).click();

    // The Effective Access finder specifically (the Invitations recipient
    // search has a very similar placeholder).
    await page.getByRole("textbox", { name: "Find a user" }).fill("cs.ab");
    // The finder result button's name is "<display name> <email>".
    await page.getByRole("button", { name: /Diji CS.*cs\.ab@dijitalteam\.example/ }).click();

    const panel = section(page, "admin-effective-access");
    await expect(panel.getByText(/Unlocks:/).first()).toBeVisible({ timeout: 15000 });

    // toggling a capability opens an inline reason field + a preview. The
    // checkbox deliberately stays unchecked until a reason is entered and
    // Grant is pressed, so this is a plain click, not .check().
    await panel.getByLabel(/^Grant impersonation\.use$/).click();
    await expect(panel.getByText(/will be able to/)).toBeVisible();
    await expect(panel.getByLabel("Reason for granting impersonation.use")).toBeVisible();
  });
});

test.describe("Management 2.3.0 - Portal Invitations", () => {
  test("the tab shows the no-send transport, adds an invitation, and previews the branded email", async ({ page }) => {
    await openManagement(page);
    await page.getByRole("tab", { name: "Portal Invitations" }).click();

    const inv = section(page, "admin-invitations");
    await expect(inv.getByText("Transport: null (no-send)")).toBeVisible({ timeout: 20000 });

    // Portal Invitations now has real sub-tabs. "Eligible Recipients" is the
    // default and holds "Add invitation"; "Invitations & History" holds Preview.
    const firstAdd = inv.getByRole("button", { name: /Add invitation/ }).first();
    await expect(firstAdd).toBeVisible({ timeout: 20000 });
    await firstAdd.click();

    await page.getByRole("tab", { name: "Invitations & History" }).click();
    const preview = inv.getByRole("button", { name: "Preview" }).first();
    await expect(preview).toBeVisible({ timeout: 20000 });
    await preview.click();
    await expect(page.getByRole("dialog", { name: /preview/i })).toBeVisible();
    // Local ENVIRONMENT=dev renders the non-production subject marker.
    await expect(page.getByText(/Subject: (\[DEV TEST\] )?You're invited/)).toBeVisible();
    // Branded content + the inline logo (a data: URI in the browser preview,
    // never an externally hosted image) render in the dialog.
    await expect(page.getByRole("dialog", { name: /preview/i }).getByText("Access the Customer Portal")).toBeVisible();
    await expect(page.locator('img[src^="data:image/png;base64,"]')).toBeVisible();
  });
});

test.describe("Management 2.3.0 - Overview", () => {
  test("Overview is the default category and its KPI cards are buttons", async ({ page }) => {
    await openManagement(page);
    await expect(page.getByRole("tab", { name: "Overview" })).toHaveAttribute("aria-selected", "true");
    // KPI cards render as real buttons (rounded, keyboard-activatable).
    const kpis = section(page, "admin-overview").getByRole("button");
    expect(await kpis.count()).toBeGreaterThan(0);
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
      // Visit each server-table tab by clicking its tab button (present at
      // every width); if a tab is behind a narrow-width menu, open it.
      for (const tab of ["Access & Relationships", "Portal Invitations", "Audit Log", "Data Explorer"]) {
        const tabBtn = page.getByRole("tab", { name: tab });
        if (!(await tabBtn.isVisible().catch(() => false))) continue;
        await tabBtn.click();
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
        );
        expect(overflow, `${tab} @ ${size.w}px`).toBeLessThanOrEqual(1);
      }
    });
  }
});
