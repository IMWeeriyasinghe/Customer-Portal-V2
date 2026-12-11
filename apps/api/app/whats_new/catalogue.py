"""
The What's New release catalogue - customer-facing announcements only.

Not every version gets an entry: bug fixes, security hardening, internal
integrations and infrastructure work are deliberately absent (2.11.1,
2.12.x, 2.13.1/2.13.2, 2.14.1, 2.14.2, 2.15.1, 2.17.1, 2.19.1, 2.20.1,
2.21.0). Each feature below was checked against its release's
RELEASE_MANIFEST notes.

`available_on` dates come only from docs/releases/ENVIRONMENT_RELEASES.md
and the uat-*/prod-* release tags. Where an environment's date is not
recorded it is left out, never guessed:
- 2.10.0 / 2.11.0: first promoted with 2.12.0, Dev+UAT+Prod on 2026-10-06.
- 2.13.0: tags uat-2026-10-12 / prod-2026-10-12 (as 2.13.2); Dev date not recorded.
- 2.14.0: tags uat-2026-10-14 / prod-2026-10-14; Dev date not recorded.
- 2.15.0: Dev+UAT+Prod on 2026-11-16.
- 2.16.0-2.20.0: Dev only, 2026-11-18. Not yet promoted.
- 2.22.0: Dev only, 2026-11-21 (tag dev-2.22.0). 2.24.0: not yet recorded
  anywhere - the running environment's RELEASE_DATE supplies it there.

Notifications: only releases newer than NOTIFICATION_BASELINE_VERSION count
as unread (see app/whats_new/service.py). Everything up to 2.21.0 was in the
catalogue before notifications existed and is browse-only history.

How to add a release: see docs/releases/WHATS_NEW_AUTHORING.md.
"""
from datetime import date

from app.help_centre.features import LEAVE_APPROVERS, OVERVIEW
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER, DIJI_CS
from app.models.rbac import (
    PERM_ACCESS_LOOKUP_VIEW,
    PERM_ACCESS_MANAGE,
    PERM_ACCESS_USERS_MANAGE,
    PERM_CLIENT_DOCUMENTS_MANAGE,
    PERM_IMPERSONATION_USE,
    PERM_LEAVE_VIEW,
    PERM_MERCHANDISE_CATALOGUE_MANAGE,
    PERM_MERCHANDISE_CATALOGUE_VIEW,
    PERM_MERCHANDISE_REQUESTS_MANAGE,
    PERM_MERCHANDISE_REQUESTS_SUBMIT,
    PERM_MERCHANDISE_REQUESTS_VIEW,
    PERM_PORTAL_INVITATIONS_MANAGE,
    PERM_SYNC_VIEW,
    PERM_TEAM_ASSIGNMENTS_MANAGE,
    PERM_TEAM_ASSIGNMENTS_VIEW,
)
from app.services.client_services import SERVICE_BROCHURES, SERVICE_MERCHANDISE
from app.whats_new.types import Applicability, Feature, Release

# Releases at or below this version never count as unread. Fixed forever at
# the release before What's New shipped; new releases are simply newer.
NOTIFICATION_BASELINE_VERSION = "2.21.0"

_MERCH_ON = ("merchandise_requests_enabled",)
_DOCS_ON = ("client_documents_enabled",)

RELEASES: tuple[Release, ...] = (
    Release(
        version="2.31.0",
        title="Leave approval notifications",
        summary="See how many leave requests need your decision, and get notified about new ones.",
        available_on={},
        features=(
            Feature(
                id="wn-2.31.0-leave-approval-notifications",
                title="Know when leave needs your decision",
                description=(
                    "Leave now shows how many requests are waiting for your decision, and the bell in the "
                    "header lists new ones. Open a request straight from a notification; reading it never "
                    "changes the request. Approvers can also receive an email when a new request arrives."
                ),
                category="leave",
                icon="bell",
                applies=Applicability(any_permissions=(PERM_LEAVE_VIEW,)),
                route="/leave",
                doc_section_id="leave-approvals",
            ),
        ),
    ),
    Release(
        version="2.30.0",
        title="Clearer leave approvals, a compact sync overview and personal invitations",
        summary="A redesigned leave request panel, a tidier sync overview and friendlier invitations.",
        available_on={},
        features=(
            Feature(
                id="wn-2.30.0-leave-request-panel",
                title="A clearer leave request panel",
                description=(
                    "Opening a leave request now shows the team member, the request, the decision and an "
                    "activity timeline in one panel. Where the approver cannot be confirmed, the panel says so "
                    "instead of guessing. On a phone, Recent Requests and Leave Approvals show as cards."
                ),
                category="leave",
                icon="check",
                applies=Applicability(any_permissions=(PERM_LEAVE_VIEW,)),
                route="/leave",
                doc_section_id="leave-approvals",
            ),
            Feature(
                id="wn-2.30.0-sync-overview-compact",
                title="A compact Data Synchronisation overview",
                description=(
                    "The overview now leads with three figures: how often data refreshes, the last successful "
                    "refresh and the time to the next one. Older details sit under Diagnostics, and errors are "
                    "shown as short plain-language summaries."
                ),
                category="management",
                icon="calendar",
                applies=Applicability(any_permissions=(PERM_SYNC_VIEW,)),
                route="/admin",
                doc_section_id="data-synchronization",
            ),
            Feature(
                id="wn-2.30.0-super-admin-documents",
                title="Super Administrators can browse every client's documents",
                description=(
                    "Portal Super Administrators can now open Brochures & Documents and filter by client and "
                    "audience, without needing a client relationship."
                ),
                category="client-services",
                icon="document",
                applies=Applicability(
                    roles=("portal_super_administrator",),
                    requires_settings=_DOCS_ON,
                ),
                route="/services/brochures",
            ),
            Feature(
                id="wn-2.30.0-invitation-greeting",
                title="Invitation emails greet people by first name",
                description=(
                    "Portal invitations now open with \"Dear\" and the recipient's first name. Shared mailboxes "
                    "such as info@ get a neutral \"Hello,\" greeting."
                ),
                category="team-access",
                icon="users",
                applies=Applicability(any_permissions=(PERM_PORTAL_INVITATIONS_MANAGE,)),
                route="/admin",
            ),
        ),
    ),
    Release(
        version="2.29.0",
        title="Approval source, sync overview and Super Administrator requests",
        summary="See who approved leave and where, and when your data was last refreshed.",
        available_on={},
        features=(
            Feature(
                id="wn-2.29.0-approval-source",
                title="See who approved leave",
                description=(
                    "Leave requests now show where a decision was made (in the portal, in the HR system, or "
                    "source unverified) and who made it, when that is known. Open History on a request in "
                    "Recent Requests to see what happened, in order. When portal decisions are turned off, "
                    "Leave Approvals says so and Approve and Reject are disabled."
                ),
                category="leave",
                icon="check",
                applies=Applicability(any_permissions=(PERM_LEAVE_VIEW,)),
                route="/leave",
                doc_section_id="leave-approvals",
            ),
            Feature(
                id="wn-2.29.0-sync-overview",
                title="Data Synchronisation overview",
                description=(
                    "Data Synchronisation now opens with an overview: how often team data refreshes (or that it "
                    "is paused), when the next refresh is due with a live countdown, the last successful "
                    "data refresh, and any running, failed or delayed sync. Times show in your local time "
                    "with UTC alongside."
                ),
                category="management",
                icon="calendar",
                applies=Applicability(any_permissions=(PERM_SYNC_VIEW,)),
                doc_section_id="data-synchronization",
            ),
            Feature(
                id="wn-2.29.0-super-admin-merchandise",
                title="Super Administrators can request merchandise for a client",
                description=(
                    "Portal Super Administrators can now submit Merchandise Requests. Choose the client on "
                    "the New Request form; nothing is pre-selected, and the request is recorded against that "
                    "client under your own name."
                ),
                category="merchandise",
                icon="gift",
                applies=Applicability(
                    roles=("portal_super_administrator",),
                    any_permissions=(PERM_MERCHANDISE_REQUESTS_SUBMIT,),
                    requires_settings=_MERCH_ON,
                ),
                route="/services/merchandise",
                doc_section_id="merchandise-request",
            ),
        ),
    ),
    Release(
        version="2.28.0",
        title="Team Member Leave Approval and Portal Super Administrator",
        summary="Approve or reject your team members' leave requests from the Leave page.",
        available_on={},
        features=(
            Feature(
                id="wn-2.28.0-leave-approval",
                title="Approve team members' leave in the portal",
                description=(
                    "A new Leave Approvals tab lists leave waiting for your decision. Review a request, "
                    "then approve or reject it. Your decision is final and updates the team member's leave record."
                ),
                category="leave",
                icon="check",
                applies=LEAVE_APPROVERS,
                route="/leave",
                doc_section_id="leave-approvals",
            ),
            Feature(
                id="wn-2.28.0-back-of-house",
                title="Back of House employees are visible only to Super Administrators",
                description=(
                    "Employees in the Back of House department no longer appear in team lists, leave or "
                    "Management employee lists unless you hold the Portal Super Administrator role."
                ),
                category="management",
                icon="eye",
                applies=Applicability(
                    any_permissions=(PERM_ACCESS_MANAGE, PERM_ACCESS_USERS_MANAGE),
                    requires_settings=("back_of_house_exclusion_enabled",),
                ),
                doc_section_id="users",
            ),
        ),
    ),
    Release(
        version="2.27.0",
        title="Brochures & Documents: audience and external links",
        summary=(
            "Share resources with every portal user at once using All Clients audience, "
            "and add external links alongside uploaded PDFs."
        ),
        available_on={},
        features=(
            Feature(
                id="wn-2.27.0-all-clients-audience",
                title="Share a resource with all portal users",
                description=(
                    "New All Clients audience lets admins publish a document or link so it appears "
                    "for every authenticated portal user, not just users linked to a specific client."
                ),
                category="client-services",
                icon="document",
                applies=Applicability(
                    assignment_types=(CLIENT_USER, CLIENT_MANAGER, DIJI_CS),
                    requires_settings=_DOCS_ON,
                ),
                route="/services/brochures",
                doc_section_id="brochures",
            ),
            Feature(
                id="wn-2.27.0-external-links",
                title="Add external links to Brochures & Documents",
                description=(
                    "Admins can now add an external HTTPS link as a resource — users open it "
                    "directly from the Brochures & Documents page without downloading a file."
                ),
                category="client-services",
                icon="link",
                applies=Applicability(
                    assignment_types=(CLIENT_USER, CLIENT_MANAGER, DIJI_CS),
                    requires_settings=_DOCS_ON,
                ),
                route="/services/brochures",
                doc_section_id="brochures",
            ),
        ),
    ),
    Release(
        version="2.26.0",
        title="Help Centre and Portal Assistant",
        summary="Find step-by-step help for the features you use, or ask the new Portal Assistant.",
        available_on={},
        features=(
            Feature(
                id="wn-2.26.0-help-centre",
                title="Find answers in the new Help Centre",
                description=(
                    "Search clear guides for the features you can use, with screenshots, step-by-step "
                    "instructions and help with common problems."
                ),
                category="help",
                icon="search",
                route="/help",
                doc_section_id="getting-started",
            ),
            Feature(
                id="wn-2.26.0-portal-assistant",
                title="Ask the Portal Assistant",
                description=(
                    "Ask how something works, see the steps and go straight to the right page. Your "
                    "questions are not saved."
                ),
                category="help",
                icon="sparkle",
                doc_section_id="portal-assistant",
            ),
            Feature(
                id="wn-2.26.0-management-workflows",
                title="Follow step-by-step Management guides",
                description=(
                    "Follow guides for the Management areas you can use, with links to help where you need it."
                ),
                category="management",
                icon="sparkle",
                applies=Applicability(any_permissions=OVERVIEW),
                route="/help",
                doc_section_id="management-overview",
            ),
        ),
    ),
    Release(
        version="2.25.5",
        title="Notification and fulfilment link fixes",
        summary=(
            "Fixes fulfilment ticket links, notification deep-links, "
            "email rendering artefacts, and adds category icons to merchandise images."
        ),
        available_on={},
        features=(
            Feature(
                id="wn-2.25.5-category-icons",
                title="Category icons for merchandise items",
                description=(
                    "Merchandise requests without a product image now show a category icon "
                    "(gift voucher, hamper, wellness pack, branded merchandise) "
                    "instead of a plain grey placeholder."
                ),
                category="merchandise",
                icon="image",
                applies=Applicability(
                    client_services=(SERVICE_MERCHANDISE,),
                ),
                route="/services/merchandise",
                doc_section_id="merchandise-request",
            ),
        ),
    ),
    Release(
        version="2.25.4",
        title="Directory search and thumbnail fixes",
        summary=(
            "Fixes organisation directory search for ticket owner and notification recipient selection, and "
            "resolves broken product thumbnails in the admin request list."
        ),
        available_on={},
        features=(
            Feature(
                id="wn-2.25.4-directory-search",
                title="Directory search now works correctly",
                description=(
                    "Ticket owner and notification recipient directory search now correctly "
                    "finds users by name, partial name, or email address."
                ),
                category="merchandise",
                icon="search",
                applies=Applicability(
                    any_permissions=(PERM_MERCHANDISE_REQUESTS_VIEW,),
                ),
                route="/admin",
                doc_section_id="merchandise-settings",
            ),
            Feature(
                id="wn-2.25.4-thumbnails",
                title="Product thumbnails in admin request list",
                description=(
                    "Product thumbnails now load correctly in the admin merchandise request list."
                ),
                category="merchandise",
                icon="image",
                applies=Applicability(
                    any_permissions=(PERM_MERCHANDISE_REQUESTS_VIEW,),
                ),
                route="/admin",
                doc_section_id="merchandise-admin-requests",
            ),
        ),
    ),
    Release(
        version="2.25.3",
        title="Merchandise UI improvements",
        summary=(
            "Product images now appear in My Requests, the admin request list has a cleaner card layout, and "
            "directory search fields now use a proper searchable combobox with group support."
        ),
        available_on={},
        features=(
            Feature(
                id="wn-2.25.3-product-images",
                title="Product images in My Requests",
                description=(
                    "Merchandise requests now show the product thumbnail in both My Requests "
                    "and the admin management view."
                ),
                category="merchandise",
                icon="image",
                applies=Applicability(
                    client_services=(SERVICE_MERCHANDISE,),
                ),
                route="/services/merchandise",
                doc_section_id="merchandise-track",
            ),
            Feature(
                id="wn-2.25.3-admin-card",
                title="Improved admin request cards",
                description=(
                    "The admin merchandise request list now shows fulfilment stage, "
                    "ticket link, and a compact visual card layout with product thumbnails."
                ),
                category="merchandise",
                icon="list",
                applies=Applicability(
                    any_permissions=(PERM_MERCHANDISE_REQUESTS_VIEW,),
                ),
                route="/admin",
                doc_section_id="merchandise-admin-requests",
            ),
        ),
    ),
    Release(
        version="2.25.0",
        title="Client Services for Everyone + Fulfilment Tracking",
        summary="Client Services is now visible to all portal users, with live fulfilment stage tracking.",
        available_on={},
        features=(
            Feature(
                id="wn-2.25.0-client-services-visible-all",
                title="Client Services visible to all portal users",
                description=(
                    "The Client Services hub is now shown to every signed-in portal user. "
                    "Users without an eligible client see the catalogue in read-only mode."
                ),
                category="merchandise",
                icon="services",
                applies=Applicability(
                    client_services=(SERVICE_MERCHANDISE,),
                ),
                route="/services",
                doc_section_id="client-services",
            ),
            Feature(
                id="wn-2.25.0-fulfilment-tracking",
                title="Track your request through fulfilment",
                description=(
                    "Your Requests now shows the live fulfilment stage for each submitted request "
                    "so you can track exactly where it is."
                ),
                category="merchandise",
                icon="check",
                applies=Applicability(
                    client_services=(SERVICE_MERCHANDISE,),
                ),
                route="/services/merchandise",
                doc_section_id="merchandise-track",
            ),
            Feature(
                id="wn-2.25.0-notification-config",
                title="Configure merchandise notification recipients",
                description=(
                    "Management users can now set who receives internal notifications for new "
                    "merchandise requests, including Business Partner CC recipients."
                ),
                category="merchandise",
                icon="bell",
                applies=Applicability(
                    any_permissions=(PERM_MERCHANDISE_REQUESTS_MANAGE,),
                ),
                route="/admin?tab=settings",
                doc_section_id="merchandise-settings",
            ),
        ),
    ),
    Release(
        version="2.24.0",
        title="Search What's New",
        summary="Find any update in seconds, and see what's new for you first.",
        available_on={},
        features=(
            Feature(
                id="wn-2.24.0-search-and-new-for-you",
                title="Search updates and see what's new for you",
                description=(
                    "Search every update available to you by feature, release or version, and find your unread "
                    "updates together at the top of What's New."
                ),
                category="help",
                icon="search",
                route="/whats-new",
                doc_section_id="product-tours-help",
            ),
        ),
    ),
    Release(
        version="2.22.0",
        title="What's New",
        summary="One place to discover the latest improvements to the features you use.",
        available_on={"dev": date(2026, 11, 21)},
        features=(
            Feature(
                id="wn-2.22.0-whats-new",
                title="Discover what's new",
                description=(
                    "What's New shows the latest improvements to the features you can use, with a shortcut to try "
                    "each one. Find it in the sidebar or under Help."
                ),
                category="help",
                icon="sparkle",
                route="/whats-new",
                doc_section_id="product-tours-help",
            ),
        ),
    ),
    Release(
        version="2.20.0",
        title="Branded Merchandise catalogue",
        summary="Browse real branded products with photos, sizes and colours when you request merchandise.",
        available_on={"dev": date(2026, 11, 18)},
        features=(
            Feature(
                id="wn-2.20.0-branded-merchandise",
                title="Choose from the Branded Merchandise catalogue",
                description=(
                    "Merchandise requests now show the published product range with photos, size guides and "
                    "the sizes and colours actually available, so you can pick exactly what you want."
                ),
                category="client-services",
                icon="shirt",
                applies=Applicability(client_services=(SERVICE_MERCHANDISE,)),
                route="/services/merchandise",
                doc_section_id="merchandise-request",
            ),
            Feature(
                id="wn-2.20.0-catalogue-management",
                title="Manage the merchandise catalogue",
                description=(
                    "Create products, add photos and size guides, set which sizes and colours can be requested, "
                    "and publish or unpublish items - customers only ever see published products."
                ),
                category="management",
                icon="catalogue",
                applies=Applicability(
                    any_permissions=(PERM_MERCHANDISE_CATALOGUE_VIEW, PERM_MERCHANDISE_CATALOGUE_MANAGE),
                    requires_settings=_MERCH_ON,
                ),
                route="/admin?tab=catalogue",
                doc_section_id="merchandise-catalogue-manage",
            ),
        ),
    ),
    Release(
        version="2.19.0",
        title="More detail on merchandise requests",
        summary="Tell us the details that matter for each kind of merchandise.",
        available_on={"dev": date(2026, 11, 18)},
        features=(
            Feature(
                id="wn-2.19.0-merchandise-details",
                title="Item-specific request details",
                description=(
                    "Add the details each item needs - for example size and colour, or a gift value, message "
                    "and delivery date - so your request arrives complete first time."
                ),
                category="client-services",
                icon="form",
                applies=Applicability(client_services=(SERVICE_MERCHANDISE,)),
                route="/services/merchandise",
                doc_section_id="merchandise-gifts",
            ),
        ),
    ),
    Release(
        version="2.18.0",
        title="Client Services, previewed and extended",
        summary=(
            "Request merchandise outside the standard list, and preview Client Services exactly as a "
            "customer sees it."
        ),
        available_on={"dev": date(2026, 11, 18)},
        features=(
            Feature(
                id="wn-2.18.0-custom-merchandise",
                title="Request something not on the list",
                description=(
                    "Need merchandise that isn't in the standard range? Describe it with an \"Other\" request."
                ),
                category="client-services",
                icon="sparkle",
                applies=Applicability(client_services=(SERVICE_MERCHANDISE,)),
                route="/services/merchandise",
                doc_section_id="merchandise-gifts",
            ),
            Feature(
                id="wn-2.18.0-view-as-client-services",
                title="See Client Services as your customer does",
                description=(
                    "While using View As, the full Client Services area - including merchandise - is shown "
                    "read-only, so you can check what a customer sees without changing anything."
                ),
                category="management",
                icon="eye",
                applies=Applicability(all_permissions=(PERM_IMPERSONATION_USE,)),
                doc_section_id="impersonation",
            ),
        ),
    ),
    Release(
        version="2.17.0",
        title="Merchandise requests",
        summary="Order merchandise for your team straight from the portal.",
        available_on={"dev": date(2026, 11, 18)},
        features=(
            Feature(
                id="wn-2.17.0-merchandise-requests",
                title="Request merchandise",
                description=(
                    "Pick an item, add an optional note, and submit - your request goes straight to the Diji "
                    "team and you get a reference to follow up with."
                ),
                category="client-services",
                icon="gift",
                applies=Applicability(client_services=(SERVICE_MERCHANDISE,)),
                route="/services/merchandise",
                doc_section_id="merchandise-request",
            ),
            Feature(
                id="wn-2.17.0-merchandise-requests-management",
                title="Track merchandise requests",
                description="See every merchandise request from customers in one list, with its current status.",
                category="management",
                icon="list",
                applies=Applicability(
                    any_permissions=(PERM_MERCHANDISE_REQUESTS_VIEW,), requires_settings=_MERCH_ON
                ),
                route="/admin?tab=merchandise",
                doc_section_id="merchandise-admin-requests",
            ),
        ),
    ),
    Release(
        version="2.16.0",
        title="Client Services",
        summary=(
            "A new home for the services available to your organisation, starting with brochures and "
            "documents."
        ),
        available_on={"dev": date(2026, 11, 18)},
        features=(
            Feature(
                id="wn-2.16.0-brochures",
                title="Brochures & Documents",
                description="View and download the brochures and documents shared with your organisation.",
                category="client-services",
                icon="document",
                applies=Applicability(client_services=(SERVICE_BROCHURES,)),
                route="/services/brochures",
                doc_section_id="brochures",
            ),
            Feature(
                id="wn-2.16.0-client-documents-management",
                title="Share documents with clients",
                description=(
                    "Upload, rename, replace and remove the PDF documents each client can see in Client Services."
                ),
                category="management",
                icon="upload",
                applies=Applicability(
                    all_permissions=(PERM_CLIENT_DOCUMENTS_MANAGE,), requires_settings=_DOCS_ON
                ),
                route="/admin?tab=documents",
                doc_section_id="client-documents-manage",
            ),
        ),
    ),
    Release(
        version="2.15.0",
        title="Clearer leave balances",
        summary="See exactly how your leave and TOIL balances add up.",
        available_on={"dev": date(2026, 11, 16), "uat": date(2026, 11, 16), "prod": date(2026, 11, 16)},
        features=(
            Feature(
                id="wn-2.15.0-leave-balances",
                title="Accrued, taken, scheduled and available leave",
                description=(
                    "Leave and TOIL now show what has been accrued, taken and scheduled alongside the current "
                    "and available balance - all consistently in hours."
                ),
                category="leave",
                icon="calendar",
                applies=Applicability(all_permissions=(PERM_LEAVE_VIEW,)),
                route="/leave",
                doc_section_id="leave",
            ),
        ),
    ),
    Release(
        version="2.14.0",
        title="Product Tours and the User Guide",
        summary="Step-by-step tours and a searchable User Guide, available whenever you need them.",
        available_on={"uat": date(2026, 10, 14), "prod": date(2026, 10, 14)},
        features=(
            Feature(
                id="wn-2.14.0-tours-and-guide",
                title="Guided tours and a searchable User Guide",
                description=(
                    "Short walkthroughs show you around the features you use, and the User Guide explains "
                    "each one in detail. Find both under Help."
                ),
                category="help",
                icon="compass",
                route="/help",
                tour_id="release-2.14.0-product-tours-help",
                doc_section_id="product-tours-help",
            ),
        ),
    ),
    Release(
        version="2.13.0",
        title="Entra directory match",
        summary="Confirm who an invitation is for before you send it.",
        available_on={"uat": date(2026, 10, 12), "prod": date(2026, 10, 12)},
        features=(
            Feature(
                id="wn-2.13.0-entra-match",
                title="Directory match on Portal Invitations",
                description=(
                    "Portal Invitations shows whether each person matches an account in the Microsoft directory, "
                    "and you can refresh the directory on demand."
                ),
                category="management",
                icon="badge-check",
                applies=Applicability(any_permissions=(PERM_PORTAL_INVITATIONS_MANAGE,)),
                route="/admin?tab=invitations",
                tour_id="release-2.13.0-entra-directory-match",
                doc_section_id="entra-match",
            ),
        ),
    ),
    Release(
        version="2.11.0",
        title="Faster Access Lookup",
        summary="Find the person you're looking for without typing.",
        available_on={"dev": date(2026, 10, 6), "uat": date(2026, 10, 6), "prod": date(2026, 10, 6)},
        features=(
            Feature(
                id="wn-2.11.0-access-lookup-suggestions",
                title="Suggestions as soon as you start",
                description=(
                    "Access Lookup now offers a list of portal users the moment you click into the search box."
                ),
                category="team-access",
                icon="search",
                applies=Applicability(any_permissions=(PERM_ACCESS_LOOKUP_VIEW,)),
                route="/admin?tab=team",
                doc_section_id="access-lookup",
            ),
        ),
    ),
    Release(
        version="2.10.0",
        title="Team Visibility controls",
        summary="See - and adjust - who can see which team members.",
        available_on={"dev": date(2026, 10, 6), "uat": date(2026, 10, 6), "prod": date(2026, 10, 6)},
        features=(
            Feature(
                id="wn-2.10.0-access-lookup",
                title="Access Lookup",
                description="Look up exactly who can see a given team member, and why.",
                category="team-access",
                icon="search",
                applies=Applicability(any_permissions=(PERM_ACCESS_LOOKUP_VIEW,)),
                route="/admin?tab=team",
                tour_id="release-2.10.0-team-visibility",
                doc_section_id="access-lookup",
            ),
            Feature(
                id="wn-2.10.0-team-assignments",
                title="Team Assignments and exclusions",
                description=(
                    "Review which managers see which team members in one place, and exclude an individual "
                    "without changing the underlying assignment."
                ),
                category="team-access",
                icon="users",
                applies=Applicability(any_permissions=(PERM_TEAM_ASSIGNMENTS_VIEW, PERM_TEAM_ASSIGNMENTS_MANAGE)),
                route="/admin?tab=team",
                tour_id="release-2.10.0-team-visibility",
                doc_section_id="team-assignments",
            ),
        ),
    ),
)

# Kept importable for authoring tests.
ASSIGNMENT_TYPES = (CLIENT_USER, CLIENT_MANAGER, DIJI_CS)
