import { expect, test, type Page } from "@playwright/test";

/** Portal Assistant against the real local API and synthetic data (see playwright.config.ts). */
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8010";
const SHOTS = process.env.E2E_SHOTS_DIR;
const ADMIN = "admin@dijitalteam.example";
const TOURS = [
  "onboarding-client-user", "onboarding-client-manager", "onboarding-diji-cs", "onboarding-portal-admin",
  "release-2.10.0-team-visibility", "release-2.13.0-entra-directory-match", "release-2.14.0-product-tours-help",
];

async function customerEmail(page: Page): Promise<string> {
  const identities: { email: string }[] = await (await page.request.get(`${API}/api/v1/dev/identities`)).json();
  for (const { email } of identities) {
    const me = await (
      await page.request.get(`${API}/api/v1/me`, { headers: { "X-Dev-User-Email": email } })
    ).json();
    const isCustomer = me.client_relationships?.some((r: { assignment_type: string }) => r.assignment_type === "CLIENT_USER");
    if (isCustomer && !me.is_portal_admin && me.client_services?.merchandise) return email;
  }
  throw new Error("No seeded Client User with merchandise access");
}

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

async function openAssistant(page: Page) {
  await page.getByRole("button", { name: "Open Portal Assistant" }).click();
  const panel = page.getByRole("dialog", { name: "Portal Assistant" });
  await expect(panel.getByText("I'm your Customer Portal Assistant")).toBeVisible({ timeout: 20_000 });
  return panel;
}

async function ask(page: Page, question: string) {
  await page.getByLabel("Ask a question").fill(question);
  await page.getByRole("button", { name: "Send", exact: true }).click();
}

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

test.describe("Portal Assistant", () => {
  test.setTimeout(90_000);

  test("is not offered when signed out, and loads only the tour list before it is opened", async ({ page }) => {
    const help: string[] = [];
    page.on("request", (r) => {
      // The tour list is the one help request allowed at startup.
      const { pathname } = new URL(r.url());
      if (pathname.startsWith("/api/v1/help") && pathname !== "/api/v1/help/tours") help.push(pathname);
    });
    await page.goto("/");
    await expect(page.getByLabel("Sign in as a seeded test identity")).toBeVisible({ timeout: 20_000 });
    await expect(page.getByRole("button", { name: "Open Portal Assistant" })).toHaveCount(0);
    await signIn(page, ADMIN);
    await expect(page.getByRole("button", { name: "Open Portal Assistant" })).toBeVisible();
    await expect(page.getByRole("dialog", { name: "Portal Assistant" })).toHaveCount(0);
    expect(help).toEqual([]);
  });

  test("guides a customer, navigates on request and keeps the conversation", async ({ page }) => {
    await signIn(page, await customerEmail(page));
    await shot(page, "launcher");
    const panel = await openAssistant(page);
    await shot(page, "welcome");
    await ask(page, "How do I order merchandise?");
    await expect(panel.getByRole("link", { name: /View full guide/ })).toBeVisible();
    await expect(panel.getByText("You: How do I order merchandise?")).toBeInViewport();
    // Scrolling an answer must never scroll the panel's own header away.
    await expect(panel.getByRole("button", { name: /^Close Portal Assistant/ })).toBeInViewport({ ratio: 1 });
    expect(await panel.evaluate((el) => el.scrollTop)).toBe(0);
    const header = await page.getByRole("banner").first().boundingBox();
    const box = await panel.boundingBox();
    expect(box!.y).toBeGreaterThanOrEqual(header!.y + header!.height);
    await shot(page, "answer");
    await expect(page).toHaveURL(/:\d+\/$/);

    await ask(page, "Take me to Merchandise Requests");
    await expect(page).toHaveURL(/\/services\/merchandise$/, { timeout: 30_000 });
    await expect(panel.getByText("You: How do I order merchandise?").first()).toBeVisible();
    await shot(page, "navigated");

    await panel.getByRole("button", { name: "Minimise Portal Assistant" }).click();
    await expect(page.getByRole("button", { name: "Open Portal Assistant" })).toBeFocused();
    await page.getByRole("button", { name: "Open Portal Assistant" }).click();
    await expect(panel.getByText("You: How do I order merchandise?").first()).toBeVisible();

    await panel.getByRole("button", { name: /^Close Portal Assistant/ }).click();
    const reopened = await openAssistant(page);
    await expect(reopened.getByText("You: How do I order merchandise?")).toHaveCount(0);
  });

  test("gives a customer no administrative guidance", async ({ page }) => {
    await signIn(page, await customerEmail(page));
    const panel = await openAssistant(page);
    await ask(page, "How do I manage roles for portal users?");
    // Customers may be offered their own guides, but never Management steps or links.
    await expect(panel.getByRole("log").getByText(/couldn't find guidance|few topics that might help/)).toBeVisible();
    await expect(panel.getByText(/Manage roles|Portal Administrator/)).toHaveCount(0);
    await expect(panel.getByRole("link", { name: /View full guide/ })).toHaveCount(0);
    await expect(panel.getByText(/Management/)).toHaveCount(0);
    await shot(page, "fallback");
  });

  test("explains a missing external user to an administrator", async ({ page }) => {
    await signIn(page, ADMIN);
    const panel = await openAssistant(page);
    await ask(page, "Why can't I find an external user in Portal Invitations?");
    await expect(panel.getByText(/Being in Microsoft Entra does not add someone/)).toBeVisible();
    await shot(page, "admin-answer");
  });
});

test.describe("Portal Assistant on mobile", () => {
  test.use({ viewport: { width: 390, height: 844 } });
  test.setTimeout(90_000);

  test("opens as a full-screen sheet without sideways scrolling", async ({ page }) => {
    await signIn(page, await customerEmail(page));
    const pageWidth = () => page.evaluate(() => document.documentElement.scrollWidth);
    await page.waitForLoadState("networkidle");
    const before = await pageWidth();
    console.log("mobile page width before opening:", before);
    const panel = await openAssistant(page);
    await ask(page, "How do I order merchandise?");
    await expect(panel.getByRole("link", { name: /View full guide/ })).toBeVisible();
    await shot(page, "mobile-answer");
    const box = await panel.boundingBox();
    expect(box).toMatchObject({ x: 0, y: 0, width: 390 });
    const overflow = await panel.evaluate((el) =>
      [el, ...el.querySelectorAll("*")].filter((e) => e.getBoundingClientRect().right > window.innerWidth + 1).length,
    );
    expect(overflow).toBe(0);
    // Any width the page already had is not the assistant's; it must add none.
    expect(await pageWidth()).toBeLessThanOrEqual(before);
  });
});
