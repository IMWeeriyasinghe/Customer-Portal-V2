import { expect, test, type Page } from "@playwright/test";

/**
 * Scenarios G, H, M and N in the real app, against real server changes.
 * Needs e2e/support/scenario_api.py, so it is skipped unless HELP_SCENARIOS=1.
 * The database is synthetic and every integration is off.
 */
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8010";
const SHOTS = process.env.E2E_SHOTS_DIR;
const ADMIN = "admin@dijitalteam.example";
const CUSTOMER = "client.user.a@acme.example";
const MARKER = "Wombatberry";
const TOURS = [
  "onboarding-client-user", "onboarding-client-manager", "onboarding-diji-cs", "onboarding-portal-admin",
  "release-2.10.0-team-visibility", "release-2.13.0-entra-directory-match", "release-2.14.0-product-tours-help",
];

async function signIn(page: Page, email: string, path = "/") {
  for (const id of TOURS) {
    await page.request.post(`${API}/api/v1/me/tours/${id}`, {
      headers: { "X-Dev-User-Email": email }, data: { status: "skipped", last_step_index: 0 },
    });
  }
  await page.goto("/");
  await page.getByLabel("Sign in as a seeded test identity").selectOption({ value: email });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible({ timeout: 20_000 });
  if (path !== "/") await page.goto(path);
}

/** Records every API request that could change something. Help questions only read. */
function watchForChanges(page: Page) {
  const changes: string[] = [];
  page.on("request", (request) => {
    const { origin, pathname } = new URL(request.url());
    if (origin !== new URL(API).origin || ["GET", "OPTIONS"].includes(request.method())) return;
    const readOnly = /^\/api\/v1\/help\/(search|assistant(\/suggestions)?)$/.test(pathname);
    // Marking a What's New card as seen is existing page behaviour, not the assistant.
    if (!readOnly && !pathname.includes("whats-new")) changes.push(`${request.method()} ${pathname}`);
  });
  return changes;
}

async function openAssistant(page: Page) {
  await page.getByRole("button", { name: "Open Portal Assistant" }).click();
  const panel = page.getByRole("dialog", { name: "Portal Assistant" });
  await expect(panel.getByText("Suggested questions")).toBeVisible({ timeout: 20_000 });
  return panel;
}

async function ask(page: Page, question: string) {
  const replies = page.getByRole("log").getByText("Portal Assistant: ");
  const before = await replies.count();
  await page.getByLabel("Ask a question").fill(question);
  await page.keyboard.press("Enter");
  await expect(replies).toHaveCount(before + 1);
}

async function recheck(page: Page) {
  await page.evaluate(() => window.dispatchEvent(new Event("focus")));
}

async function shot(page: Page, name: string) {
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/${name}.png` });
}

const scenario = (page: Page, path: string) => page.request.post(`${API}/__scenario/${path}`);

test.describe("Help scenarios with real server changes", () => {
  test.skip(process.env.HELP_SCENARIOS !== "1", "Needs e2e/support/scenario_api.py");
  test.use({ viewport: { width: 1440, height: 900 } });
  test.setTimeout(90_000);

  test.beforeEach(async ({ page }) => {
    expect(["127.0.0.1", "localhost"]).toContain(new URL(API).hostname);
    expect((await scenario(page, "guide/off")).ok()).toBe(true);
    expect((await scenario(page, "environment/dev")).ok()).toBe(true);
  });
  test.afterEach(async ({ page }) => {
    await scenario(page, "guide/off");
    await scenario(page, "environment/dev");
  });

  test("G: one change updates the guide, search and the assistant", async ({ page }) => {
    await signIn(page, CUSTOMER, "/help?article=calendar");
    await expect(page.getByRole("heading", { name: "Using the Calendar" })).toBeVisible();
    await expect(page.getByText(MARKER)).toHaveCount(0);

    await scenario(page, "guide/on");
    const changes = watchForChanges(page);
    await page.reload();
    await expect(page.getByRole("heading", { name: `${MARKER} calendar` })).toBeVisible();
    await shot(page, "scenario-G-article");
    await page.getByLabel("Search the user guide").fill(MARKER);
    await expect(page.getByRole("region", { name: "Search results" }).getByText(`${MARKER} calendar`).first()).toBeVisible();
    await shot(page, "scenario-G-search");
    const panel = await openAssistant(page);
    await ask(page, `${MARKER} calendar`);
    await expect(panel.getByText(`${MARKER} calendar answer.`)).toBeVisible();
    await shot(page, "scenario-G-assistant");
    expect(changes).toEqual([]);
  });

  test("H: View-As replaces the administrator's help, then gives it back", async ({ page }) => {
    await signIn(page, ADMIN, "/admin?tab=impersonation");
    await openAssistant(page);
    await ask(page, "How do I place a legal hold?");
    const panel = page.getByRole("dialog", { name: "Portal Assistant" });
    await expect(panel.getByText(/legal hold/i).nth(1)).toBeVisible();
    await page.getByRole("button", { name: "Minimise Portal Assistant" }).click();

    await page.getByRole("main").getByLabel("View-As: target person").click();
    await page.getByRole("option", { name: /client\.user\.a/ }).first().click();
    await page.getByPlaceholder(/support ticket/).fill("Scenario H");
    await page.getByRole("button", { name: /^Start (view-as|preview)$/ }).click();
    const exit = page.getByRole("button", { name: "Exit view" });
    await expect(exit).toBeVisible();

    const changes = watchForChanges(page);
    const open = page.getByRole("button", { name: "Open Portal Assistant" });
    await expect(open).toBeVisible();
    await open.click();
    await expect(panel.getByText("Suggested questions")).toBeVisible();
    await expect(panel.getByText(/legal hold/i)).toHaveCount(0);
    await ask(page, "How do I place a legal hold?");
    await expect(panel.getByText(/Retention|Management, Audit/)).toHaveCount(0);
    await shot(page, "scenario-H-assistant");
    await page.getByRole("link", { name: "Open Help Centre" }).click();
    await expect(page.getByRole("region", { name: "Popular topics" })).toBeVisible();
    await expect(page.getByText(/Management:/)).toHaveCount(0);
    await shot(page, "scenario-H-help");
    expect(changes).toEqual([]);

    await exit.click();
    await expect(exit).toHaveCount(0);
    await page.goto("/help?article=audit-retention");
    await expect(page.getByRole("heading", { name: /Review audit retention/ })).toBeVisible();
  });

  test("M: gaining and losing a permission updates open help and erases old answers", async ({ page }) => {
    const me = await (await page.request.get(`${API}/api/v1/me`, { headers: { "X-Dev-User-Email": CUSTOMER } })).json();
    const permission = `${API}/api/v1/admin/users/${me.user_id}/permissions`;
    const admin = { "X-Dev-User-Email": ADMIN };
    const key = "portal_invitations.manage";
    await page.request.delete(`${permission}/${key}`, { headers: admin }); // left by an earlier failed run
    const granted = await page.request.post(permission, {
      headers: admin, data: { permission_key: key, reason: "Scenario M" },
    });
    expect(granted.ok()).toBe(true);
    try {
      await signIn(page, CUSTOMER, "/help?article=invitation-send");
      await expect(page.getByRole("heading", { name: "Preview and send a portal invitation" })).toBeVisible();
      const panel = await openAssistant(page);
      await ask(page, "Preview and send a portal invitation");
      await expect(panel.getByText(/Add the person from Eligible Recipients/)).toBeVisible();
      await shot(page, "scenario-M-before");

      const changes = watchForChanges(page);
      expect((await page.request.delete(`${permission}/${key}`, { headers: admin })).ok()).toBe(true);
      await recheck(page);
      await expect(panel.getByText(/Add the person from Eligible Recipients/)).toHaveCount(0);
      await expect(page.getByRole("heading", { name: "Preview and send a portal invitation" })).toHaveCount(0);
      await expect(page.getByText("This article isn't available")).toBeVisible();
      await ask(page, "Preview and send a portal invitation");
      await expect(panel.getByText(/Eligible Recipients/)).toHaveCount(0);
      await shot(page, "scenario-M-after");
      expect(changes).toEqual([]);
    } finally {
      await page.request.delete(`${permission}/${key}`, { headers: admin });
    }
  });

  test("N: Production rules hide a test-environment feature everywhere in Help", async ({ page }) => {
    await signIn(page, ADMIN, "/help?article=delivery-controls");
    await expect(page.getByRole("heading", { name: "Review approved test recipients" })).toBeVisible();
    await shot(page, "scenario-N-dev");

    await scenario(page, "environment/prod");
    const changes = watchForChanges(page);
    await recheck(page);
    await expect(page.getByText("This article isn't available")).toBeVisible();
    await expect(page.getByRole("navigation", { name: "User Guide topics" }).getByText("Review approved test recipients")).toHaveCount(0);
    await page.getByLabel("Search the user guide").fill("delivery controls");
    await expect(page.getByRole("region", { name: "Search results" }).getByRole("status")).not.toHaveText("Searching…");
    await expect(page.getByRole("region", { name: "Search results" }).getByText("Review approved test recipients")).toHaveCount(0);
    const panel = await openAssistant(page);
    await ask(page, "Take me to Delivery Controls");
    expect(new URL(page.url()).pathname).toBe("/help");
    await expect(panel.getByRole("button", { name: "Open Delivery Controls" })).toHaveCount(0);
    await shot(page, "scenario-N-prod");
    expect(changes).toEqual([]);
  });
});
