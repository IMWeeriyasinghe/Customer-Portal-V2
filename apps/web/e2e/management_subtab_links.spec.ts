import { expect, test, type Page } from "@playwright/test";

/** Management sub-tabs can be linked to (used by the Portal Assistant and Help Centre). */
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8010";
const ADMIN = "admin@dijitalteam.example";
const TOURS = [
  "onboarding-client-user", "onboarding-client-manager", "onboarding-diji-cs", "onboarding-portal-admin",
  "release-2.10.0-team-visibility", "release-2.13.0-entra-directory-match", "release-2.14.0-product-tours-help",
];

async function signIn(page: Page) {
  for (const id of TOURS) {
    await page.request.post(`${API}/api/v1/me/tours/${id}`, {
      headers: { "X-Dev-User-Email": ADMIN },
      data: { status: "skipped", last_step_index: 0 },
    });
  }
  await page.goto("/");
  await page.getByLabel("Sign in as a seeded test identity").selectOption({ value: ADMIN });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible({ timeout: 20_000 });
}

const LINKS = [
  ["/admin?tab=access&acctab=lookup", "Access Lookup"],
  ["/admin?tab=access&acctab=effective", "Effective Access"],
  ["/admin?tab=team&teamtab=preassignments", "Preassignments"],
  ["/admin?tab=invitations&invtab=history", "Invitations & History"],
  ["/admin?tab=audit&audittab=retention", "Retention & Legal Holds"],
] as const;

test.describe("Management sub-tab links", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test.setTimeout(120_000);

  test("each link opens its sub-tab and keeps its address", async ({ page }) => {
    await signIn(page);
    for (const [href, name] of LINKS) {
      await page.goto(href);
      await expect(page.getByRole("tab", { name, exact: true })).toHaveAttribute("aria-selected", "true", {
        timeout: 20_000,
      });
      const wanted = new URL(href, "http://x").searchParams;
      const actual = new URL(page.url()).searchParams;
      for (const [key, value] of wanted) expect(actual.get(key)).toBe(value);
    }
    await page.goto("/admin?tab=merchandise&merchtab=settings");
    await expect(page.getByRole("button", { name: "Settings", exact: true })).toHaveClass(/border-orange-500/, {
      timeout: 20_000,
    });
  });

  test("changing a sub-tab and then the main tab does not freeze the page", async ({ page }) => {
    await signIn(page);
    await page.goto("/admin?tab=access");
    await page.getByRole("tab", { name: "Relationships", exact: true }).click({ timeout: 20_000 });
    await page.getByRole("tab", { name: /^Team Assignments/ }).click();
    await expect(page).toHaveURL(/tab=team/);
    await page.waitForTimeout(1000);
    await expect(page).toHaveURL(/tab=team/);
    await page.getByRole("tab", { name: "Preassignments", exact: true }).click();
    await expect(page).toHaveURL(/teamtab=preassignments/);
  });

  test("the assistant can open the same sub-tab again after the user moves away", async ({ page }) => {
    await signIn(page);
    await page.getByRole("button", { name: "Open Portal Assistant" }).click();
    const lookup = page.getByRole("tab", { name: "Access Lookup", exact: true });
    for (let i = 0; i < 2; i += 1) {
      await page.getByLabel("Ask a question").fill("Take me to Access Lookup");
      await page.getByRole("button", { name: "Send", exact: true }).click();
      await expect(lookup).toHaveAttribute("aria-selected", "true", { timeout: 20_000 });
      if (i === 0) {
        await page.getByRole("tab", { name: "Users", exact: true }).click();
        await expect(lookup).toHaveAttribute("aria-selected", "false");
      }
    }
  });

  test("a Retention link falls back to Audit Events without permission", async ({ page }) => {
    // The real /me response, reduced to the operational audit permission.
    await page.route(`${API}/api/v1/me`, async (route) => {
      const response = await route.fetch();
      const me = await response.json();
      const reduced = {
        ...me,
        is_portal_admin: false,
        roles: [],
        permissions: ["dashboard.view", "operational_audit.view"],
      };
      await route.fulfill({ response, json: reduced });
    });
    await signIn(page);
    await page.goto("/admin?tab=audit&audittab=retention");
    await expect(page.getByRole("heading", { name: "Audit history" })).toBeVisible({ timeout: 20_000 });
    await expect(page).toHaveURL(/audittab=events/);
  });
});
