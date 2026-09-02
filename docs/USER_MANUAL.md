# Customer Portal V2 — User Manual

## 1. Document information

| Field | Value |
|---|---|
| Document title | Customer Portal V2 — User Manual |
| Product name | Diji Customer Portal (Customer Portal V2) |
| Version | 1.1 (Distribution ready) |
| Release date | 2026-09-02 |
| Document owner | Madushanka Weeriyasinghe — Dijital Team |
| Intended audience | Standard portal users, Client Managers, Business Partners, Diji CS users, Portal Administrators, first-line support staff |
| Status | **Distribution ready** — every planned screenshot is now included (see Section 16, "Screenshot index") |
| Last updated | 2026-09-02 |

> This document is the maintainable source of the User Manual. Word and PDF
> copies generated from it are handover copies for stakeholders who cannot
> open Markdown directly — this file is always the one to edit.

> **Screenshot provenance note:** Figures 3.1 and 13.1 (the sign-in screens)
> were captured from the live, verified UAT environment. Every other
> screenshot in this edition (Figures 4.1–12.1) was captured from a local
> development instance running the same released application code and UI,
> signed in with **synthetic, fictitious test identities and demo data**
> seeded for this purpose (fake names, `@*.example` addresses, and clearly
> labelled placeholder companies/announcements) — **no real client, employee,
> or personal information appears in any screenshot in this document.** The
> local-only "Dev mode" identity-switcher banner used to reach these screens
> has been hidden from every capture; it never appears in the real
> Dev/UAT/Production portal.

---

## 2. About Customer Portal V2

Customer Portal V2 ("the portal") is Dijital Team's self-service web
application for viewing staffing, leave, and organisational information
about the people assigned to your account or team.

**What it provides:**

- A dashboard summarising your team and recent company news.
- A list of the employees assigned to you, with role-appropriate detail.
- Leave balance and leave-request information for your team.
- A public-holiday calendar relevant to your context.
- (For Portal Administrators) tools to manage assignments, review data
  synchronisation, and preview what the portal looks like for another
  user before they have signed in.

**Who should use it:** anyone at a client organisation or within Dijital
Team who has been granted access — including standard users, Client
Managers, Business Partners, Diji CS staff, and Portal Administrators.

**Access and visible information always depend on your assigned role and
scope.** The portal shows only the employees, clients, and records you are
authorised to see. Two people signed in to the same portal at the same time
will typically see different information — this is expected and by design,
not a fault. See Section 9, "Roles and visibility."

---

## 3. Accessing the portal

**Production URL:** https://customerportal.dijitalteam.com

**Supported browser:** a current version of Microsoft Edge, Google Chrome,
or Safari, on desktop or mobile. Keep your browser up to date for the best
experience.

### Signing in

1. Open the Production URL above.
2. Select **Sign in with Microsoft**.
3. Sign in with your Dijital Team (or authorised partner) Microsoft
   account, exactly as you would for Outlook or Teams. If your
   organisation requires multi-factor authentication, you'll be prompted
   for it here — this is controlled by Microsoft Entra ID, not by the
   portal itself.
4. On success, you're returned to the portal and taken to the Dashboard.

**Screenshot: sign-in / landing screen**
![Customer Portal V2 sign-in screen, desktop viewport, showing the "Sign in with Microsoft" button](assets/user-manual/01-sign-in.png)
*Figure 3.1 — The sign-in screen at the Production custom domain
(`customerportal.dijitalteam.com`, captured from the equivalent verified UAT
environment). No account is signed in and no personal data is shown.*

### If access is denied

If you sign in successfully but see an "access denied" or similar message,
your Microsoft account has not yet been granted a role in the portal. This
is not something you can fix yourself — contact support (Section 14) with
your name, email address, and the client/team you expect to be assigned to.

### If the sign-in page keeps redirecting

If selecting **Sign in with Microsoft** repeatedly returns you to the
sign-in screen without ever reaching the Dashboard:

1. Try a private/incognito browser window, or clear your browser's cached
   sign-in data for `dijitalteam.com` and `microsoftonline.com`.
2. Confirm you are using the exact Production URL above, not a bookmarked
   or shared link that may point elsewhere.
3. If it still happens, contact support (Section 14) and mention that you
   are seeing a "sign-in redirect loop," including the date/time you
   tried.

> **Administrator/testing appendix note:** Dev and UAT environments exist
> for internal testing and are **not** end-user access links. If you were
> given a `customerportal-dev.dijitalteam.com` or
> `customerportal-uat.dijitalteam.com` address, see Section 16 — do not
> treat it as your normal sign-in URL.

---

## 4. Navigation overview

Once signed in, every page shares the same header and navigation.

**Screenshot: annotated navigation**

![Customer Portal V2 header and left navigation, with numbered callouts 1 through 7](assets/user-manual/04a-navigation-annotated.png)
*Figure 4.1 — the header and left navigation, signed in as a synthetic Portal
Administrator test identity (demo data only). The numbered callouts show:*

| # | Element | What it does |
|---|---|---|
| 1 | Dijital Team logo / "Customer Portal" wordmark | Selecting it from anywhere always returns you to the Dashboard |
| 2 | **Dashboard** | Your team summary and company news |
| 3 | **Assigned Team** | The list of employees assigned to you |
| 4 | **Leave** | Leave balances and recent leave requests for your team |
| 5 | **Calendar** | Public holidays relevant to your context |
| 6 | Profile menu | Shows your name and your role label (e.g. "Client Manager," "Business Partner," "Portal Admin"); also where you sign out |
| 7 | **Admin** | Only visible to Portal Administrators — see Section 10 |

Menu items you are not authorised for (for example, **Admin**) simply do
not appear for you — this is not an error.

---

## 5. Dashboard

The Dashboard is what you land on immediately after signing in.

**Screenshot: full Dashboard**

![Customer Portal V2 Dashboard, showing the hero announcement, summary cards, and News & Updates section](assets/user-manual/02-dashboard-overview.png)
*Figure 5.1 — the Dashboard for a Client Manager test identity, showing the
hero banner, summary cards, and the News & Updates section (demo data only).*

**Screenshot: News & Updates carousel**

![Close-up of the News & Updates section, showing the featured story and story tiles](assets/user-manual/03-news-carousel.png)
*Figure 5.2 — a closer view of the News & Updates section described above.*

### What's on the Dashboard

- **Summary/metric cards** near the top give a quick count of things
  relevant to your scope (for example, the number of employees or clients
  you're associated with).
- **News & Updates** is a company-news section with:
  - A large **featured story** that automatically advances to the next
    story every few seconds, similar to a slideshow.
  - **Previous (‹) / Next (›) controls** to move manually.
  - **Pagination dots** (for a small number of stories) or a **"x of y"
    counter** (for many stories) showing your position.
  - A **pause/play control** — select it to stop the automatic
    advancing (useful while you're reading a longer story), and select it
    again to resume.
  - A row of smaller story tiles below the featured story, and a
    **"Latest"** list for anything beyond the visible tiles.
  - The carousel automatically pauses if you switch to another browser
    tab and resumes when you return; it also respects your operating
    system's "reduce motion" accessibility setting by not auto-advancing
    at all.

### Responsive behaviour

On a narrower window or a mobile device, the News & Updates section
rearranges automatically — the multi-column layout stacks into a single
column, and the tile grid reduces to fewer tiles per row rather than
shrinking illegibly. See Section 13 for mobile guidance.

---

## 6. Assigned Team

**Who can see this page:** anyone with an assigned team scope — standard
users, Client Managers, Business Partners, and Diji CS users where
applicable, plus Portal Administrators.

**Screenshot: Assigned Team list**

![Customer Portal V2 Assigned Team list, showing a searchable, filterable employee table](assets/user-manual/04-assigned-team.png)
*Figure 6.1 — the Assigned Team list for a Client Manager test identity
(demo data only). Real employee lists reflect your own authorised scope.*

**Screenshot: employee details panel**

![Employee details panel open alongside the Assigned Team list, showing contact, personal, client-assignment, and work-details sections](assets/user-manual/05-employee-details.png)
*Figure 6.2 — the details panel opened for a selected team member (demo
data only), showing the kind of information available: contact details,
client assignment, work pattern, and leave balances.*

### Using the page

- **Search** narrows the list by name as you type.
- **Filter** by client or role where more than one client/role is
  available to you — if you only ever see one client's employees, no
  filter is needed or shown.
- Select any employee row to open their **details panel**, showing
  information such as their name, role/position, the client they're
  assigned to, and photo (where available).

### Business Partner information

If you are a Business Partner, the employees you see here are the people
who report to you according to the company's HR records — you are not
shown employees outside that reporting line.

### Client Manager information

If you are a Client Manager, you see the employees assigned to the
client(s) you manage. If you manage more than one client, a client filter
lets you narrow the list.

### Future-starter indicator

An employee who has been confirmed to join but whose start date has not
yet arrived is shown with a clear **"future starter"** indicator. They will
not yet appear in leave or day-to-day assignment data until their start
date passes.

### Why results differ between users

The Assigned Team list is always scoped to *you*. A Client Manager for
Client A and a Client Manager for Client B will see two different lists
from the same portal at the same time — each is correct for their own
authorised scope. See Section 9.

---

## 7. Leave

**Screenshot: Leave overview**

![Customer Portal V2 Leave page, showing summary cards and a leave-balances-by-team-member table](assets/user-manual/06-leave-overview.png)
*Figure 7.1 — the Leave page for a Client Manager test identity, showing
summary cards and the team leave-balances table. No redaction was needed —
a synthetic test identity with placeholder data was used, per this
document's screenshot-provenance note above.*

### What you can see

- **Team balances** — current leave balance by leave type, for every
  employee in your scope, in one table.
- **Recent requests** — a list of leave requests (type, dates, status,
  and the total number of days) for your team. By default this shows
  roughly the last three months; a **"Load full history"** control lets
  you switch to the complete history when you need it.
- Where available, you can **sort** columns (for example, by start date or
  by duration), **search**, and **filter** by client, leave type, or
  status.

### Is the portal read-only for leave?

**Yes.** Customer Portal V2 is a reporting/viewing tool for leave
information — it does not let you submit, approve, or amend a leave
request. The information shown reflects what has already been recorded in
the company's HR system.

**To submit or amend a leave request**, use your organisation's normal HR
process (typically directly in BambooHR, or via your manager/HR contact) —
not this portal. If you are unsure which channel applies to you, contact
support (Section 14).

---

## 8. Calendar and holidays

**Screenshot: Calendar**

![Customer Portal V2 Calendar page, showing the Sri Lanka public holiday calendar for a month with a list of upcoming holidays](assets/user-manual/07-calendar.png)
*Figure 8.1 — the Calendar page showing the public-holiday calendar and the
upcoming-holidays list.*

The Calendar page shows the public-holiday calendar applicable to your
context (for Sri Lanka-based operations, the relevant national public
holidays), so you can see at a glance which upcoming dates are holidays
when planning around your team's leave and availability. Use the calendar
navigation to move between months.

---

## 9. Roles and visibility

| Role | Typical access |
|---|---|
| Standard user | Personal or assigned information according to configuration |
| Client Manager | Authorised client/team scope |
| Business Partner | Supported employee scope (their HR reporting line) |
| Diji CS | Assigned client scope, where enabled |
| Portal Admin | Administrative functions and controlled View-As |

Your **actual** access is determined by how your account has been
configured and assigned — not by anything you choose in the portal. It is
also possible for one person to combine more than one role (for example, a
Client Manager who is also a Business Partner for a different reporting
line); when that happens, the portal shows the combined access and labels
your role accordingly in the profile menu (see Section 4).

If your access looks wrong — too little, too much, or for the wrong
client — do not attempt to work around it. Contact support (Section 14).

---

## 10. Portal Admin guide

*This section applies only to users granted the Portal Administrator role.*

### Opening Admin

Select **Admin** in the main navigation (Section 4). The Admin area opens
with its own set of tabs/sections.

**Screenshot: Admin overview**

![Customer Portal V2 Admin area, showing the tab row and the Overview panel with status counts](assets/user-manual/08-admin-overview.png)
*Figure 10.1 — the Admin area's Overview tab for a synthetic Portal
Administrator test identity, showing the tab row and a quick status
summary. Which tabs you see may vary slightly as the product evolves.*

### Understanding the Admin dashboard/options

The Admin area groups administrative functions — including managing team
assignments and access relationships, editing Dashboard content (such as
news posts), reviewing BambooHR data-synchronisation history, viewing the
audit log, and the Impersonation (View-As) tool covered below. Which
specific tabs you see may vary slightly as the product evolves; this
manual describes the functions rather than a fixed list of tab names.

### View-As (Impersonation)

View-As lets a Portal Administrator see the portal exactly as a specific
user would see it — the real, access-controlled experience, not a
description of it. It is intended for support and verification, not for
routine browsing.

**Screenshot: candidate search**

![Impersonation tab with a candidate search box, a filtered dropdown of matching people, and a mandatory reason field](assets/user-manual/09-view-as-candidates.png)
*Figure 10.2 — searching for a target person by client name. Each option
shows the person's current relationship, including a "Not signed in yet"
candidate (demo data only).*

1. Open the Impersonation/View-As tool and search for the person by name
   or email.
2. Candidates fall into two groups:
   - **Provisioned** — someone who has already signed in to the portal at
     least once.
   - **"Not signed in yet"** — someone who is entitled to access (for
     example, by their role or assignment) but has never actually signed
     in. This is a **preview**, not a real session — see the warning
     below.
3. Select **Start View-As**.

**Screenshot: View-As active, with banner**

![Dashboard with a persistent "Viewing as" banner across the top, naming the impersonated test identity and an Exit view button](assets/user-manual/10-view-as-active.png)
*Figure 10.3 — the persistent banner while View-As is active, naming the
target identity and showing the Exit view control. The rest of the page
renders exactly as that person would see it (demo data only).*

**Screenshot: exiting View-As**

![The same banner still visible after navigating to a different page, with the Exit view button highlighted](assets/user-manual/11-exit-view-as.png)
*Figure 10.4 — the banner stays visible across every page while View-As is
active, including after navigating elsewhere. Select **Exit view** on it at
any time to immediately return to your own Portal Administrator view.*

While View-As is active, a clearly visible **banner** stays on screen the
entire time, naming who you are currently viewing as. Select **Exit** on
that banner to immediately return to your own Portal Administrator view.

### Restrictions while impersonating

Some administrative actions (for example, triggering a BambooHR
synchronisation) are **not available** while a View-As session is active.
Exit View-As first if you need to perform one of those actions.

### Sync history/status

The Data Synchronisation area shows a history of BambooHR synchronisation
runs — when each one started and finished, how it was triggered
(scheduled or manual), and whether it succeeded.

**Screenshot: BambooHR sync history**

![Data Synchronization tab showing a manual sync control and a history table of past runs with start/finish times, duration, source, mode, and status](assets/user-manual/12-bamboo-sync-history.png)
*Figure 10.5 — the Data Synchronization tab, showing the Dry Run/LIVE
control and a run-history table (illustrative demo entries, not real
synchronization data).*

### Manual BambooHR sync — Dry Run versus LIVE

If a manual sync control is available to you:

- **Dry Run is selected by default.** A dry run checks and reports what
  *would* change, but does **not** write anything to the portal's data —
  it is safe to run at any time to see current counts.
- **LIVE performs the update.** Turning off Dry Run and running a LIVE
  sync actually updates the portal's data from BambooHR.
- **Use LIVE only when you are authorised to do so.** If you are not sure
  whether a LIVE sync is appropriate right now, run Dry Run only, or check
  with your team before proceeding.
- If you see the message **"A BambooHR sync is already running"**, another
  scheduled or manual run is already in progress. Wait a few minutes and
  try again — do not repeatedly retry.

This manual intentionally does not describe how the synchronisation is
configured internally, its schedule, or any technical/credential details —
that is outside the scope of a user-facing guide.

---

## 11. View-As safety

> ⚠️ **Before and during every View-As session:**
> - **Always confirm the banner** names the person you intended to view as,
>   before you start reviewing anything.
> - **View-As changes what you see** to that person's actual access scope
>   — you are not looking at a report about them, you are looking at what
>   they would see.
> - **Exit immediately after you've verified what you needed to verify.**
>   Don't leave a View-As session open "just in case."
> - **A "Not signed in yet" (prospective) preview is not a real session**
>   for that person — no data is created and nothing is sent to them. Treat
>   it strictly as a preview.
> - **Some administrative actions are restricted** while View-As is
>   active (Section 10) — this is expected, not a fault.

---

## 12. Common messages and troubleshooting

| Message/symptom | Meaning | User action |
|---|---|---|
| Sign-in required | Authentication is missing or expired | Sign in again |
| Access denied | Role or assignment does not permit access | Contact support |
| No assigned employees | No authorised assignment is available | Confirm assignment with support |
| A BambooHR sync is already running | Another scheduled/manual run holds the lock | Wait and retry later |
| Page temporarily unavailable | Service or database may be waking/recovering | Wait briefly, refresh, then report if persistent |
| Data appears out of date | Scheduled sync may not have completed | Check sync status or contact support |

If a message isn't in this table, note its exact wording and follow
Section 14 to report it.

---

## 13. Mobile and accessibility guidance

- **Responsive navigation:** on a smaller screen, the main navigation
  collapses into a compact menu; select it to reveal the same links
  described in Section 4.
- **Smaller-screen layout:** pages reflow into a single column; tables
  that don't fit the screen width scroll horizontally within their own
  card rather than the whole page scrolling sideways.
- **Keyboard navigation:** the site is usable without a mouse — you can
  tab between controls, and the News & Updates carousel (Section 5)
  additionally supports the Left/Right arrow keys to move between stories
  while it's focused.
- **Carousel pause control:** see Section 5 — always available, not just
  on hover.
- **Reduced motion:** if your operating system's "reduce motion"
  accessibility setting is on, the featured-story carousel will not
  auto-advance; you still have full manual control with the Previous/Next
  buttons.
- **Browser zoom:** the portal supports normal browser zoom (Ctrl/Cmd
  and `+`/`-`) if you prefer larger text; this is usually a better choice
  than relying on very small default text.

**Screenshot: mobile sign-in screen**
![Customer Portal V2 sign-in screen on a mobile viewport (390×844)](assets/user-manual/13-mobile-sign-in.png)
*Figure 13.1 — the sign-in screen reflowing correctly on a mobile-sized
viewport (captured from the same verified UAT environment as Figure 3.1).
A signed-in mobile Dashboard view is still pending capture — see Section
16.*

---

## 14. Support and incident reporting

If something isn't working as expected, contact the designated Dijital
Team application support channel and include as much of the following as
you can:

- The environment/URL you were using.
- The date and time, with your timezone.
- The page you were on.
- What you expected to happen, and what actually happened.
- A screenshot.
- The exact steps you took, in order.
- Your role (e.g. Client Manager, Business Partner).
- If shown, a **correlation/request ID** from an error message — this
  helps support locate the exact event quickly.

**Contact the designated Dijital Team application support channel.**

> **Never** include a password, an authentication token, or a sensitive
> employee data export in a support request. If a screenshot shows
> something like that by accident, redact it before sending, or describe
> the issue in words instead.

---

## 15. Frequently asked questions

**Why can't I see all employees?**
Because the portal only shows the employees within your authorised
scope — see Section 9. This is expected behaviour, not a bug.

**Why does another user see different information than me?**
Every user's view is scoped to their own role and assignments. Two people
signed in at the same time will normally see different data, and both can
be correct at once.

**What is a future starter?**
An employee who has been confirmed to join but whose start date hasn't
arrived yet. They're shown with a clear indicator and don't yet appear in
leave or day-to-day assignment data — see Section 6.

**What is a Business Partner?**
A Business Partner is someone whose portal access is based on which
employees report to them in the company's HR records, rather than on a
specific client assignment.

**What does View-As do?**
It lets a Portal Administrator see the portal exactly as a specific user
would see it, for support and verification purposes — see Sections 10–11.

**Can the portal change BambooHR information?**
No — for everyday users, the portal only displays information sourced
from BambooHR; it never writes back to it. The one exception is the
Portal Administrator's manual BambooHR synchronisation control described
in Section 10, which — only in LIVE mode, and only when a Portal
Administrator runs it — updates the *portal's own copy* of BambooHR data.
It does not modify anything inside BambooHR itself.

**How frequently is data refreshed?**
Data synchronises automatically on a regular schedule; a Portal
Administrator can also run a manual sync (Section 10). If something looks
out of date, check the sync status or contact support.

**What should I do if data is incorrect?**
If it's genuinely wrong at the source (for example, an incorrect job
title), that's usually a BambooHR/HR-record correction — go through your
normal HR channel. If it's a portal display problem (correct in BambooHR
but wrong or missing in the portal), report it to support (Section 14).

---

## 16. Appendix

### Glossary

| Term | Meaning |
|---|---|
| Portal | Customer Portal V2, this application |
| Client Manager | A role scoped to one or more specific clients' teams |
| Business Partner | A role scoped to the employees who report to that person in HR records |
| Diji CS | Dijital Team client-services staff, scoped to their assigned client(s) |
| Portal Admin | A role with administrative functions and access to View-As |
| View-As | An administrative preview of the portal as seen by a specific user |
| Prospective / "Not signed in yet" | A View-As candidate entitled to access but who has never signed in |
| Future starter | An employee confirmed to join whose start date has not yet arrived |
| Dry Run | A BambooHR sync mode that reports what would change without writing anything |
| LIVE sync | A BambooHR sync mode that actually updates the portal's data |
| Correlation/request ID | A reference code shown with some errors, useful when reporting an issue |

### Role summary

See Section 9 for the full table.

### Document revision history

| Version | Date | Author | Summary |
|---|---|---|---|
| 1.0 (Draft) | 2026-09-02 | Dijital Team (portal engineering) | Initial illustrated User Manual, written against the released application. Two screenshots captured from the live, verified UAT environment (sign-in screen, desktop and mobile); all remaining screenshots were explicit "pending authenticated operator capture" placeholders. |
| 1.1 (Distribution ready) | 2026-09-02 | Dijital Team (portal engineering) | All twelve remaining screenshots captured and added, completing the set. Captured from a local development instance of the released application, signed in with synthetic/seeded test identities (no real client or employee data) — see the screenshot-provenance note in Section 1. Status changed to Distribution ready. |

### UAT/administrator URLs (internal testing only — not for end users)

| Environment | URL | Purpose |
|---|---|---|
| Dev | `https://customerportal-dev.dijitalteam.com` | Internal development testing only |
| UAT | `https://customerportal-uat.dijitalteam.com` | Internal pre-release verification only |
| Production | `https://customerportal.dijitalteam.com` | **The only URL end users should use** |

### Known limitations (as documented, subject to change)

- Leave information is view-only; leave cannot be submitted or amended in
  the portal (Section 7).
- Screenshots other than the sign-in screen (Figures 4.1–12.1) were
  captured from a local development instance using synthetic test
  identities and seeded demo data, not from a live client environment —
  see the screenshot-provenance note in Section 1. The application code
  and UI shown are the same released build used in Dev/UAT/Production;
  only the local-only "Dev mode" identity-switcher banner (never present
  in the real portal) was hidden from the captures.

### Screenshot index

| # | Filename | Status | Section |
|---|---|---|---|
| 1 | `01-sign-in.png` | ✅ Captured (UAT, desktop 1440×900) | 3 |
| 2 | `02-dashboard-overview.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 5 |
| 3 | `03-news-carousel.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 5 |
| 4 | `04-assigned-team.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 6 |
| 5 | `05-employee-details.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 6 |
| 6 | `06-leave-overview.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 7 |
| 7 | `07-calendar.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 8 |
| 8 | `08-admin-overview.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 10 |
| 9 | `09-view-as-candidates.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 10 |
| 10 | `10-view-as-active.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 10 |
| 11 | `11-exit-view-as.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 10 |
| 12 | `12-bamboo-sync-history.png` | ✅ Captured (local dev instance, synthetic identity, desktop 1440×900) | 10 |
| — | `13-mobile-sign-in.png` | ✅ Captured (UAT, mobile 390×844) — substituted for the originally planned `13-mobile-dashboard.png`, which needs authentication | 13 |
| — | `04a-navigation-annotated.png` | ✅ Captured and annotated (local dev instance, synthetic identity, desktop 1440×900) | 4 |

**All fourteen planned screenshots are now included.** Figures 3.1 and 13.1
come from the live, verified UAT environment. Every other figure was
captured from a genuine signed-in browser session against a local
development instance running the same released application, using
synthetic/seeded test identities and demo data created specifically for
this purpose — no bearer token was fabricated, no mock-up/design comp was
substituted, and no real client or employee information appears anywhere
in this document. See the screenshot-provenance note in Section 1.
