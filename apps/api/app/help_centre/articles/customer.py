"""Customer-facing articles. Each statement was checked against the component or endpoint it describes."""
from app.help_centre.features import LEAVE_APPROVERS
from app.help_centre.types import Article, Block, Control, Entry
from app.models.rbac import ROLE_PORTAL_SUPER_ADMINISTRATOR
from app.services.client_services import SERVICE_BROCHURES, SERVICE_MERCHANDISE
from app.services.content_applicability import Applicability

_BROCHURES = Applicability(client_services=(SERVICE_BROCHURES,))
_MERCH = Applicability(client_services=(SERVICE_MERCHANDISE,))
_BROCHURES_SUPER = Applicability(client_services=(SERVICE_BROCHURES,), roles=(ROLE_PORTAL_SUPER_ADMINISTRATOR,))
_MERCH_SUPER = Applicability(client_services=(SERVICE_MERCHANDISE,), roles=(ROLE_PORTAL_SUPER_ADMINISTRATOR,))

ARTICLES: tuple[Article, ...] = (
    Article(
        id="leave-balances",
        title="Understanding leave balances",
        summary="What Accrued, Taken, Scheduled, Current Balance and Available Balance mean.",
        category="leave",
        answer=(
            "Select a team member on the Leave page to see each leave type, including TOIL. Available Balance "
            "and Current Balance are separate figures supplied by BambooHR, and the portal shows each one "
            "as supplied."
        ),
        feature_ids=("leave",),
        keywords=(
            "leave balance", "available balance", "current balance", "accrued leave", "scheduled leave",
            "toil", "toil balance", "negative balance", "accrued", "accrued meaning",
        ),
        synonyms=(
            "time off in lieu", "holiday balance", "available holidays", "what does toil mean",
            "time in lieu", "how is toil shown", "dash instead of a balance", "negative leave balance",
            "difference between current and available balance", "leave taken meaning", "how many days off",
            "remaining leave", "holiday allowance", "leave entitlement",
        ),
        questions=("What does available leave balance mean?", "How do I check a leave balance?",
                   "Why does a leave balance show a dash?"),
        intents=("explain", "how_to"),
        related=("calendar",),
        popular=True,
        order=20,
        blocks=(
            Block("steps", "steps", "See someone's balances", steps=(
                "Open Leave.",
                "Find the team member in the balances table.",
                "Select their row to show each leave type.",
            )),
            Block("meanings", "statuses", "What each figure means", entries=(
                Entry("Accrued", "Leave earned, as supplied by BambooHR."),
                Entry("Taken", "Leave used in the year to date, as supplied by BambooHR."),
                Entry("Scheduled", "Leave BambooHR reports as scheduled."),
                Entry("Current Balance", "The current balance BambooHR reports for that leave type."),
                Entry("Available Balance", "The available balance BambooHR reports. The portal does not "
                      "calculate it from the other figures."),
            )),
            Block(
                "leave-details-figure", "figure", "See it on screen", figure_id="leave-details",
            ),
            Block("units", "note", "Hours and days", paragraphs=(
                "Balances are normally in hours and are never converted to days, because working hours differ "
                "between people. A leave type recorded in another unit keeps that unit and is left out of "
                "the hours total.",
                "Balances come from the portal's BambooHR synchronization, so a recent change may not "
                "appear straight away.",
            )),
            Block("faq", "faq", "Common questions", entries=(
                Entry("Why is there a dash instead of a number?",
                      "BambooHR has not supplied that figure. A dash does not mean zero."),
                Entry("Can I approve leave here?",
                      "Only if your Leave page shows a Leave Approvals tab. See Team Member Leave Approval."),
            )),
        ),
    ),
    Article(
        id="leave-approvals",
        title="Team Member Leave Approval",
        summary="Approve or reject your team members' leave requests from the Leave page.",
        category="leave",
        answer=(
            "Open Leave and choose the Leave Approvals tab. Select Review on a request, then Approve or "
            "Reject and confirm. The decision is sent to BambooHR as final. Approving in BambooHR still works "
            "as before; the portal is an optional extra way to decide."
        ),
        feature_ids=("leave-approvals",),
        applies=LEAVE_APPROVERS,
        keywords=(
            "leave approval", "approve leave", "reject leave", "deny leave", "pending leave",
            "leave approvals tab", "team member leave approval", "confirmation pending", "check status",
            "super administrator", "front of house", "back of house", "approval source", "approved by",
            "rejected by", "approval history", "write-back disabled", "approval source unverified",
            "observed via bamboohr sync", "last status change in bamboohr", "activity timeline",
            "leave request details", "synthetic test data", "not a verified snapshot",
            "leave notifications", "notification bell", "new leave request", "mark all as read",
            "pending badge", "new indicator", "review leave request email",
        ),
        synonyms=(
            "approve a holiday request", "decline time off", "accept a leave request",
            "leave waiting for approval", "approve time off", "leave approval email",
            "who can approve leave", "leave request needs approval", "submission failed",
            "approve leave in bamboohr instead", "can an administrator approve leave",
            "client manager from bamboohr", "read only leave approvals",
            "who approved this leave", "was this approved in bamboohr or the portal",
            "approver information unavailable", "decisions cannot be submitted",
            "leave request drawer on my phone", "who last changed the leave status",
            "why is the sync blocked by synthetic data",
            "where are my leave notifications", "what does 3 new mean", "what does 5 pending mean",
            "clear the leave badge", "new leave request awaiting approval email", "stop leave emails",
        ),
        questions=(
            "How do I approve a team member's leave?",
            "How do I reject a leave request?",
            "What does Confirmation pending mean?",
        ),
        intents=("how_to", "explain"),
        related=("leave-balances",),
        introduced_in="2.28.0",
        workflow=True,
        order=25,
        blocks=(
            Block("steps", "steps", "Approve or reject a request", steps=(
                "Open Leave and choose the Leave Approvals tab.",
                "Find the request. Pending requests are shown first, earliest leave first.",
                "Select Review to open the request details. On a phone the details fill the screen.",
                "Optionally add a Note to BambooHR. BambooHR stores it with the decision.",
                "Select Approve or Reject, then Yes, approve or Yes, reject to confirm.",
            )),
            Block("filters", "controls", "Finding a request", controls=(
                Control("Pending, Approved and Rejected", "Counts that also filter the list by status.",
                        changes_data="No."),
                Control("Search team member", "Finds requests by the team member's name.", changes_data="No."),
                Control("Status", "Shows Pending, Approved, Rejected, Cancelled or All requests.",
                        changes_data="No."),
                Control("Leave type", "Shows one leave type, or All types.", changes_data="No."),
                Control("From and To", "Shows leave that overlaps these dates.", changes_data="No."),
                Control("Client", "Shows one client's requests, or All clients.",
                        when="Only when you can approve leave for more than one client.", changes_data="No."),
            )),
            Block("controls", "controls", "Buttons", controls=(
                Control(
                    "Review", "Opens a request so you can check the details and decide.",
                    who="People who can approve the team member's leave. Others see View instead.",
                    changes_data="No.",
                ),
                Control(
                    "Approve", "Approves the leave request in BambooHR.",
                    who="Client Users and Client Managers, including Client Managers set up from BambooHR, for "
                        "team members they look after, and the Portal Super Administrator.",
                    optional="A note of up to 500 characters.",
                    confirmation="You must confirm before anything is sent.",
                    changes_data="Yes. The request becomes Approved in BambooHR.",
                    integration="Sent to BambooHR once, as a final decision.",
                    reversible="Not from the portal.",
                    restrictions="Back of House team members' requests cannot be decided in the portal.",
                    success="The status changes to Approved.",
                    failure="A message explains what happened. Nothing is sent twice.",
                ),
                Control(
                    "Reject", "Rejects the leave request in BambooHR.",
                    who="The same people who can approve.",
                    optional="A note of up to 500 characters.",
                    confirmation="You must confirm before anything is sent.",
                    changes_data="Yes. The request becomes Rejected in BambooHR.",
                    integration="Sent to BambooHR once, as a final decision.",
                    reversible="Not from the portal.",
                    success="The status changes to Rejected.",
                ),
                Control(
                    "Check status", "Asks BambooHR whether an unconfirmed decision was recorded.",
                    when="Only when the status is Confirmation pending.",
                    changes_data="No. It reads BambooHR and does not send the decision again.",
                ),
                Control("Refresh", "Loads the list again.", changes_data="No."),
                Control(
                    "View", "Opens the request details without deciding: team member, request, decision "
                    "and activity.", who="Anyone who can see the request but cannot decide it now.",
                    changes_data="No.",
                ),
                Control(
                    "Close", "Closes the request details. Escape also closes them, except while a decision is "
                    "being sent.", changes_data="No.",
                ),
                Control(
                    "Load synthetic test data", "Adds example requests marked [Synthetic] for testing.",
                    who="Portal Administrators and Portal Super Administrators.",
                    when="Only in test environments where synthetic data is turned on. "
                         "Never in UAT or Production.",
                    changes_data="Yes, in this environment only. Nothing is sent to BambooHR.",
                ),
                Control(
                    "Remove synthetic test data",
                    "Deletes every [Synthetic] example request, team member and client.",
                    who="Portal Administrators and Portal Super Administrators.",
                    when="Only in test environments where synthetic data is turned on.",
                    confirmation="You must confirm first.",
                    changes_data="Yes, removes the synthetic data. Real requests are not touched. Running it "
                                 "again is safe.",
                    restrictions="While synthetic data exists, a live BambooHR synchronization (scheduled or "
                                 "manual) will not start. Remove the synthetic data first. Dry runs still work.",
                ),
                Control("Approval Source / By", "Shows where a decision was made (Customer Portal, or Approval "
                        "source unverified when it was only observed via the BambooHR sync) and who made it, when "
                        "that is known.",
                        when="Only for approved and rejected requests.", changes_data="No."),
                Control("Team Member Leave Approval card", "On the Dashboard, shows how many requests are "
                        "waiting for you and opens the Leave Approvals tab.", changes_data="No."),
            )),
            Block("notifications", "controls", "Badges, notifications and emails", controls=(
                Control(
                    "Pending badge", "The number on Leave in the menu and on the Leave Approvals tab, for "
                    "example 5 pending: every request still waiting for a decision you can make.",
                    who="People who can approve leave. Hidden when nothing is waiting.",
                    changes_data="No. Opening or reading a request does not clear it; it goes down only when a "
                                 "request is approved, rejected or cancelled, here or in BambooHR.",
                ),
                Control(
                    "Leave approval notifications", "The bell at the top of the page. Its number, also shown "
                    "on the Leave Approvals tab as, for example, 3 new, counts new requests you have not "
                    "opened yet. Select it to see each request's team member, client, leave type, dates, "
                    "duration, when it arrived and its current status.",
                    who="People who can approve leave. Each list only contains requests you can decide now.",
                    changes_data="No. Opening a request marks its notification as read on every device. It "
                                 "never approves, rejects or changes the request.",
                    success="When someone else decides the request, or it is cancelled or decided in BambooHR, "
                            "the notification shows that status and is no longer marked New. A changed request "
                            "gets one new notification.",
                ),
                Control(
                    "Mark all as read", "Marks every leave approval notification as read.",
                    when="Only when you have new notifications.",
                    changes_data="Only your own read state. Leave requests are not changed.",
                ),
                Control(
                    "New Leave Request Awaiting Approval email", "An email with the team member, client, leave "
                    "type, dates and duration, and a Review Leave Request button that opens the request after "
                    "you sign in.",
                    who="Client Users and Client Managers who can decide the request, once per request. The "
                        "Portal Super Administrator and Portal Administrators are not emailed.",
                    restrictions="Only when approval emails are turned on and decisions can be sent to BambooHR "
                                 "in that environment. Requests that already existed when emails were turned on "
                                 "are not emailed. Notes and comments are never included.",
                    changes_data="No.",
                ),
            )),
            Block("who", "statuses", "Who can approve", entries=(
                Entry("Client User", "Front of House team members currently assigned to your client."),
                Entry("Client Manager", "Your client's Front of House team members, or only your team if you "
                      "manage a team."),
                Entry("Client Manager set up from BambooHR", "The team members BambooHR lists you as Client "
                      "Manager for. This works without a separate portal relationship."),
                Entry("Portal Super Administrator", "Front of House team members for every client."),
                Entry("Portal Administrator", "Cannot approve or reject. Leave balances and requests stay "
                      "read-only on the Leave page, and there is no Leave Approvals tab."),
                Entry("Back of House team members", "Their requests never appear here and cannot be decided "
                      "in the portal by anyone. Use BambooHR."),
            )),
            Block("statuses", "statuses", "What each status means", entries=(
                Entry("Pending approval", "Waiting for a decision."),
                Entry("Processing", "Your decision is being sent to BambooHR."),
                Entry("Approved", "Approved, in the portal or in BambooHR."),
                Entry("Rejected", "Rejected, in the portal or in BambooHR."),
                Entry("Cancelled", "The request was cancelled or replaced in BambooHR."),
                Entry("Confirmation pending", "The decision was sent but BambooHR has not confirmed it yet. "
                      "Do not submit it again. Use Check status. The portal waits for several checks over at "
                      "least 30 minutes, including a later synchronization, before it lets anyone try again."),
                Entry("Submission failed", "BambooHR did not accept the decision. Nothing changed, and you "
                      "can try again."),
            )),
            Block("drawer", "steps", "Request details", steps=(
                "The top shows the team member's photo or initials, name, client, status and, for test "
                "data, Synthetic test.",
                "Request shows the leave type and amount, then the start, end and submitted dates and the client.",
                "Decision appears for approved and rejected requests: the decision, approval source, who "
                "decided (only when recorded and you may see it), decision time, comment and BambooHR "
                "confirmation.",
                "Activity lists what happened, in order, with the time and where it came from.",
                "For a pending request you can decide, the comment box and Approve and Reject stay at the "
                "bottom of the details.",
            )),
            Block("source", "statuses", "Approval source and approver", entries=(
                Entry("Customer Portal", "Decided in the portal. The approver's name, role, time and comment "
                      "were recorded when they decided, and do not change if their details change later."),
                Entry("Observed via BambooHR sync — approval source unverified", "The portal learnt the decision "
                      "from the BambooHR synchronization and has no proof of where or by whom it was made. It "
                      "shows Approver information unavailable instead of guessing. It does not mean the "
                      "decision was made in BambooHR."),
                Entry("Last status change in BambooHR by", "Shown separately, to the Portal Super Administrator "
                      "only. It is the person BambooHR says last changed the status, which is not necessarily "
                      "the approver, so it never appears as Approved by."),
                Entry("Not a verified snapshot", "For some older portal decisions the approver's name was "
                      "filled in later from the current user record. The name is shown with this warning."),
                Entry("Activity", "The request details list what happened in order: submitted, synced into "
                      "the portal, decided, confirmed by BambooHR and later changes. Each entry shows its time "
                      "and source. System observations are marked system. Anything not recorded is marked "
                      "as unavailable."),
                Entry("Email addresses", "Only administrators see an approver's email address. Customers see "
                      "the name of a portal approver for their own client."),
            )),
            Block("writeback", "note", "When decisions cannot be submitted", paragraphs=(
                "If the page says BambooHR write-back is disabled in this environment, Approve and Reject are "
                "turned off and nothing can be sent to BambooHR. You can still view requests and their history.",
                "In test environments only, an administrator may add example requests marked [Synthetic] and "
                "Synthetic test - BambooHR not changed. Deciding them changes nothing in BambooHR.",
                "Synthetic requests are never counted in the Pending, Approved and Rejected counts, the Leave "
                "badge, the Dashboard, balances, analytics or the export. Their own counts are shown "
                "separately, marked Synthetic test. They never send emails.",
            )),
            Block("notes", "note", "Good to know", paragraphs=(
                "Approving in BambooHR still works as before. The portal is an optional extra way to decide, and "
                "a decision made in either place is final in BambooHR.",
                "Approved and Rejected counts cover the last 90 days.",
                "When a new request needs your decision, you see it under Leave approval notifications and may "
                "also get an email with a Review Leave Request button that opens the request.",
                "While viewing as another user, the tab is hidden and no decisions can be made. Leave approval "
                "notifications show that person's list marked Preview - read only; you cannot mark them as read. "
                "View-As is read-only.",
                "The team member sees a short note in BambooHR, for example: Approved in the Customer Portal by "
                "your name (your client), your comment, and a reference such as Ref CP-0F1E2D3C4B5A.",
                "The Leave page tells you whether you can act. Approvers see that they can approve or reject "
                "in Leave Approvals. Everyone else sees Read-only.",
            )),
            Block("faq", "faq", "Common questions", entries=(
                Entry("Why can't I see the Leave Approvals tab?",
                      "It appears only for people who can approve leave, when the feature is turned on."),
                Entry("Why does it say the request has already been handled?",
                      "Someone decided it in BambooHR or the portal first. The list shows its current status."),
                Entry("Why does it say the request has changed?",
                      "The request was edited in BambooHR after you opened it. Review it again before deciding."),
                Entry("What does approval source unverified mean?",
                      "BambooHR shows the final decision, but the portal cannot prove who made it or where. It "
                      "may have been made directly in BambooHR, or a portal decision could not be confirmed."),
                Entry("Can I use this on my phone?",
                      "Yes. On a narrow screen the requests are shown as cards and the details fill the screen, "
                      "with Approve and Reject at the bottom."),
                Entry("Why do I get Not found for a request?",
                      "You cannot decide it. It may belong to another client, to a Back of House team member, "
                      "or to someone you no longer look after."),
            )),
        ),
    ),
    Article(
        id="calendar",
        title="Using the Calendar",
        summary="View public holidays by month and download them.",
        category="calendar",
        answer=(
            "Calendar shows public holidays by month. It does not show team members' leave; use the Leave "
            "page for that."
        ),
        feature_ids=("calendar",),
        keywords=("public holiday", "holidays", "ics", "download calendar", "calendar entries"),
        synonyms=(
            "bank holiday", "holiday dates", "which days are public holidays", "poya days",
            "add holidays to outlook", "ics file", "next bank holiday", "upcoming holidays",
            "change the calendar month", "national holidays",
        ),
        questions=("How do I see public holidays?", "Does the calendar show team leave?",
                   "How do I download the holiday calendar?"),
        related=("leave-balances",),
        order=10,
        blocks=(
            Block("steps", "steps", "View public holidays", steps=(
                "Open Calendar.",
                "Use Prev and Next to change month, or Today to return to the current month.",
                "Select a holiday to find it in both the calendar and the list.",
            )),
            Block("calendar-figure", "figure", "See it on screen", figure_id="calendar"),
            Block("controls", "controls", "Buttons", controls=(
                Control("Refresh", "Loads the holidays again.", changes_data="No.",
                        failure="A message appears if the holidays cannot be loaded."),
                Control("Download ICS", "Downloads a file of holidays for use in another calendar app.",
                        changes_data="No. Later changes in the portal do not update a downloaded file."),
            )),
            Block("leave", "note", "Looking for team leave?", paragraphs=(
                "The Calendar shows public holidays only. Use the Leave page for leave requests.",
            )),
            Block("troubleshooting", "troubleshooting", "If no holidays appear", entries=(
                Entry("Public holiday calendar is not configured",
                      "Holidays are not set up in this environment, so there is nothing to show."),
            )),
        ),
    ),
    Article(
        id="brochures",
        title="View brochures, documents and links",
        summary="Open or download PDFs, or follow external links shared with your organisation.",
        category="client-services",
        answer=(
            "Open Client Services, choose Brochures & Documents. "
            "PDFs have View and Download buttons; external links have an Open Link button."
        ),
        feature_ids=("brochures",),
        applies=_BROCHURES,
        keywords=(
            "brochure", "download a document", "client documents", "company documents",
            "external link", "open link", "all clients", "shared resource",
            "audience filter", "super administrator documents",
        ),
        synonyms=(
            "open a company document", "read a brochure", "find a document", "shared documents",
            "save a pdf", "documents from dijital team", "view a shared file", "company brochures",
            "information documents", "open an external link", "resource for all users",
            "documents for every client", "filter documents by client",
        ),
        questions=(
            "How do I download a document?",
            "Where are my company documents?",
            "How do I find brochures?",
            "How do I open an external link in Brochures?",
        ),
        popular=True,
        order=20,
        introduced_in="2.16.0",
        blocks=(
            Block("steps", "steps", "Open a document or link", steps=(
                "Open Client Services and choose Brochures & Documents.",
                "If you can see more than one client, choose one from the Client list or keep All clients.",
                "For a PDF, select View to open it or Download to save it.",
                "For an external link, select Open Link — it opens in a new tab.",
            )),
            Block("brochures-figure", "figure", "See it on screen", figure_id="brochures"),
            Block(
                "super-administrator", "note", "Viewing as a Portal Super Administrator",
                paragraphs=(
                    "A Portal Super Administrator has no client of their own, so Brochures & Documents shows the "
                    "documents for every active client, plus those shared with All Clients.",
                    "Use the Client list to show one client's documents, and the Audience list to show only "
                    "Client-specific documents or only those for All users. Nothing is chosen for you, and the "
                    "filters do not give you or anyone else a client relationship.",
                    "During View-As you see exactly what the person you are viewing as sees, and you cannot "
                    "change anything.",
                ),
                applies=_BROCHURES_SUPER,
            ),
            Block("access", "note", "What you can see", paragraphs=(
                "Documents shared with All Clients are visible to all portal users. "
                "Client-specific documents are shown only for the client organisations you are eligible to view.",
            )),
            Block("troubleshooting", "troubleshooting", "If a document is missing or won't open", entries=(
                Entry("No documents have been shared yet",
                      "Nothing is currently shared with the clients you can view."),
                Entry("This document is no longer available",
                      "It may have been removed, or your access may have changed. Refresh the page."),
            )),
        ),
    ),
    Article(
        id="merchandise-request",
        title="Submit a merchandise request",
        summary="Request branded merchandise, vouchers, hampers, wellness packs or a custom item.",
        category="merchandise",
        answer=(
            "Open Client Services, choose Merchandise Requests, then pick an item type, complete the form and "
            "select Submit request."
        ),
        feature_ids=("merchandise",),
        applies=_MERCH,
        keywords=(
            "order merchandise", "custom request", "branded merchandise", "quantity",
            "choose the client", "super administrator merchandise",
        ),
        synonyms=(
            "order a t-shirt", "buy a gift voucher", "request a gift hamper", "order branded clothing",
            "buy company shirts", "order hoodies", "request a t-shirt", "order a mug",
            "choose size and colour", "get branded items", "new merchandise order",
            "make a merchandise request", "place an order", "request branded products",
            "order merchandise for a client", "which client is this request for",
        ),
        questions=("How do I order merchandise?", "How do I request a gift hamper?",
                   "How do I buy a gift voucher?"),
        related=("merchandise-artwork", "merchandise-track"),
        popular=True,
        order=10,
        introduced_in="2.17.0",
        blocks=(
            Block("steps", "steps", "Send a request", steps=(
                "Open Client Services and choose Merchandise Requests.",
                "On New Request, choose the client if you are asked to.",
                "Choose an item type. For branded merchandise, also choose a product and an available option.",
                "Enter the quantity and any details the form asks for.",
                "Check the details, then select Submit request.",
                "Keep the reference shown in the confirmation.",
            )),
            Block(
                "super-administrator", "note", "Requesting as a Portal Super Administrator",
                paragraphs=(
                    "A Portal Super Administrator has no client of their own, so the form asks which client each "
                    "request is for. The Client list shows every active customer client, and no client is chosen "
                    "for you.",
                    "The request is recorded against the client you choose and under your own name. It follows "
                    "the same item, artwork, ticket and notification rules as any other request.",
                ),
                applies=_MERCH_SUPER,
            ),
            Block("merchandise-request-figure", "figure", "See it on screen", figure_id="merchandise-request"),
            Block("merchandise-products-figure", "figure", "See it on screen", figure_id="merchandise-products"),
            Block("controls", "controls", "Fields to know", controls=(
                Control("Client", "The client the request is for.",
                        when="Shown when you can request for more than one client, and always for a Portal "
                             "Super Administrator.",
                        required="Yes. A Portal Super Administrator must choose one; it is never pre-selected.",
                        restrictions="Only active customer clients you may request for are listed. The server "
                                     "checks the choice again when you submit."),
                Control("Quantity", "How many you need.", required="A whole number from 1 to 1,000."),
                Control("Value (AUD)", "The voucher or gift value, when the item type offers it.",
                        optional="From 0.01 to 100,000, with up to two decimal places."),
                Control("Message", "Text to include with the gift, when the item type offers it.",
                        optional="Up to 500 characters."),
                Control("Delivery date", "When you would like it, when the item type offers it.",
                        optional="Cannot be in the past.",
                        restrictions="A requested date, not a delivery guarantee."),
                Control("Custom item name and Request description",
                        "Describe what you need when you choose Other / Custom Request.",
                        required="A name of at least 2 characters and a description of at least 10."),
                Control("Submit request", "Sends the request.", when="After checking the details.",
                        confirmation="There is no second confirmation step.",
                        changes_data="Yes. It records a request for the selected client.",
                        integration="Where ticketing is on, it also creates a ticket for Dijital Team.",
                        restrictions="Unavailable while viewing the portal as another person.",
                        success="You see an outcome message with a reference.",
                        failure="A message explains the problem. If Try again appears, it retries the same "
                                "request without creating a duplicate."),
            )),
            Block("outcomes", "statuses", "After you submit", entries=(
                Entry("Request received", "The request was submitted."),
                Entry("Request recorded", "The request was saved, but no ticket was created."),
                Entry("We're confirming your request",
                      "The result is not confirmed yet. Select Check status; it will not send a duplicate."),
            )),
            Block("troubleshooting", "troubleshooting", "If you can't submit", entries=(
                Entry("The product is unavailable",
                      "Choose another product, or use Other / Custom Request."),
                Entry("Merchandise Requests is not available for your account",
                      "Requests can be made by Client Users and Client Managers of an eligible client, and by "
                      "Portal Super Administrators for a client they choose. A Portal Administrator manages "
                      "requests in Management instead."),
            )),
            Block(
                "buttons", "statuses", "Buttons",
                entries=(
                    Entry("Remove", "Removes the selected artwork before you submit the request."),
                    Entry(
                        "Submit another request",
                        "Starts a new form after the first request has been recorded.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="merchandise-artwork",
        title="Add a logo or artwork to a request",
        summary="Attach a PNG, JPEG or PDF to a branded merchandise request.",
        category="merchandise",
        answer=(
            "Choose Branded Merchandise and an available product, then use Branding artwork to attach a PNG, "
            "JPEG or PDF."
        ),
        feature_ids=("merchandise",),
        applies=_MERCH,
        keywords=("artwork", "logo", "upload logo", "upload artwork", "branding"),
        synonyms=(
            "attach a design", "attach a logo", "upload a design file", "artwork file size",
            "print our logo on merchandise", "supported artwork files", "add branding", "replace artwork",
            "logo upload",
            "logo on branded merchandise",
            "put our logo on products",
        ),
        questions=("How do I upload a logo?", "Which artwork files can I upload?", "Who can see my artwork?"),
        related=("merchandise-request",),
        order=20,
        blocks=(
            Block("steps", "steps", "Attach artwork", steps=(
                "Start a merchandise request, choose the client and choose Branded Merchandise.",
                "Choose an available product.",
                "Under Branding artwork, choose your file and wait for the upload to finish.",
                "Complete the request and select Submit request.",
            )),
            Block("limits", "note", "File rules", paragraphs=(
                "Artwork is optional. Use a PNG, JPEG or PDF within the size limit shown on the form.",
                "To use a different file before submitting, select Remove and upload the new one.",
                "The form explains that only Dijital Team can see the uploaded file.",
            )),
        ),
    ),
    Article(
        id="merchandise-track",
        title="Track a merchandise request",
        summary="Find a request in My Requests and understand its progress.",
        category="merchandise",
        answer="Open Merchandise Requests and choose My Requests to see your requests and their progress.",
        feature_ids=("my-requests",),
        applies=_MERCH,
        keywords=("request status", "track request", "my orders", "waiting on you", "request reference"),
        synonyms=(
            "where is my order", "order status", "check my request status", "has my order shipped",
            "check my order", "status of my request", "what does processing mean",
            "find my request reference", "order progress", "when will my order arrive", "see my past orders",
            "completed orders",
        ),
        questions=("How do I track my merchandise request?", "Where are my orders?",
                   "What does Waiting on You mean?"),
        intents=("how_to", "explain"),
        related=("merchandise-request",),
        popular=True,
        order=30,
        introduced_in="2.25.0",
        blocks=(
            Block("steps", "steps", "Find a request", steps=(
                "Open Client Services and choose Merchandise Requests.",
                "Select My Requests.",
                "Find the request by its reference, then open its details.",
            )),
            Block("merchandise-track-figure", "figure", "See it on screen", figure_id="merchandise-track"),
            Block("statuses", "statuses", "Progress labels", entries=(
                Entry("Processing", "No fulfilment stage is available yet."),
                Entry("Received", "The request is at the first fulfilment stage."),
                Entry("In Progress", "The request is at the In Progress stage."),
                Entry("Waiting on You", "The request is at the Waiting on Client stage."),
                Entry("Ordered", "The request is at the Ordered stage."),
                Entry("Completed", "The request is at the Completed stage."),
            )),
            Block("links", "note", "Links in emails", paragraphs=(
                "A request link in an email opens My Requests at that request. You still need to sign in and "
                "have access to it.",
            )),
            Block(
                "buttons", "statuses", "Buttons",
                entries=(
                    Entry("View details", "Shows the request, its status and the information you gave."),
                    Entry("View in My Requests", "Opens your requests after you submit one."),
                ),
            ),
            Block(
                "merchandise-track-details-figure", "figure", "See it on screen",
                figure_id="merchandise-track-details",
            ),
            Block(
                "updates", "statuses", "Progress updates",
                entries=(
                    Entry(
                        "Email updates",
                        "You may receive an email when the stage changes, if updates are turned on. My "
                        "Requests shows the latest saved stage.",
                    ),
                    Entry(
                        "Waiting on You",
                        "Dijital Team needs something from you. Check the request and any messages "
                        "about it, then reply to your Dijital Team contact.",
                    ),
                ),
            ),
        ),
    ),
)
