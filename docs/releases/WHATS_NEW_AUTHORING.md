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
    category="leave",                 # client-services | leave | team-access | management | help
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

Set `tour_id` to an existing `tour_id` in `apps/web/lib/tours/definitions/`. **Show me** appears
only when the viewer passes that tour's own applicability and step permissions
(`canLaunchTour`); otherwise the card offers **Open** (if `route` is set) or nothing.

## 5. Associate documentation (optional)

Set `doc_section_id` to an existing section id in `apps/web/lib/docs/sections/`. **Learn more**
appears only when that section is visible to the viewer.

`apps/web/__tests__/whatsNew.catalogueSync.test.ts` fails if a `tour_id`, `doc_section_id` or
`route` doesn't exist.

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

An announcement can count as new only if its release is the newest one **that viewer** can see,
or reached this environment within the last 14 days. Older announcements stay browsable but
never light the Help dot. A card becomes read when it has been at least half on screen for one
second in a visible tab, or on **Mark all as read**. View-As shows the target's announcements
with nothing new and can't acknowledge anything. Reading an announcement never touches tour
state, and the reverse is also true.
