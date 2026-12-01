import { expect, test, type Page } from "@playwright/test";

/** Help Centre against the real local API and synthetic data (see playwright.config.ts). */
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8010";
const SHOTS = process.env.E2E_SHOTS_DIR;
const ADMIN = "admin@dijitalteam.example";
const CUSTOMER = "client.user.a@acme.example";
const TOURS = [
  "onboarding-client-user", "onboarding-client-manager", "onboarding-diji-cs", "onboarding-portal-admin",
  "release-2.10.0-team-visibility", "release-2.13.0-entra-directory-match", "release-2.14.0-product-tours-help",
];

async function signIn(page: Page, email: string) {
  for (const id of TOURS) {
    await page.request.post(`${API}/api/v1/me/tours/${id}`, {
      headers: { "X-Dev-User-Email": email },
      data: { status: "skipped", last_step_index: 0 },
    });
  }
  await page.goto("/");
  await page.getByLabel("Sign in as a seeded test identity").selectOption({ value: email });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible({ timeout: 20_000 });
}

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

test.describe("Help Centre", () => {
  test.use({ viewport: { width: 1440, height: 900 } });
  test.setTimeout(90_000);

  test("an administrator can browse, search and open a full workflow", async ({ page }) => {
    await signIn(page, ADMIN);
    await page.goto("/help");
    await expect(page.getByRole("region", { name: "Popular topics" })).toBeVisible({ timeout: 20_000 });
    await shot(page, "landing-admin");
    await page.getByLabel("Search the user guide").fill("guest user not showing");
    await expect(page.getByRole("link", { name: /Who appears in Eligible Recipients/ }).first()).toBeVisible();
    await shot(page, "search");
    await page.goto("/help?article=customer-onboarding");
    await expect(page.getByRole("heading", { name: "Onboard an external customer" })).toBeVisible({ timeout: 20_000 });
    await shot(page, "article-admin");
  });

  test("an old link still opens its article and its feature", async ({ page }) => {
    await signIn(page, CUSTOMER);
    await page.goto("/help?section=leave");
    await expect(page).toHaveURL(/\/help\?article=leave$/);
    await expect(page.getByRole("heading", { name: "Use the Leave page" })).toBeVisible({ timeout: 20_000 });
    await shot(page, "article-customer");
    await page.getByRole("button", { name: "Open Leave" }).click();
    await expect(page).toHaveURL(/\/leave$/, { timeout: 20_000 });
  });

  test("a customer sees no management guidance, even through a direct link", async ({ page }) => {
    await signIn(page, CUSTOMER);
    const bodies: string[] = [];
    page.on("response", async (r) => {
      if (r.url().includes("/api/v1/help")) bodies.push(await r.text().catch(() => ""));
    });
    await page.goto("/help?article=customer-onboarding");
    await expect(page.getByText("This article isn't available")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByRole("navigation", { name: "User Guide topics" }).getByText(/Management/)).toHaveCount(0);
    expect(bodies.length).toBeGreaterThan(0);
    expect(bodies.join(" ")).not.toMatch(/Eligible Recipients|Preassignment|Management:/);
  });
});

test.describe("Help Centre on mobile", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("topics are collapsible and the guide fits the screen", async ({ page }) => {
    test.setTimeout(90_000);
    await signIn(page, CUSTOMER);
    await page.goto("/help?article=leave");
    await expect(page.getByRole("heading", { name: "Use the Leave page" })).toBeVisible({ timeout: 20_000 });
    await shot(page, "article-mobile");
    const wide = await page
      .locator("#main-content")
      .evaluate((el) => [...el.querySelectorAll("*")].filter((e) => e.getBoundingClientRect().right > 391).length);
    expect(wide).toBe(0);
    await page.getByRole("button", { name: "Browse topics" }).click();
    await expect(page.getByRole("link", { name: "Guide home" })).toBeVisible();
  });

  test("keeps keyboard focus inside the help drawer, and returns it afterwards", async ({ page }) => {
    await signIn(page, CUSTOMER);
    await page.goto("/leave");
    const link = page.getByRole("button", { name: /How does this work/ }).first();
    await link.focus();
    await page.keyboard.press("Enter");
    const drawer = page.getByRole("dialog");
    await expect(drawer.getByText("Understanding leave balances").first()).toBeVisible();
    const inside = () => page.evaluate(() => Boolean(document.activeElement?.closest('[role="dialog"]')));
    for (const key of ["Tab", "Shift+Tab"]) {
      for (let i = 0; i < 14; i++) {
        await page.keyboard.press(key);
        expect(await inside(), `${key} ${i + 1} left the drawer`).toBe(true);
      }
    }
    await page.keyboard.press("Escape");
    await expect(drawer).toHaveCount(0);
    await expect(link).toBeFocused();
  });

  test("gives every assistant control a large enough touch target on a phone", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await signIn(page, CUSTOMER);
    await page.goto("/leave");
    await page.getByRole("button", { name: "Open Portal Assistant" }).click();
    const panel = page.getByRole("dialog", { name: "Portal Assistant" });
    await expect(panel.getByText("Suggested questions")).toBeVisible();
    const heights = await panel.locator("button, a").evaluateAll((all) => all.map((e) => e.getBoundingClientRect().height));
    expect(Math.min(...heights)).toBeGreaterThanOrEqual(44);
  });
});
