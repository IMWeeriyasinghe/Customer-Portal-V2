# Adding a What's New announcement

What's New (`/whats-new`, Help → What's New) is driven entirely by one typed catalogue:
[`apps/api/app/whats_new/catalogue.py`](../../apps/api/app/whats_new/catalogue.py). The page
layout never changes per release. You add data and the page renders it.

The API filters the catalogue for the signed-in (or View-As) identity before anything reaches
the browser (`GET /api/v1/me/whats-new`). Announcement text, ids and rules are not in the web
bundle.

## When to add one

Only for a **user-facing** improvement that is verified and shipped. Don't add entries for bug
fixes, security hardening, dependency upgrades, internal integrations (e.g. HubSpot), or
infrastructure. Not every version needs an entry.

## 1. Register the release

Add a `Release` at the top of `RELEASES` (order in the file doesn't matter; the service sorts
by version):

```python
Release(
    version="2.23.0",                       # must equal the VERSION that ships it
    title="Faster leave approvals",
    summary="One line, written for the person using the portal.",
    available_on={"dev": date(2026, 12, 2)},  # only dates actually recorded
    features=(...),
),
```

Because notifications follow publication, a new release's announcements appear as **New** for
every eligible user as soon as that release is deployed to their environment.

`available_on` holds the date the release reached each environment. **Only add a date that is
recorded** in `ENVIRONMENT_RELEASES.md` or a release tag. A missing environment shows the version
without a date. The running release also picks up that environment's `RELEASE_DATE` setting
automatically. The artifact is promoted unchanged DEV → UAT → PROD, so a UAT/PROD date can only
be added in a later release (after the fact); that's expected.

A release newer than the running `app_version` is never shown, so committing the entry early is
safe.

## 2. Add feature announcements

```python
Feature(
    id="wn-2.23.0-leave-approvals",  # wn-<version>-<slug>; stable forever, never reused
    title="Approve leave in one click",
    description="Benefit first. No internal terms (endpoint, Azure, migration, HubSpot...).",
    category="leave",                 # client-services | merchandise | leave | team-access | management | help
    icon="calendar",                  # a key in components/whats-new/WhatsNewIcon.tsx (unknown -> sparkle)
    applies=Applicability(...),       # step 3
    route="/leave",                   # optional; "Open" when there is no tour
    tour_id=None,                     # step 4
    doc_section_id="leave",           # step 5
),
```

The `id` is what users' read state is stored against (`user_announcement_reads`). Changing it
makes the announcement unread again for everyone.

## 3. Define who can see it

`Applicability` reuses the Effective Access model. Every field present must hold (AND):

| Field | Meaning |
|---|---|
| `any_permissions` / `all_permissions` | Permission keys from `app/models/rbac.py` (`PERM_*`) |
| `assignment_types` | `CLIENT_USER` / `CLIENT_MANAGER` / `DIJI_CS`, any-of, from active relationships |
| `client_services` | `"brochures"` / `"merchandise"`: the same eligibility as `/me.client_services` (already honours each service's flag and relationship rules) |
| `requires_settings` | `Settings` booleans that must be true in this environment (rollout / feature flags) |
| `is_portal_admin`, `is_business_partner` | Exact match |
| `client_ids` | Server-only allowlist; never serialized |

Gate on what makes the **feature** usable, not on a role name. Use the same permission the
feature's own endpoint checks. A customer-facing Client Services feature should use
`client_services=(...)`, not a permission alone. Leave `applies` empty only for something every
signed-in user has.

## 4. Associate a guided tour (optional)

Set `tour_id` to an existing tour in `apps/api/app/help_centre/tours.py`. **Show me** appears only when the viewer
can run that tour. Never change a tour ID, because people's saved progress uses it.

## 5. Associate documentation (optional)

Set `doc_section_id` to an article ID from the Help Centre (`apps/api/app/help_centre/articles/`). **Learn more**
appears only when the viewer can read that article. For a new feature, set the article's `introduced_in` version too.
It then appears under **Recently added** and links back to What's New. See `docs/help/AUTHORING.md`.

Backend tests fail if a linked article does not exist.

## 6. Publish

`status="published"` is the default. Use `status="draft"` (on the `Release` or a single
`Feature`) to see it only in local `dev`/`test` environments, never on azure-dev, UAT or Prod.
Shipping the release (VERSION bump + deploy) is what publishes it in an environment.

## 7. Verify visibility across roles

1. Add assertions to `apps/api/tests/authorization/test_whats_new.py`. The `CLIENT_FACING`,
   `EVERYONE` and `MANAGEMENT` sets there are the matrix; add your id to the right one. Cover at
   least one persona that must **not** see it.
2. `tmp/safe-dev/pytest.sh tests/authorization/test_whats_new.py tests/test_whats_new_service.py`
   (the service test checks unique ids, known permission keys and flags, and banned internal terms).
3. `npx vitest run __tests__/whatsNew.catalogueSync.test.ts`.
4. After deploy, check the page as a Client User and an administrator (View-As works and is
   read-only).

## How "New" works

Unread ("New", counted in the sidebar badge and listed under **New for You**) is decided by
**publication, never by elapsed time**:

- `NOTIFICATION_BASELINE_VERSION` in `catalogue.py` is fixed at **2.21.0**, the release before
  What's New existed. Announcements in releases at or below it are browse-only history and
  never count as unread, so existing users don't get a backlog.
- Every announcement in a **newer** release counts as unread for each user who can see it, until
  that user acknowledges it. Nothing expires after a number of days, and the state persists across
  sessions and devices (`user_announcement_reads`).
- **Never raise the baseline** to silence a release, and **never reuse or rename an id** to
  re-trigger one. A new release simply adds new ids.
- A user who later gains access to a post-baseline feature sees it as unread. Losing access
  removes it from the list and from the count.

An announcement is acknowledged only when its card has been at least half on screen for one second
in a visible tab, or through **Mark all as read**. Search results, collapsed release history and the
Dashboard card's dismiss button never acknowledge anything. View-As shows the target's
announcements with nothing new and can't acknowledge. Reading an announcement never touches tour
state, and the reverse is also true.

## Page layout

`/whats-new` shows **New for You** (unread, newest first) above the latest release. A card shown
there isn't repeated below. A search box filters the user's own, already-authorized list by
feature title, description, category, release title, summary and version. No search index exists
server-side.
