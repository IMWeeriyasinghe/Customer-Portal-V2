"""Customer-facing articles. Each statement was checked against the component or endpoint it describes."""
from app.help_centre.types import Article, Block, Control, Entry
from app.services.client_services import SERVICE_BROCHURES, SERVICE_MERCHANDISE
from app.services.content_applicability import Applicability

_BROCHURES = Applicability(client_services=(SERVICE_BROCHURES,))
_MERCH = Applicability(client_services=(SERVICE_MERCHANDISE,))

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
                      "No. The portal shows leave information only."),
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
        ),
        synonyms=(
            "open a company document", "read a brochure", "find a document", "shared documents",
            "save a pdf", "documents from dijital team", "view a shared file", "company brochures",
            "information documents", "open an external link", "resource for all users",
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
        ),
        synonyms=(
            "order a t-shirt", "buy a gift voucher", "request a gift hamper", "order branded clothing",
            "buy company shirts", "order hoodies", "request a t-shirt", "order a mug",
            "choose size and colour", "get branded items", "new merchandise order",
            "make a merchandise request", "place an order", "request branded products",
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
            Block("merchandise-request-figure", "figure", "See it on screen", figure_id="merchandise-request"),
            Block("merchandise-products-figure", "figure", "See it on screen", figure_id="merchandise-products"),
            Block("controls", "controls", "Fields to know", controls=(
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
                      "Requests can be made by Client Users and Client Managers of an eligible client."),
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
