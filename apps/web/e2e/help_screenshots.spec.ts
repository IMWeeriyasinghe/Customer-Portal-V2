import { createHash } from "node:crypto";
import { mkdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";
import { expect, test, type Locator, type Page } from "@playwright/test";

/**
 * Captures the protected Help Centre screenshots and their manifest.
 *
 * Skipped unless HELP_CAPTURE=1. Run it only against a new database filled by
 * database/seed/seed_dev.py and database/seed/seed_help_examples.py:
 *
 *   HELP_CAPTURE=1 E2E_BASE_URL=http://localhost:3100 E2E_API_URL=http://127.0.0.1:8010 \
 *     npx playwright test e2e/help_screenshots.spec.ts --workers=1
 *
 * Nothing is written unless every image passes. It opens, selects and types,
 * and asks the Portal Assistant one read-only question. The only records it
 * creates are for the View-As image: it starts one session and then ends it.
 * It never submits a form, sends, syncs or saves.
 */
const API = process.env.E2E_API_URL ?? "http://127.0.0.1:8000";
const WEB = process.env.E2E_BASE_URL ?? "http://localhost:3000";
const ASSETS = path.resolve(__dirname, "../../api/app/help_centre/assets");
const STAGING = path.resolve(__dirname, "../test-results/help-capture");
const LOOPBACK = new Set(["127.0.0.1", "localhost"]);

const ADMIN = { email: "admin@dijitalteam.example", role: "Portal Administrator" };
const CUSTOMER = { email: "client.user.a@acme.example", role: "Client User" };
const TOURS = [
  "onboarding-client-user", "onboarding-client-manager", "onboarding-diji-cs", "onboarding-portal-admin",
  "release-2.10.0-team-visibility", "release-2.13.0-entra-directory-match", "release-2.14.0-product-tours-help",
];

interface Shot {
  id: string;
  as: typeof ADMIN;
  url: string;
  alt: string;
  caption: string;
  height?: number;
  width?: number;
  /** Show example holidays instead of calling a holiday feed. */
  holidays?: boolean;
  /** The action moves to another page, so do not check the address. */
  anyPage?: boolean;
  /** Show the assistant: it is the subject of the image. */
  keepAssistant?: boolean;
  prepare?: (page: Page) => Promise<void>;
  /** Undoes anything prepare() started. */
  cleanup?: (page: Page) => Promise<void>;
  ready: (page: Page) => Locator;
  callouts: [label: string, find: (page: Page) => Locator][];
}

// Management keeps unopened tabs mounted but hidden, so only match visible controls.
const button = (name: string | RegExp) => (p: Page) =>
  p.getByRole("main").getByRole("button", { name, exact: typeof name === "string" }).filter({ visible: true }).first();
const tab = (name: string) => (p: Page) => p.getByRole("main").getByRole("tab", { name, exact: true }).filter({ visible: true }).first();
const label = (name: string | RegExp) => (p: Page) => p.getByRole("main").getByLabel(name).filter({ visible: true }).first();
const css = (selector: string) => (p: Page) => p.locator(selector).filter({ visible: true }).first();
const hint = (text: string | RegExp) => (p: Page) => p.getByRole("main").getByPlaceholder(text).filter({ visible: true }).first();
const text = (value: string | RegExp) => (p: Page) => p.getByRole("main").getByText(value).filter({ visible: true }).first();

async function askAssistant(page: Page) {
  await page.getByRole("button", { name: /Portal Assistant/ }).first().click();
  await page.getByLabel("Ask a question").fill("What does available leave balance mean?");
  await page.keyboard.press("Enter");
}

const SHOTS: Shot[] = [
  { id: "dashboard", as: CUSTOMER, url: "/", ready: css('[data-tour="dashboard-hero"]'), height: 625,
    alt: "Dashboard with the main story, the What's New card and the summary tiles.", caption: "The Dashboard.",
    callouts: [["Stories and announcements", css('[data-tour="dashboard-hero"]')], ["Your summary", (p) => p.getByRole("link", { name: /View Assigned Staff/ }).filter({ visible: true }).first()]] },
  { id: "assigned-team", as: ADMIN, url: "/staff", ready: css('[data-tour="staff-table"]'),
    alt: "Assigned Team page with search, role and client filters above the team table.", caption: "Assigned Team.",
    callouts: [["Search", label("Search assigned staff")], ["Filter by role", label("Filter by role")],
      ["Filter by client", label("Filter by client")], ["Team list: select a person for details", css('[data-tour="staff-table"]')]] },
  { id: "leave", as: ADMIN, url: "/leave", ready: css('[data-tour="leave-balances"]'), height: 1200,
    alt: "Leave page with the team balances table, search, client filter and export.", caption: "Team leave balances.",
    callouts: [["Search team members", label("Search team members")], ["Filter by client", label("Filter team balances by client")],
      ["Export Leave Balances", button("Export Leave Balances")], ["Refresh the page data", button(/Refresh/)]] },
  { id: "calendar", as: CUSTOMER, url: "/calendar", ready: button("Next month"), height: 1000, holidays: true,
    alt: "Calendar page showing public holidays for the month.", caption: "The holiday Calendar, with example holidays.", callouts: [["Previous month", button("Previous month")], ["Today", button("Today")], ["Next month", button("Next month")]] },
  { id: "client-services", as: CUSTOMER, url: "/services", ready: (p) => p.getByRole("main").getByRole("link", { name: /Merchandise/ }).filter({ visible: true }).first(), height: 600,
    alt: "Client Services page with cards for Brochures and Merchandise Requests.", caption: "Client Services.",
    callouts: [["Open Brochures", (p) => p.getByRole("main").getByRole("link", { name: /Brochures/ }).filter({ visible: true }).first()],
      ["Open Merchandise Requests", (p) => p.getByRole("main").getByRole("link", { name: /Merchandise/ }).filter({ visible: true }).first()]] },
  { id: "brochures", as: CUSTOMER, url: "/services/brochures", ready: button("View Company overview"), height: 600,
    alt: "Brochures page listing two documents, each with View and Download.", caption: "Brochures and documents.",
    callouts: [["View", button("View Company overview")], ["Download", button("Download Company overview")]] },
  { id: "merchandise-request", as: CUSTOMER, url: "/services/merchandise", ready: button("Submit request"), height: 1400,
    prepare: async (p) => { await p.getByRole("radio", { name: /Gift Voucher/ }).check({ force: true }); },
    alt: "Merchandise request form with Gift Voucher selected and the Submit request button.", caption: "A new merchandise request. This example environment has HubSpot turned off, so it shows a message above the button.",
    callouts: [["New Request tab", button("New Request")], ["Quantity", label("Quantity")], ["Submit request", button("Submit request")]] },
  { id: "merchandise-products", as: CUSTOMER, url: "/services/merchandise", ready: text("Classic T-shirt"), height: 1300,
    prepare: async (p) => { await p.getByRole("radio", { name: /Branded Merchandise/ }).check({ force: true }); },
    alt: "Branded Merchandise selected, showing the Classic T-shirt and Everyday Hoodie products.", caption: "Choosing a branded product. This example environment has HubSpot turned off.",
    callouts: [["A product you can choose", text("Classic T-shirt")]] },
  { id: "merchandise-track", as: CUSTOMER, url: "/services/merchandise?tab=requests", ready: button(/View details/), height: 760,
    alt: "My Requests list with search, a status filter and links to request details.", caption: "My Requests.",
    callouts: [["Search by reference or item", hint(/Search by reference/)], ["Filter by status", label("Filter by status")],
      ["View details", button(/View details/)]] },
  { id: "management-overview", as: ADMIN, url: "/admin?tab=overview", ready: css("#admin-overview"), height: 530,
    alt: "Management Overview with the Management tabs above the Needs attention panel.", caption: "Management Overview.",
    callouts: [["Management tabs", (p) => p.getByRole("main").getByRole("tablist").filter({ visible: true }).first()], ["Needs attention", (p) => text("Needs attention")(p).locator("xpath=..")]] },
  { id: "access-lookup", as: ADMIN, url: "/admin?tab=access&acctab=lookup", ready: css("#admin-access-lookup"),
    alt: "Access Lookup with its search box for an email, name or client.", caption: "Access Lookup.",
    callouts: [["Access Lookup", tab("Access Lookup")], ["Search by email, name or client", label("Search by email, name or client")]] },
  { id: "users", as: ADMIN, url: "/admin?tab=access&acctab=users", ready: button("Manage roles"), height: 1100,
    alt: "Users list with search, filters, Manage roles and Deactivate.", caption: "Managing users.",
    callouts: [["Search users", label("Search users")], ["Manage roles", button("Manage roles")], ["Deactivate", button("Deactivate")]] },
  { id: "relationships", as: ADMIN, url: "/admin?tab=access&acctab=relationships", ready: button("Grant"), height: 1100,
    alt: "Relationships page with the user, client and type fields, Grant, and the relationship list.", caption: "Granting a relationship.",
    callouts: [["User", label("Grant relationship: user")], ["Client", label("Grant relationship: client")],
      ["Grant", button("Grant")], ["Revoke", button("Revoke")]] },
  { id: "effective-access", as: ADMIN, url: "/admin?tab=access&acctab=effective", ready: button(/Client User - Acme/), height: 1200,
    alt: "Effective Access with a user search, filters and the list of users.", caption: "Finding a user in Effective Access.",
    callouts: [["Find a user", label("Find a user")], ["Filter by role", label("Filter users by role")],
      ["Select the user", button(/Client User - Acme/)]] },
  { id: "derived-access", as: ADMIN, url: "/admin?tab=access&acctab=derived", ready: button("Preview changes"), height: 820,
    alt: "Derived Access with the preview, reconcile, activate, pause and rollback buttons.", caption: "Derived Access controls. This is an example environment, so status messages can differ.",
    callouts: [["Preview changes", button("Preview changes")], ["Reconcile all users", button("Reconcile all users")],
      ["Emergency rollback", button("Emergency rollback")]] },
  { id: "team-assignments", as: ADMIN, url: "/admin?tab=team&teamtab=assignments", ready: button("Add to team"), height: 980,
    alt: "Team Assignments with the manager and employee fields, Add to team, and the team list.", caption: "Assigning a team member.",
    callouts: [["Team-scoped manager", label(/Team assignment: team-scoped manager/)], ["Employee", label("Team assignment: employee")],
      ["Add to team", button("Add to team")]] },
  { id: "preassignments", as: ADMIN, url: "/admin?tab=team&teamtab=preassignments", ready: button("Create"), height: 1240,
    alt: "Preassignments form with email, role and client fields, and a pending entry with Approve and Reject.", caption: "Preassignments.",
    callouts: [["Email", hint("new.hire@example.com")], ["Intended role", label("Intended role")],
      ["Client", label("Preassignment: client")], ["Create", button("Create")], ["Approve", button("Approve")]] },
  { id: "eligible-recipients", as: ADMIN, url: "/admin?tab=invitations&invtab=eligible", ready: button("Add invitation"), height: 1300,
    alt: "Eligible Recipients with search, Entra match filter, directory refresh and Add invitation.", caption: "Eligible Recipients. This is an example environment, so status messages can differ.",
    callouts: [["Search recipients", label("Search recipients")], ["Refresh directory", button("Refresh directory")],
      ["Entra match filter", css('[data-tour="invitations-entra-match-filter"]')], ["Add invitation", button("Add invitation")]] },
  { id: "invitation-history", as: ADMIN, url: "/admin?tab=invitations&invtab=history", ready: button("Preview"), height: 820,
    alt: "Invitations and History with an unsent invitation and its Preview, Send and Revoke buttons.", caption: "An invitation that has not been sent. This is an example environment, so status messages can differ.",
    callouts: [["Preview, Send and Revoke", (p) => button("Preview")(p).locator("xpath=ancestor::td[1]")]] },
  { id: "delivery-controls", as: ADMIN, url: "/admin?tab=invitations&invtab=controls", ready: button("Add recipient"), height: 980,
    prepare: async (p) => { await p.getByLabel("Recipient email to approve").fill("tester@dijitalteam.example"); },
    alt: "Delivery Controls with the recipient email, note and Add recipient button.", caption: "Delivery Controls, which Production does not have. This example environment has email turned off, so it says delivery is not configured and shows no policy. Yours can show different messages.",
    callouts: [["Recipient email", label("Recipient email to approve")], ["Add recipient", button("Add recipient")]] },
  { id: "delivery-test", as: ADMIN, url: "/admin?tab=invitations&invtab=test", ready: button("Send test email"), height: 880,
    alt: "Delivery Test with the recipient field and the Send test email button.", caption: "Delivery Test. This is an example environment, so status messages can differ.",
    callouts: [["Recipient email address", label("Recipient email address")], ["Send test email", button("Send test email")]] },
  { id: "impersonation", as: ADMIN, url: "/admin?tab=impersonation", ready: button("Start preview"), height: 620,
    alt: "Impersonation with the person field, reason field and Start preview button.", caption: "Starting a View-As preview.",
    callouts: [["Choose a person", label("View-As: target person")], ["Reason", hint(/support ticket/)], ["Start preview", button("Start preview")]] },
  { id: "dashboard-content", as: ADMIN, url: "/admin?tab=content", ready: button("Create"), height: 1110,
    alt: "Dashboard Content editor with formatting tools, the Create button and the content list.", caption: "Creating Dashboard content.",
    callouts: [["Create new content", button("+ Create new content")], ["Create", button("Create")]] },
  { id: "client-documents", as: ADMIN, url: "/admin?tab=documents", ready: button("Upload document"), height: 1200,
    alt: "Client Documents with the upload form and the list of documents.", caption: "Uploading a client document.",
    callouts: [["Choose the client", label("Upload for client")], ["Upload document", button("Upload document")],
      ["Edit a document", button("Edit Company overview")], ["Remove a document", button("Remove Company overview")]] },
  { id: "merchandise-catalogue", as: ADMIN, url: "/admin?tab=catalogue", ready: button("New product"), height: 810,
    alt: "Merchandise Catalogue listing published and draft products with their actions.", caption: "The merchandise catalogue.",
    callouts: [["New product", button("New product")], ["Preview", button("Preview")], ["Unpublish", button("Unpublish")],
      ["Publish a draft", button("Publish")]] },
  { id: "merchandise-admin", as: ADMIN, url: "/admin?tab=merchandise&merchtab=requests", ready: button(/Details/), height: 1010,
    alt: "Merchandise requests in Management with the setup check, status filter and request list.", caption: "Merchandise requests in Management. HubSpot is turned off in this example.",
    callouts: [["Check HubSpot setup", button("Check HubSpot setup")], ["Filter by status", label("Filter by status")], ["Details", button(/Details/)]] },
  { id: "merchandise-settings", as: ADMIN, url: "/admin?tab=merchandise&merchtab=settings", ready: button("Save recipients"), height: 1060,
    prepare: async (p) => { await p.getByPlaceholder(/^e\.g\. cs@/).fill("new.recipient@dijitalteam.example"); },
    alt: "Merchandise settings with the ticket owner and notification recipients.", caption: "Merchandise settings.",
    callouts: [["Search for a ticket owner", label("Search directory for ticket owner")], ["Save owner", button("Save owner")],
      ["Save recipients", button("Save recipients")]] },
  { id: "data-sync", as: ADMIN, url: "/admin?tab=sync", ready: button("Run sync now"), height: 900,
    alt: "Data Synchronization with the compact overview (refresh frequency, last successful refresh, next refresh), Diagnostics, Run sync now and the run history.",
    caption: "Data Synchronization. Automatic synchronisation is paused in this example.",
    callouts: [["Refresh frequency", css('[data-testid="sync-schedule"]')], ["Next refresh", css('[data-testid="sync-next"]')],
      ["Diagnostics", button("Diagnostics")], ["Dry run (no writes)", (p) => text("Dry run (no writes)")(p).locator("xpath=ancestor::label[1]")],
      ["Run sync now", button("Run sync now")]] },
  { id: "data-explorer", as: ADMIN, url: "/admin?tab=explorer", ready: label("Data Explorer table"),
    alt: "Data Explorer with the table selector and row search.", caption: "Data Explorer.",
    callouts: [["Choose a table", label("Data Explorer table")], ["Search rows", label("Search Data Explorer rows")]] },
  { id: "audit-log", as: ADMIN, url: "/admin?tab=audit&audittab=events", ready: label("Search audit history"), height: 1100,
    alt: "Audit Log with activity categories, search, filters and the event list.", caption: "Audit Events.",
    callouts: [["Search", label("Search audit history")], ["Filter by actor", label("Filter by actor")], ["Reset filters", button("Reset filters")]] },
  { id: "audit-retention", as: ADMIN, url: "/admin?tab=audit&audittab=retention", ready: button("Place hold"), height: 940,
    alt: "Retention and Legal Holds with the retention periods and the Place hold form.", caption: "Retention and legal holds.",
    callouts: [["Save the policy", button("Save")], ["Reason for the hold", hint(/reason/i)], ["Place hold", button("Place hold")]] },
  { id: "portal-assistant", as: CUSTOMER, url: "/leave", ready: (p) => p.getByRole("heading", { name: /leave/i }).filter({ visible: true }).first(),
    prepare: async (p) => {
      await p.getByRole("button", { name: /Portal Assistant/ }).filter({ visible: true }).first().click();
      await expect(p.getByRole("dialog", { name: /Portal Assistant/ })).toBeVisible();
    },
    alt: "Portal Assistant open on the Leave page with suggested questions.", caption: "The Portal Assistant.",
    callouts: [["Portal Assistant", (p) => p.getByRole("dialog", { name: /Portal Assistant/ })]] },
  { id: "team-member-details", as: CUSTOMER, url: "/staff", ready: (p) => p.getByRole("region", { name: "Team member details" }), height: 1000,
    prepare: async (p) => { await p.getByRole("main").getByText("Nadia Silva").filter({ visible: true }).first().click(); },
    alt: "Team member details panel open beside the Assigned Team list.", caption: "Team member details.",
    callouts: [["Team member details", (p) => p.getByRole("region", { name: "Team member details" })]] },
  { id: "leave-details", as: CUSTOMER, url: "/leave", ready: text("Available Balance"), height: 1200,
    prepare: async (p) => { await p.getByRole("main").getByText("Nadia Silva").filter({ visible: true }).first().click(); },
    alt: "Leave page with one team member selected and their balance for each leave type.", caption: "One person's leave balances.",
    callouts: [["Balances by leave type", (p) => text("Available Balance")(p).locator("xpath=ancestor::table[1]")]] },
  { id: "merchandise-track-details", as: CUSTOMER, url: "/services/merchandise?tab=requests", ready: button(/Back to My Requests/), height: 900,
    prepare: async (p) => { await button(/View details/)(p).click(); },
    alt: "Details of one merchandise request with its reference, item and progress.", caption: "The details of a merchandise request.",
    callouts: [["Back to My Requests", button(/Back to My Requests/)]] },
  { id: "access-lookup-result", as: ADMIN, url: "/admin?tab=access&acctab=lookup", ready: text("Effective access preview"), height: 1500,
    prepare: async (p) => {
      const search = p.getByRole("main").getByRole("combobox", { name: "Search by email, name or client" });
      await search.click();
      await search.fill("manager.wide.a");
      await p.getByRole("option", { name: /manager\.wide\.a/ }).first().click();
    },
    alt: "Access Lookup result showing where a manager's access comes from.", caption: "An Access Lookup result.",
    callouts: [["Access already set up", text("Provisioned portal access")], ["Effective access preview", text("Effective access preview")]] },
  { id: "user-roles", as: ADMIN, url: "/admin?tab=access&acctab=users", ready: button("Save roles"), height: 1200,
    prepare: async (p) => { await p.getByRole("main").getByRole("button", { name: "Manage roles" }).filter({ visible: true }).nth(1).click(); },
    alt: "Role editor open for one user, with the available roles and Save roles.", caption: "Choosing a user's roles. Nothing has been saved.",
    callouts: [["Save roles", button("Save roles")]] },
  { id: "relationship-scope", as: ADMIN, url: "/admin?tab=access&acctab=relationships", ready: (p) => p.locator("#admin-relationships form select").filter({ hasText: /team/i }).filter({ hasNotText: "CLIENT_USER" }), height: 900,
    prepare: async (p) => { await button("Grant")(p).locator("xpath=ancestor::form[1]").locator("select").first().selectOption("CLIENT_MANAGER"); },
    alt: "Grant form with CLIENT_MANAGER selected and the Manager scope field shown.", caption: "Manager scope appears when you choose CLIENT_MANAGER.",
    callouts: [["Manager scope", (p) => p.locator("#admin-relationships form select").filter({ hasText: /team/i }).filter({ hasNotText: "CLIENT_USER" })], ["Grant", button("Grant")]] },
  { id: "effective-access-user", as: ADMIN, url: "/admin?tab=access&acctab=effective", ready: button(/Client User - Acme/), height: 1400,
    prepare: async (p) => {
      await button(/Client User - Acme/)(p).click();
      await expect(text("Select a user to review access")(p)).toHaveCount(0);
    },
    alt: "Effective Access for one user, listing their permissions and where each one comes from.", caption: "One user's effective access.",
    callouts: [["The selected user", button(/Client User - Acme/)]] },
  { id: "team-of-manager", as: ADMIN, url: "/admin?tab=team&teamtab=assignments", ready: button(/^(Hide|Remove) /), height: 1500,
    prepare: async (p) => {
      await label(/Team assignment: team-scoped manager/)(p).click();
      await p.getByRole("option", { name: /manager\.team\.b/ }).first().click();
    },
    alt: "The selected Team-scoped manager's team, showing where each person came from.", caption: "A Team-scoped manager's current team.",
    callouts: [["Change this person", button(/^(Hide|Remove) /)]] },
  { id: "preassignment-manager", as: ADMIN, url: "/admin?tab=team&teamtab=preassignments", ready: label("Manager access scope"), height: 1500,
    prepare: async (p) => {
      await label("Intended role")(p).selectOption("CLIENT_MANAGER");
      await label("Manager access scope")(p).selectOption("TEAM_SCOPED");
    },
    alt: "Preassignment form for a Team-scoped Client Manager.", caption: "A preassignment for a Team-scoped manager. Nothing has been saved.",
    callouts: [["Intended role", label("Intended role")], ["Manager access scope", label("Manager access scope")]] },
  { id: "invitation-preview", as: ADMIN, url: "/admin?tab=invitations&invtab=history", ready: button("Close"), height: 1300,
    prepare: async (p) => { await button("Preview")(p).click(); },
    alt: "Preview of a portal invitation before it is sent.", caption: "Previewing an invitation does not send it. The test warnings and local address appear only because this is an example environment.",
    callouts: [["Close the preview", button("Close")]] },
  { id: "merchandise-product-editor", as: ADMIN, url: "/admin?tab=catalogue", ready: button("Save variants"), height: 1900,
    prepare: async (p) => { await button("Edit")(p).click(); },
    alt: "Product editor with details, sizes, colours, variants and photographs.", caption: "Editing a catalogue product.",
    callouts: [["Save details and options", button("Save details and options")], ["Save variants", button("Save variants")]] },
  { id: "merchandise-admin-details", as: ADMIN, url: "/admin?tab=merchandise&merchtab=requests", ready: button("✕"), height: 1300,
    prepare: async (p) => { await button(/Details/)(p).click(); },
    alt: "Management details for one merchandise request.", caption: "Request details in Management. HubSpot is turned off in this example, so there is no ticket.",
    callouts: [["Close the details", button("✕")]] },
  { id: "view-as-banner", as: ADMIN, url: "/admin?tab=impersonation", ready: (p) => p.getByRole("button", { name: /^Exit (view|preview)$/ }).filter({ visible: true }).first(),
    prepare: async (p) => {
      await label("View-As: target person")(p).click();
      await p.getByRole("option", { name: /client\.user\.a/ }).first().click();
      await hint(/support ticket/)(p).fill("Help screenshot example");
      await button(/^Start (view-as|preview)$/)(p).click();
      await p.getByRole("button", { name: /^Exit (view|preview)$/ }).filter({ visible: true }).first().waitFor();
      // Only the banner matters. The form needed the full height.
      await p.setViewportSize({ width: 1440, height: 585 });
    },
    cleanup: async (p) => {
      const exit = p.getByRole("button", { name: /^Exit (view|preview)$/ }).filter({ visible: true }).first();
      if (await exit.isVisible()) {
        await exit.click();
        await expect(exit).toHaveCount(0);
      }
    },
    anyPage: true,
    alt: "View-As banner naming the person being viewed, with the button that ends the session.", caption: "The View-As banner. Use it to end the session.",
    callouts: [["End the session", (p) => p.getByRole("button", { name: /^Exit (view|preview)$/ }).filter({ visible: true }).first()]] },
  { id: "help-centre", as: CUSTOMER, url: "/help", ready: (p) => p.getByRole("region", { name: "Popular topics" }), height: 1000,
    alt: "Help Centre home with search, topics, the Portal Assistant and popular guides.", caption: "The Help Centre.",
    callouts: [["Search", label("Search the user guide")], ["Ask the Portal Assistant", button("Ask a question")]] },
  { id: "assistant-answer", as: CUSTOMER, url: "/leave", keepAssistant: true, ready: (p) => p.getByRole("dialog", { name: /Portal Assistant/ }).getByRole("link", { name: /View full guide/ }), height: 900,
    prepare: askAssistant,
    alt: "Portal Assistant answer with steps, a page button and a link to the full guide.", caption: "An answer from the Portal Assistant.",
    callouts: [["Portal Assistant", (p) => p.getByRole("dialog", { name: /Portal Assistant/ })]] },
  { id: "assistant-mobile", as: CUSTOMER, url: "/leave", keepAssistant: true, width: 390, height: 844, ready: (p) => p.getByRole("dialog", { name: /Portal Assistant/ }).getByRole("link", { name: /View full guide/ }),
    prepare: askAssistant,
    alt: "Portal Assistant filling the screen on a phone, with an answer and the question box.", caption: "The Portal Assistant on a phone.", callouts: [] },
  { id: "dashboard-mobile", as: CUSTOMER, url: "/", width: 390, height: 844, ready: css('[data-tour="dashboard-hero"]'),
    alt: "Dashboard on a phone-sized screen with the menu in the header.", caption: "The Dashboard on a phone.", callouts: [] },
];

/** Refuses anything that is not example data. Values are never printed. */
async function assertSynthetic(page: Page, id: string) {
  const found = await page.evaluate(() => {
    const parts = [document.body.innerText];
    document.querySelectorAll("input, textarea, [title], [aria-label], [alt]").forEach((el) => {
      const field = el as HTMLInputElement;
      // A placeholder is only visible while the field is empty.
      parts.push(field.value ? String(field.value) : (el.getAttribute("placeholder") ?? ""));
      for (const name of ["title", "aria-label", "alt"]) parts.push(el.getAttribute(name) ?? "");
    });
    return parts.join("\n");
  });
  const emails = found.match(/[^\s@<>"'(),;:]+@[^\s@<>"'(),;:]+\.[a-z]{2,}/gi) ?? [];
  const unsafe = emails.filter((e) => !/@(?:[a-z0-9-]+\.)*example(?:\.com)?$/i.test(e));
  expect(unsafe.length, `${id}: an email address that is not example data is visible`).toBe(0);
  expect(found.includes("Protected Portal Administrator"), `${id}: protected account is visible`).toBe(false);
}

async function open(page: Page, shot: Shot) {
  for (const id of TOURS) {
    const response = await page.request.post(`${API}/api/v1/me/tours/${id}`, {
      headers: { "X-Dev-User-Email": shot.as.email },
      data: { status: "skipped", last_step_index: 0 },
    });
    expect(response.ok(), "tour could not be skipped").toBe(true);
  }
  await page.goto("/");
  await page.getByLabel("Sign in as a seeded test identity").selectOption({ value: shot.as.email });
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible({ timeout: 20_000 });
  await page.goto(shot.url);
  await expect(page.getByRole("button", { name: "User menu" })).toBeVisible({ timeout: 20_000 });
}

test.describe("Help Centre screenshots", () => {
  test.skip(process.env.HELP_CAPTURE !== "1", "Only runs on request: it rewrites the help images");

  test("captures every image and writes the manifest", async ({ browser }) => {
    test.setTimeout(900_000);
    for (const url of [API, WEB]) {
      if (!LOOPBACK.has(new URL(url).hostname)) throw new Error("Screenshots can only be taken on this computer.");
    }
    const headers = { "X-Dev-User-Email": ADMIN.email };
    const get = async (p: string, h = headers) => (await fetch(`${API}/api/v1${p}`, { headers: h })).json();
    expect((await get("/version")).environment).toBe("dev");
    // Both markers exist only after the two synthetic seeds have run.
    expect((await get("/merchandise/catalogue", { "X-Dev-User-Email": CUSTOMER.email })).ticket_mode).toBe("null");
    const config = await get("/admin/merchandise-requests/notification-config");
    expect(config.recipients, "run seed_help_examples.py on a new database first").toEqual(["merchandise@dijitalteam.example"]);

    rmSync(STAGING, { recursive: true, force: true });
    mkdirSync(STAGING, { recursive: true });
    const figures: Record<string, unknown> = {};
    const problems: string[] = [];

    for (const shot of SHOTS) {
      const viewport = { width: shot.width ?? 1440, height: shot.height ?? 900 };
      const context = await browser.newContext({
        viewport, baseURL: WEB, locale: "en-GB", timezoneId: "Europe/London", reducedMotion: "reduce",
      });
      await context.route("**/*", (route) => {
        const url = new URL(route.request().url());
        return url.protocol === "data:" || url.protocol === "blob:" || LOOPBACK.has(url.hostname)
          ? route.continue()
          : route.abort();
      });
      if (shot.holidays) {
        await context.route("**/api/v1/calendar/holidays*", (route) => {
          if (route.request().method() === "OPTIONS") return route.continue();
          return route.fulfill({
            headers: { "access-control-allow-origin": WEB, "access-control-allow-credentials": "true" },
            json: {
              year: 2026, configured: true, error: null, fetched_at: "2026-12-01T08:00:00Z",
              holidays: [
                { date: "2026-12-23", name: "Example Holiday", category: "Public" },
                { date: "2026-12-25", name: "Christmas Day", category: "Public" },
              ],
            },
          });
        });
      }
      const page = await context.newPage();
      page.setDefaultTimeout(20_000); // never hang
      try {
        await page.clock.setFixedTime(new Date("2026-12-01T13:00:00Z"));
        await open(page, shot);
        await shot.prepare?.(page);
        await expect(shot.ready(page)).toBeVisible({ timeout: 20_000 });
        const wanted = new URL(shot.url, WEB);
        if (!shot.anyPage) expect(new URL(page.url()).pathname).toBe(wanted.pathname);
        if (!shot.anyPage) for (const [key, value] of wanted.searchParams) expect(new URL(page.url()).searchParams.get(key)).toBe(value);
        await expect(page.locator(".dt-skeleton").filter({ visible: true })).toHaveCount(0, { timeout: 20_000 });
        // Local-only chrome. The launcher stays when the assistant is the subject.
        await page.evaluate((keepAssistant) => {
          document.querySelectorAll("nextjs-portal").forEach((el) => el.remove());
          for (const el of Array.from(document.querySelectorAll<HTMLElement>("div"))) {
            if (/^DEV MODE/i.test(el.innerText ?? "") && el.innerText.length < 120) { el.style.display = "none"; break; }
          }
          if (!keepAssistant) {
            document.querySelectorAll<HTMLElement>('button[aria-label*="Portal Assistant"]').forEach((el) => (el.style.visibility = "hidden"));
          }
          (document.activeElement as HTMLElement | null)?.blur();
        }, shot.keepAssistant === true || shot.id === "portal-assistant");
        await page.evaluate(() => document.fonts.ready.then(() => undefined));
        await expect(page.getByText(/^Loading/).filter({ visible: true })).toHaveCount(0, { timeout: 20_000 });
        await page.waitForTimeout(400);
        await expect(page.getByText("Dev mode", { exact: true }).filter({ visible: true })).toHaveCount(0);

        const size = page.viewportSize() ?? viewport; // prepare() may have changed it
        const callouts = [];
        for (const [index, [name, find]] of shot.callouts.entries()) {
          const box = await find(page).boundingBox({ timeout: 5_000 });
          if (!box) throw new Error(`"${name}" was not found`);
          // The number sits on the top-left corner, so small text needs room around it.
          const small = box.height < 30;
          const padX = small ? 16 : 0, padY = small ? 6 : 0;
          const left = Math.max(0, box.x - padX), top = Math.max(0, box.y - padY);
          const right = Math.min(size.width, box.x + box.width + (small ? 4 : 0));
          const bottom = Math.min(size.height, box.y + box.height + padY);
          if (right <= left || bottom - top < Math.min(box.height, 20)) throw new Error(`"${name}" is outside the image`);
          const pct = (value: number, total: number) => Math.round((value / total) * 10_000) / 100;
          callouts.push({
            number: index + 1, label: name, x: pct(left, size.width), y: pct(top, size.height),
            width: pct(right - left, size.width), height: pct(bottom - top, size.height),
          });
        }
        await assertSynthetic(page, shot.id);
        const png = await page.screenshot({ animations: "disabled" });
        await assertSynthetic(page, shot.id); // nothing may have loaded while the image was taken
        writeFileSync(path.join(STAGING, `${shot.id}.png`), png);
        figures[shot.id] = {
          alt: shot.alt, caption: shot.caption, width: png.readUInt32BE(16), height: png.readUInt32BE(20),
          sha256: createHash("sha256").update(png).digest("hex"), role: shot.as.role, callouts,
        };
      } catch (error) {
        problems.push(`${shot.id}: ${(error as Error).message.split("\n").slice(0, 6).join(" ")}`);
      } finally {
        try {
          await shot.cleanup?.(page);
        } catch (error) {
          problems.push(`${shot.id}: cleanup failed: ${(error as Error).message.split("\n")[0]}`);
        }
        await context.close();
      }
    }

    expect(problems, problems.join("\n")).toEqual([]);
    const old = Object.keys(JSON.parse(readFileSync(path.join(ASSETS, "manifest.json"), "utf8")).figures);
    for (const id of old.filter((name) => !(name in figures))) rmSync(path.join(ASSETS, `${id}.png`), { force: true });
    for (const id of Object.keys(figures)) renameSync(path.join(STAGING, `${id}.png`), path.join(ASSETS, `${id}.png`));
    writeFileSync(path.join(ASSETS, "manifest.json"), `${JSON.stringify({ figures }, null, 2)}\n`);
  });
});
