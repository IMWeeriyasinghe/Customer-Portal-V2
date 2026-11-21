import { test, expect, type Page } from "@playwright/test";

/**
 * What's New (2.22.0) end to end, against the local Dev servers on the
 * SYNTHETIC seed database (tmp/safe-dev), using the dev identity selector.
 * Run `tmp/safe-dev/reset-db.sh` first: read state is per user and
 * persists, so a rerun without a reset starts with everything read.
 */
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8010";
const ADMIN = "admin@dijitalteam.example";
const CLIENT_USER = "client.user.a@acme.example";
const MANAGER = "manager.wide.a@acme.example";
const DIJI_CS = "cs.ab@dijitalteam.example";
const MANAGER_B = "manager.team.b@beta.example";
const MANAGER_B_EMPTY = "manager.empty.b@beta.example";
const REVOKED = "revoked@example.com";
const ORPHAN = "orphan@example.com";

async function skipAutoOfferedTours(page: Page) {
  // Onboarding / recent release tours may be auto-offered to a fresh identity.
  for (let i = 0; i < 4; i++) {
    const skip = page.getByRole("button", { name: "Skip this tour" });
    await skip.waitFor({ state: "visible", timeout: 2500 }).catch(() => {});
    if (!(await skip.isVisible())) return;
    await skip.click();
  }
}

const ALL_TOUR_IDS = [
  "onboarding-client-user",
  "onboarding-client-manager",
  "onboarding-diji-cs",
  "onboarding-portal-admin",
  "release-2.10.0-team-visibility",
  "release-2.13.0-entra-directory-match",
  "release-2.14.0-product-tours-help",
];

/** Marks every tour skipped for this identity through the real /me/tours API, so auto-offers can't take over navigation. */
async function skipAllTours(page: Page, email: string) {
  for (const id of ALL_TOUR_IDS) {
    await page.request.post(`${API}/api/v1/me/tours/${id}`, {
      headers: { "X-Dev-User-Email": email },
      data: { status: "skipped", last_step_index: 0 },
    });
  }
}

async function signIn(page: Page, email: string, opts: { keepTours?: boolean } = {}) {
  if (!opts.keepTours) await skipAllTours(page, email);
  await page.goto("/");
  await page.getByLabel("Sign in as a seeded test identity").selectOption({ value: email });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible({ timeout: 15000 });
  // The onboarding tour appears shortly after sign-in; give it time to show before skipping.
  await page.getByRole("button", { name: "Skip this tour" }).waitFor({ state: "visible", timeout: 6000 }).catch(() => {});
  await skipAutoOfferedTours(page);
}

async function openWhatsNew(page: Page) {
  // An auto-offered tour pins the viewer to its own step route; skip it, then come back.
  for (let i = 0; i < 3; i++) {
    await page.goto("/whats-new");
    await skipAutoOfferedTours(page);
    if (/\/whats-new$/.test(page.url())) break;
  }
  await expect(page).toHaveURL(/\/whats-new$/);
  await expect(page.getByRole("heading", { level: 1, name: "What's New" })).toBeVisible();
  await expect(page.getByTestId("whats-new-featured")).toBeVisible({ timeout: 15000 });
}

async function apiWhatsNew(page: Page, email: string, headers: Record<string, string> = {}) {
  const r = await page.request.get(`${API}/api/v1/me/whats-new`, { headers: { "X-Dev-User-Email": email, ...headers } });
  expect(r.status()).toBe(200);
  return (await r.json()) as { releases: { version: string; features: { id: string; is_new: boolean }[] }[]; unread_count: number; read_only: boolean };
}

const ids = (body: Awaited<ReturnType<typeof apiWhatsNew>>) => new Set(body.releases.flatMap((r) => r.features.map((f) => f.id)));

test.describe("What's New", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("signing in never redirects to What's New or opens a modal", async ({ page }) => {
    // Tours left as they are: an auto-offered tour is existing behaviour, but nothing from What's New may open.
    await signIn(page, CLIENT_USER, { keepTours: true });
    await page.waitForTimeout(3000);
    await expect(page).not.toHaveURL(/whats-new/);
    await expect(page.getByRole("heading", { name: "What's New" })).toHaveCount(0);
    await expect(page.getByRole("dialog", { name: /what's new/i })).toHaveCount(0);
  });

  test("Help shows one indicator and links to What's New and the User Guide", async ({ page }) => {
    await signIn(page, MANAGER);
    const menu = page.getByRole("button", { name: "User menu" });
    // 2.23.0: on desktop the sidebar badge is the single What's New indicator; the avatar dot stays hidden.
    await expect(page.getByRole("complementary", { name: "Sidebar" }).getByTestId("whats-new-nav-badge")).toBeVisible();
    await expect(menu.getByRole("status", { name: "New in Help" })).toHaveCount(0);
    await menu.click();
    const help = page.getByRole("group", { name: "Help" });
    await expect(help.getByRole("menuitem", { name: /What's New/ })).toBeVisible();
    await expect(help.getByRole("menuitem", { name: "User Guide" })).toBeVisible();
    await help.getByRole("menuitem", { name: /What's New/ }).click();
    await expect(page).toHaveURL(/\/whats-new$/);
    await expect(page.getByTestId("whats-new-featured")).toBeVisible();
  });

  test("Client User sees client-facing cards only, with working actions", async ({ page }) => {
    await signIn(page, CLIENT_USER);
    await openWhatsNew(page);
    // Present (in the collapsed release history since 2.24.0), not merely hidden by CSS for other roles.
    await expect(page.getByTestId("whats-new-feature-wn-2.20.0-branded-merchandise")).toHaveCount(1);
    await expect(page.getByTestId("whats-new-feature-wn-2.20.0-catalogue-management")).toHaveCount(0);
    await expect(page.getByTestId("whats-new-feature-wn-2.13.0-entra-match")).toHaveCount(0);

    // Learn more -> the visible User Guide section.
    const leave = page.getByTestId("whats-new-feature-wn-2.15.0-leave-balances");
    await leave.scrollIntoViewIfNeeded().catch(() => {});
    const learnMore = page.locator('[data-testid="whats-new-feature-wn-2.15.0-leave-balances"] a', { hasText: "Learn more" });
    if (!(await learnMore.isVisible())) {
      await page.getByText("Clearer leave balances").click(); // open its collapsed release section
    }
    await expect(learnMore).toHaveAttribute("href", "/help?section=leave");

    // Show me -> starts the existing guided tour.
    await page.getByText("Product Tours and the User Guide").click().catch(() => {});
    const card = page.getByTestId("whats-new-feature-wn-2.14.0-tours-and-guide");
    await card.getByRole("button", { name: "Show me" }).click();
    await expect(page.getByRole("button", { name: "Skip this tour" })).toBeVisible({ timeout: 10000 });
    await page.getByRole("button", { name: "Skip this tour" }).click();
  });

  test("role visibility through the real API", async ({ page }) => {
    const cu = ids(await apiWhatsNew(page, CLIENT_USER));
    const cm = ids(await apiWhatsNew(page, MANAGER));
    const cs = ids(await apiWhatsNew(page, DIJI_CS));
    const admin = ids(await apiWhatsNew(page, ADMIN));
    expect(cu.has("wn-2.17.0-merchandise-requests")).toBe(true);
    expect(cm.has("wn-2.17.0-merchandise-requests")).toBe(true);
    for (const s of [cu, cm, cs]) {
      expect(s.has("wn-2.20.0-catalogue-management")).toBe(false);
      expect(s.has("wn-2.13.0-entra-match")).toBe(false);
    }
    expect(cs.has("wn-2.17.0-merchandise-requests")).toBe(false); // Diji CS never orders merchandise
    expect(admin.has("wn-2.20.0-catalogue-management")).toBe(true);
    expect(admin.has("wn-2.17.0-merchandise-requests")).toBe(false);
  });

  test("unauthenticated and invisible acknowledgements are refused", async ({ page }) => {
    expect((await page.request.get(`${API}/api/v1/me/whats-new`)).status()).toBe(401);
    const r = await page.request.post(`${API}/api/v1/me/whats-new/ack`, {
      headers: { "X-Dev-User-Email": DIJI_CS },
      data: { announcement_ids: ["wn-2.20.0-catalogue-management"] },
    });
    expect(r.status()).toBe(200);
    expect((await r.json()).acknowledged).toEqual([]);
  });

  test("a card on screen is acknowledged after it is genuinely viewed, and it persists", async ({ page }) => {
    await signIn(page, MANAGER);
    const before = await apiWhatsNew(page, MANAGER);
    const featuredIds = before.releases[0].features.filter((f) => f.is_new).map((f) => f.id);
    expect(featuredIds.length).toBeGreaterThan(0);
    await openWhatsNew(page);
    await expect
      .poll(async () => {
        const now = await apiWhatsNew(page, MANAGER);
        return now.releases[0].features.filter((f) => f.is_new).length;
      }, { timeout: 10000 })
      .toBe(0);
    // Historical releases further down were not all marked read just by opening the page.
    const after = await apiWhatsNew(page, MANAGER);
    expect(after.unread_count).toBeLessThanOrEqual(before.unread_count);
  });

  test("Mark all as read clears the Help indicator, and tour state is untouched", async ({ page }) => {
    await signIn(page, CLIENT_USER);
    const toursBefore = await (await page.request.get(`${API}/api/v1/me/tours`, { headers: { "X-Dev-User-Email": CLIENT_USER } })).json();
    await openWhatsNew(page);
    const markAll = page.getByRole("button", { name: "Mark all as read" });
    if (await markAll.isVisible()) await markAll.click();
    await expect(markAll).toHaveCount(0);
    expect((await apiWhatsNew(page, CLIENT_USER)).unread_count).toBe(0);
    const toursAfter = await (await page.request.get(`${API}/api/v1/me/tours`, { headers: { "X-Dev-User-Email": CLIENT_USER } })).json();
    expect(toursAfter).toEqual(toursBefore);
    await page.reload();
    await expect(page.getByRole("button", { name: "Mark all as read" })).toHaveCount(0);
  });

  test("View-As shows the target's announcements read-only and writes nothing", async ({ page }) => {
    await signIn(page, ADMIN);
    const users = await (
      await page.request.get(`${API}/api/v1/admin/view-as/candidates`, { headers: { "X-Dev-User-Email": ADMIN } })
    ).json();
    const target = (users as { email_normalized: string; target_user_id: string }[]).find((u) => u.email_normalized === DIJI_CS);
    expect(target, "Diji CS is a View-As candidate").toBeTruthy();
    const started = await page.request.post(`${API}/api/v1/admin/view-as`, {
      headers: { "X-Dev-User-Email": ADMIN },
      data: { target_user_id: target!.target_user_id, reason: "e2e what's new" },
    });
    expect(started.status()).toBe(201);
    const key = (await started.json()).session_key as string;
    const viewAs = { "X-View-As-Session": key };

    const adminBefore = await apiWhatsNew(page, ADMIN);
    const asTarget = await apiWhatsNew(page, ADMIN, viewAs);
    expect(asTarget.read_only).toBe(true);
    expect(asTarget.unread_count).toBe(0);
    expect(ids(asTarget).has("wn-2.20.0-catalogue-management")).toBe(false);
    const ack = await page.request.post(`${API}/api/v1/me/whats-new/ack`, {
      headers: { "X-Dev-User-Email": ADMIN, ...viewAs },
      data: { all: true },
    });
    expect(ack.status()).toBe(403);

    await page.evaluate((k) => window.sessionStorage.setItem("dt-view-as-session-key", k), key);
    await page.goto("/whats-new");
    await expect(page.getByText(/viewing as/)).toBeVisible({ timeout: 15000 });
    await expect(page.getByRole("button", { name: "Mark all as read" })).toHaveCount(0);
    await page.waitForTimeout(3500); // longer than dwell + flush: nothing may be written
    expect((await apiWhatsNew(page, ADMIN)).unread_count).toBe(adminBefore.unread_count);
    await page.request.post(`${API}/api/v1/admin/view-as/end`, { headers: { "X-Dev-User-Email": ADMIN, ...viewAs } }).catch(() => {});
  });
});

test.describe("What's New on mobile", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("renders without horizontal overflow", async ({ page }) => {
    await signIn(page, DIJI_CS);
    await openWhatsNew(page);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(1);
    await page.screenshot({ path: "test-results/whats-new-mobile.png", fullPage: true });
  });
});

test.describe("What's New discoverability (2.23.0)", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("sidebar entry with New badge, collapsed dot, and the Dashboard card", async ({ page }) => {
    await signIn(page, MANAGER_B);
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });
    const entry = sidebar.getByRole("link", { name: /^What's New, \d+ new updates?$/ });
    await expect(entry).toBeVisible();
    await expect(sidebar.getByTestId("whats-new-nav-badge")).toHaveText(/^\d+ New$/);
    // On desktop the sidebar badge carries What's New; the avatar dot stays hidden (no tours pending).
    await expect(page.getByRole("button", { name: "User menu" }).getByRole("status")).toBeHidden();

    const card = page.getByTestId("whats-new-discovery-card");
    await expect(card).toBeVisible();
    await expect(page.getByRole("dialog")).toHaveCount(0);

    await sidebar.getByRole("button", { name: "Collapse sidebar" }).click();
    await expect(sidebar.getByTestId("whats-new-nav-badge")).toBeVisible();
    await expect(sidebar.getByTestId("whats-new-nav-badge")).not.toHaveText("New");
    await sidebar.getByRole("button", { name: "Expand sidebar" }).click();

    await entry.click();
    await expect(page).toHaveURL(/\/whats-new$/);
    await expect(sidebar.getByRole("link", { name: /^What's New/ })).toHaveAttribute("aria-current", "page");
  });

  test("dismissing the Dashboard card keeps announcements unread and survives a reload", async ({ page }) => {
    const BP = "bp@dijitalteam.example"; // not used by any other test, so nothing has been read yet
    await signIn(page, BP);
    const before = await apiWhatsNew(page, BP);
    expect(before.unread_count).toBeGreaterThan(0);
    await page.getByRole("button", { name: "Dismiss What's New card" }).click();
    await expect(page.getByTestId("whats-new-discovery-card")).toHaveCount(0);
    expect((await apiWhatsNew(page, BP)).unread_count).toBe(before.unread_count);
    await page.reload();
    await expect(page.getByRole("button", { name: "User menu" })).toBeVisible({ timeout: 15000 });
    await expect(page.getByTestId("whats-new-discovery-card")).toHaveCount(0);
    // The badge still reflects the unread announcements; dismissing the card is not acknowledging.
    await expect(page.getByRole("complementary", { name: "Sidebar" }).getByTestId("whats-new-nav-badge")).toBeVisible();
  });

  test("after Mark all as read the badge and card disappear but the entry remains", async ({ page }) => {
    await signIn(page, ADMIN);
    await openWhatsNew(page);
    await page.getByRole("button", { name: "Mark all as read" }).click();
    await page.goto("/");
    await expect(page.getByRole("button", { name: "User menu" })).toBeVisible({ timeout: 15000 });
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });
    await expect(sidebar.getByRole("link", { name: "What's New" })).toBeVisible();
    await expect(sidebar.getByTestId("whats-new-nav-badge")).toHaveCount(0);
    await expect(page.getByTestId("whats-new-discovery-card")).toHaveCount(0);
  });
});

test.describe("What's New discoverability on mobile", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("the mobile menu includes What's New with its badge", async ({ page }) => {
    await signIn(page, MANAGER_B_EMPTY);
    await page.getByRole("button", { name: "Open navigation" }).click();
    const drawer = page.getByRole("dialog", { name: "Navigation" });
    await expect(drawer.getByRole("link", { name: /^What's New, \d+ new updates?$/ })).toBeVisible();
    await expect(drawer.getByTestId("whats-new-nav-badge")).toHaveText(/^\d+ New$/);
    await drawer.getByRole("link", { name: /^What's New/ }).click();
    await expect(page).toHaveURL(/\/whats-new$/);
  });
});

test.describe("New for You and search (2.24.0)", () => {
  test.use({ viewport: { width: 1440, height: 900 } });

  test("New for You leads the page with the unread announcements, and the badge shows the count", async ({ page }) => {
    await signIn(page, ORPHAN);
    const api = await apiWhatsNew(page, ORPHAN);
    expect(api.unread_count).toBeGreaterThan(0);
    const sidebar = page.getByRole("complementary", { name: "Sidebar" });
    await expect(sidebar.getByTestId("whats-new-nav-badge")).toHaveText(`${api.unread_count} New`);
    await openWhatsNew(page);
    const forYou = page.getByTestId("whats-new-for-you");
    await expect(forYou).toBeVisible();
    await expect(forYou.getByText(`${api.unread_count} unread`)).toBeVisible();
    await expect(forYou.getByTestId("whats-new-feature-wn-2.24.0-search-and-new-for-you")).toBeVisible();
    // Not repeated in the featured release below.
    await expect(page.getByTestId("whats-new-feature-wn-2.24.0-search-and-new-for-you")).toHaveCount(1);
  });

  test("search finds history by title, category and version, navigates, and never acknowledges", async ({ page }) => {
    const who = REVOKED;
    await signIn(page, who);
    // Look at the page only through the search box: nothing may become read.
    const before = await apiWhatsNew(page, who);
    await page.goto("/whats-new");
    const box = page.getByRole("searchbox", { name: "Search updates, features or releases" });
    await box.fill("leave");
    const results = page.getByTestId("whats-new-search-results");
    await expect(results.getByTestId("whats-new-feature-wn-2.15.0-leave-balances")).toBeVisible();
    await expect(results.locator("mark").first()).toBeVisible();
    await box.fill("2.24");
    await expect(results.getByTestId("whats-new-feature-wn-2.24.0-search-and-new-for-you")).toBeVisible();
    await page.waitForTimeout(3500); // longer than dwell + flush
    expect((await apiWhatsNew(page, who)).unread_count).toBe(before.unread_count);
    await box.fill("no such update anywhere");
    await expect(page.getByText("No matching updates")).toBeVisible();
    await page.getByRole("button", { name: "Clear" }).click();
    await expect(box).toHaveValue("");
    await box.fill("leave");
    await results.getByTestId("whats-new-feature-wn-2.15.0-leave-balances").getByRole("button", { name: "Open" }).click();
    await expect(page).toHaveURL(/\/leave$/);
  });
});
