"""Content, merchandise administration and operations articles, checked against their endpoints."""
from app.help_centre import features as f
from app.help_centre.types import Article, Block, Control, Entry
from app.models import rbac as p
from app.services.content_applicability import Applicability


def _any(*keys: str) -> Applicability:
    return Applicability(any_permissions=keys)


_NO_VIEW_AS = "Not available during View-As."
_DOCS = Applicability(
    any_permissions=(p.PERM_CLIENT_DOCUMENTS_MANAGE,), requires_settings=("client_documents_enabled",)
)
_REQUESTS = Applicability(
    any_permissions=(p.PERM_MERCHANDISE_REQUESTS_VIEW,), requires_settings=("merchandise_requests_enabled",)
)
_SETTINGS = Applicability(
    all_permissions=(p.PERM_MERCHANDISE_REQUESTS_VIEW, p.PERM_MERCHANDISE_REQUESTS_MANAGE),
    requires_settings=("merchandise_requests_enabled",),
)
_CATALOGUE_MANAGE = _any(p.PERM_MERCHANDISE_CATALOGUE_MANAGE)
_HOLDS = Applicability(
    all_permissions=(p.PERM_SECURITY_AUDIT_VIEW,), roles=(p.ROLE_PORTAL_ADMINISTRATOR,)
)

ARTICLES: tuple[Article, ...] = (
    Article(
        id="impersonation",
        title="See the portal as another person (View As)",
        summary="Check what someone can see without changing anything for them.",
        category="management-access",
        answer=(
            "Open Management, Impersonation, choose a person, give a reason and start the session. It is "
            "read-only, and the banner shows whose view you are using."
        ),
        feature_ids=("impersonation",),
        applies=_any(p.PERM_IMPERSONATION_USE),
        keywords=(
            "view as", "impersonation", "read-only", "preview user", "impersonate a user",
            "impersonate someone",
        ),
        synonyms=(
            "view the portal as a customer", "see what a customer sees",
            "preview the portal as someone else", "stop viewing as someone", "act as another user",
            "see a users view", "check a customers view", "exit view as", "log in as another user",
        ),
        questions=("How do I view the portal as another user?", "Can I make changes during View As?",
                   "Can I preview someone who hasn't signed in?"),
        related=("access-lookup",),
        order=60,
        blocks=(
            Block("steps", "steps", "Start and end a session", steps=(
                "Open Management, then Impersonation.",
                "Choose the person and enter a reason.",
                "Start the session and check the name in the banner.",
                "Review what they can see, then end the session from the banner.",
            )),
            Block("impersonation-figure", "figure", "See it on screen", figure_id="impersonation"),
            Block("rules", "note", "What to expect", paragraphs=(
                "Sessions last up to 30 minutes. They are audited and limited to people you are "
                "allowed to preview. You "
                "cannot view as yourself.",
                "Some people can be previewed before they first sign in. A preview shows the access they are "
                "expected to have and does not create an account.",
                "Help and the Portal Assistant also follow the access of the person you are viewing.",
            )),
            Block(
                "fields", "statuses", "Fields and buttons",
                entries=(
                    Entry("Target person", "The person whose view you want to see."),
                    Entry("Reason (mandatory)", "Explains why you are starting the session."),
                    Entry(
                        "Start view-as or Start preview",
                        "Starts the session. Preview is for someone who has not signed in yet.",
                    ),
                    Entry("End view-as or End preview", "Ends the current session."),
                    Entry("Exit current session", "Ends a session that is already running."),
                    Entry("End current session and start new one", "Replaces the current session."),
                    Entry("Exit view or Exit preview", "Ends the session from the banner."),
                ),
            ),
            Block(
                "view-as-banner-figure", "figure", "See it on screen", figure_id="view-as-banner",
            ),
            Block(
                "outcomes", "statuses", "If there is already a session",
                entries=(
                    Entry(
                        "A session is already running",
                        "Continue it, end it, or end it and start the new one.",
                    ),
                    Entry(
                        "The session expires",
                        "The portal returns to your own access. Check the banner before you continue.",
                    ),
                    Entry(
                        "An action is blocked",
                        "View-As is read-only. End the session first, and make only approved changes "
                        "using your own access.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="client-documents-manage",
        title="Manage client documents and links",
        summary="Upload PDFs or add external links for one client or all clients.",
        category="management-content",
        answer=(
            "Open Management, Client Documents. Choose Client Specific to publish for one client, or All Clients "
            "to share with every portal user. Add a PDF or an external HTTPS link, then give it a clear title."
        ),
        feature_ids=("client-documents",),
        applies=_DOCS,
        keywords=("upload document", "upload brochure", "publish document", "replace document",
                  "remove document", "add external link", "all clients document", "audience"),
        synonyms=(
            "edit a client document", "change a document name", "swap a pdf", "delete a client brochure",
            "update a client file", "replace a pdf file", "add a document for a client", "rename a document",
            "take down a client document", "share a document with everyone", "add a link for all clients",
        ),
        questions=("How do I upload a brochure?", "How do I replace a client document?",
                   "How do I publish a document for a client?", "How do I share a document with all clients?",
                   "How do I add an external link?"),
        order=20,
        introduced_in="2.16.0",
        blocks=(
            Block("steps", "steps", "Upload a document", steps=(
                "Open Management, then Client Documents.",
                "Set Audience: choose Client Specific (one client) or All Clients (all portal users). "
                "Check this carefully — it decides who can see the resource.",
                "If Client Specific, choose the client.",
                "Set Content type to Uploaded file, enter a title, and choose a PDF.",
                "Upload it, then check the audience and title in the list.",
            )),
            Block("steps-link", "steps", "Add an external link", steps=(
                "Open Management, then Client Documents.",
                "Set Audience and, if Client Specific, choose the client.",
                "Set Content type to External link.",
                "Enter a title and paste the HTTPS URL.",
                "Save it. Customers will see an Open Link button.",
            )),
            Block("client-documents-figure", "figure", "See it on screen", figure_id="client-documents"),
            Block("controls", "controls", "Change a document", controls=(
                Control("Edit details", "Changes the title, description, audience, or external URL.",
                        changes_data="Yes, audited.",
                        restrictions=f"Switching to Client Specific requires choosing a client. {_NO_VIEW_AS}"),
                Control("Replace file", "Replaces the PDF and keeps the same document entry.",
                        changes_data="Yes, audited.",
                        reversible="No. Keep a copy if you may need the old file.", restrictions=_NO_VIEW_AS),
                Control("Remove", "Removes the document from the portal.", changes_data="Yes, audited.",
                        reversible="No. You would need to upload it again.", restrictions=_NO_VIEW_AS),
            )),
            Block("limits", "note", "File and link rules", paragraphs=(
                "Only valid PDFs within the portal's size limit are accepted for uploaded files. "
                "External links must use HTTPS. Only active external clients can be chosen for "
                "Client Specific resources.",
            )),
            Block(
                "fields", "statuses", "Fields and buttons",
                entries=(
                    Entry("Audience",
                          "Client Specific (one client) or All Clients (all portal users). "
                          "Defaults to Client Specific."),
                    Entry("Content type", "Uploaded file (a PDF) or External link (an HTTPS URL)."),
                    Entry("Client", "The client who can see the resource. Required for Client Specific audience."),
                    Entry("Document name", "The title customers see. Required."),
                    Entry("PDF file", "A PDF of up to 20 MB. Required for uploaded files."),
                    Entry("External URL", "The destination URL for an external link."),
                    Entry("External URL (HTTPS only)", "URL validation note — only HTTPS addresses are accepted."),
                    Entry("Upload document", "Makes the PDF available to eligible users."),
                    Entry("Replace file", "Chooses a new PDF for this document."),
                    Entry("Save", "Saves changes to the name, description, audience, or external URL."),
                ),
            ),
            Block(
                "confirm", "statuses", "Removing and replacing",
                entries=(
                    Entry("Remove", "Asks you to choose Remove or Keep. Check the document and client first."),
                    Entry("Replace file", "Uploads the new file as soon as you choose it, so check it first."),
                ),
            ),
        ),
    ),
    Article(
        id="merchandise-catalogue-manage",
        title="Manage merchandise products",
        summary="Understand product statuses and control what customers can request.",
        category="management-merchandise",
        answer=(
            "Open Management, Merchandise Catalogue. New products start as drafts, and customers see only "
            "published products."
        ),
        feature_ids=("merchandise-catalogue",),
        applies=_any(*f.CATALOGUE),
        keywords=("catalogue", "product status", "publish product", "archive product", "variant", "size guide",
                  "product photo", "product visibility"),
        synonyms=(
            "unpublish an item", "hide a product", "add a new item to the catalogue", "change product sizes",
            "add product photos", "restore an archived product", "edit product colours", "product variants",
            "draft products", "remove a product from sale", "preview a product",
        ),
        questions=("What do the product statuses mean?", "Which products can customers see?",
                   "How do I preview a catalogue product?"),
        intents=("how_to", "explain"),
        related=("merchandise-admin-requests",),
        order=10,
        introduced_in="2.20.0",
        blocks=(
            Block("statuses", "statuses", "Product statuses", entries=(
                Entry("Draft", "Not published yet. Customers cannot see it."),
                Entry("Published", "Customers can see it. An available option is needed to request it."),
                Entry("Unpublished", "Hidden from customers. It can be published again."),
                Entry("Archived", "Hidden and cannot be edited unless it is restored. Past requests are kept."),
            )),
            Block("preview", "note", "Preview a product", paragraphs=(
                "Select Preview to see how the product will look to customers. This does not publish it.",
            )),
            Block("create", "steps", "Create and publish", applies=_CATALOGUE_MANAGE, steps=(
                "Select New product and create a draft.",
                "Add its details, sizes and colours, then select Save details and options.",
                "Set up its variants, then select Save variants.",
                "Add photographs and, if needed, a size guide.",
                "Preview the product, then select Publish. If it isn't ready, the message lists what's missing.",
            )),
            Block(
                "merchandise-catalogue-figure", "figure", "See it on screen", figure_id="merchandise-catalogue",
                applies=_CATALOGUE_MANAGE,
            ),
            Block("rules", "warning", "Before you change a product", applies=_CATALOGUE_MANAGE, paragraphs=(
                "A variant that has been requested cannot be removed, and its size and colour cannot change. "
                "Mark it unavailable, and add a new variant if needed.",
                "A published product must stay requestable. Unpublish it before making changes that would "
                "leave it without a valid option.",
                "Restoring an archived product makes it unpublished, not published.",
            )),
            Block(
                "fields", "statuses", "Fields and buttons",
                applies=_CATALOGUE_MANAGE,
                entries=(
                    Entry("Product name and Product type", "Required for every product."),
                    Entry("Description", "Explains the product to customers."),
                    Entry("Internal reference / SKU", "An optional code for the whole product."),
                    Entry("Display order", "Controls where the product appears in the list."),
                    Entry("Sizes and Colours", "Leave either one empty if the product does not have it."),
                    Entry("Measurements", "All values are in centimetres. Enter only the ones you know."),
                    Entry("Sizing note", "Optional advice to help customers choose a size."),
                    Entry("Create draft", "Saves a new product that customers cannot see."),
                    Entry("Available to request", "Clear this to show the product as currently unavailable."),
                    Entry(
                        "Add colour, Swatch and Swatch colour",
                        "Add a colour and, if needed, a colour sample. The name is always shown.",
                    ),
                    Entry(
                        "Offer",
                        "Makes a size and colour combination a variant. You cannot clear it after that "
                        "variant has been requested.",
                    ),
                    Entry("Available", "Shows whether that variant can be requested now."),
                    Entry("SKU", "An optional product code for that variant."),
                    Entry("Make primary", "Uses a photograph as the main picture."),
                    Entry(
                        "Move earlier or Move later",
                        "Changes the order of photographs. Sizes and colours can also be moved earlier.",
                    ),
                ),
            ),
            Block(
                "merchandise-product-editor-figure", "figure", "See it on screen",
                figure_id="merchandise-product-editor",
                applies=_CATALOGUE_MANAGE,
            ),
            Block(
                "confirm", "statuses", "Limits and confirmations",
                applies=_CATALOGUE_MANAGE,
                entries=(
                    Entry("Photographs", "Up to 12 for each product. Each image can be up to 5 MB by default."),
                    Entry(
                        "Archive",
                        "Asks you to confirm. Customers can no longer see the product, but past "
                        "requests are kept.",
                    ),
                    Entry("Remove a photograph or size guide", "Asks you to confirm."),
                    Entry(
                        "Publish, unpublish or restore",
                        "There is no confirmation, so check the product first.",
                    ),
                    Entry("Leave without saving", "The portal warns you if you have unsaved changes."),
                ),
            ),
        ),
    ),
    Article(
        id="merchandise-admin-requests",
        title="Review merchandise requests",
        summary="Check request details and resolve any that need confirmation.",
        category="management-merchandise",
        answer=(
            "Open Management, Merchandise Requests and select Details on a request. Use the confirmation "
            "actions only when its status is Needs confirmation."
        ),
        feature_ids=("merchandise-admin",),
        applies=_REQUESTS,
        keywords=("needs confirmation", "hubspot ticket", "link a ticket", "fulfilment", "recorded only",
                  "process request", "merchandise administration"),
        synonyms=(
            "admin merchandise list", "customer orders list", "confirm a hubspot ticket",
            "release a request for retry", "hubspot status of a request",
            "see all merchandise requests", "hubspot ticket missing",
        ),
        questions=("How do I review a merchandise request?", "What does Needs confirmation mean?",
                   "How do I link a HubSpot ticket?"),
        intents=("how_to", "explain", "troubleshoot"),
        related=("merchandise-catalogue-manage", "merchandise-settings"),
        order=20,
        blocks=(
            Block("steps", "steps", "Review a request", steps=(
                "Open Management, then Merchandise Requests.",
                "Filter by status if needed, then select Details.",
                "Check the requester, product, artwork, stage history and notification events.",
                "If there is a ticket link, use it to open the ticket in HubSpot.",
            )),
            Block("merchandise-admin-figure", "figure", "See it on screen", figure_id="merchandise-admin"),
            Block("statuses", "statuses", "Submission statuses", entries=(
                Entry("Needs confirmation", "The portal could not confirm whether a ticket was created."),
                Entry("Submitted to HubSpot", "A ticket was recorded for the request."),
                Entry("Recorded only (HubSpot off)", "The request was saved without creating a ticket."),
                Entry("Failed", "Submission did not succeed."),
                Entry("In progress", "Submission has not finished."),
            )),
            Block("setup", "note", "Check HubSpot setup", paragraphs=(
                "Select Check HubSpot setup to check the connection. It does not create or change anything.",
            )),
            Block("confirm", "controls", "Resolve Needs confirmation", controls=(
                Control("Check HubSpot again", "Searches HubSpot for a matching ticket.",
                        changes_data="It can update the portal request. It does not change HubSpot.",
                        integration="Reads HubSpot.",
                        restrictions=f"Needs confirmation requests only. {_NO_VIEW_AS}"),
                Control("Link a ticket", "Saves a ticket you have already found against the request.",
                        when="Only after checking that the ticket belongs to this request.",
                        changes_data="Yes, in the portal.",
                        restrictions=f"Needs confirmation requests only. {_NO_VIEW_AS}"),
                Control("No ticket — allow retry", "Lets the requester try again.",
                        when="Only after confirming in HubSpot that no ticket exists.",
                        changes_data="Yes, in the portal.",
                        restrictions=f"Releasing too early could lead to a duplicate ticket. {_NO_VIEW_AS}"),
            )),
            Block(
                "fields", "statuses", "Fields and buttons",
                entries=(
                    Entry("HubSpot ticket id", "The ID of the ticket you found. Use it when linking a ticket."),
                    Entry(
                        "How did you confirm no ticket exists?",
                        "Explain what you checked before allowing a retry.",
                    ),
                ),
            ),
            Block(
                "check", "statuses", "Which action to use",
                entries=(
                    Entry("Check HubSpot again", "Start here. It searches for a ticket without creating one."),
                    Entry(
                        "Link a ticket",
                        "Use this only if you have found the right ticket and checked that its details "
                        "match.",
                    ),
                    Entry(
                        "No ticket — allow retry",
                        "Use this only if you have searched HubSpot and there is no ticket. Record how "
                        "you checked.",
                    ),
                    Entry("Preview customer form", "Shows the customer form. You cannot submit it from here."),
                ),
            ),
            Block(
                "merchandise-admin-details-figure", "figure", "See it on screen",
                figure_id="merchandise-admin-details",
            ),
        ),
    ),
    Article(
        id="merchandise-settings",
        title="Configure merchandise tickets and notifications",
        summary="Choose the default HubSpot owner and who receives team notifications.",
        category="management-merchandise",
        answer=(
            "Open Management, Merchandise Requests, Settings to choose the default ticket owner and up to 10 "
            "notification recipients."
        ),
        feature_ids=("merchandise-settings",),
        applies=_SETTINGS,
        keywords=("notification recipients", "hubspot owner", "ticket owner", "directory search",
                  "check hubspot setup"),
        synonyms=(
            "who gets merchandise emails", "who is notified about orders", "change the ticket owner",
            "add a notification email", "stop merchandise emails", "remove a notification recipient",
            "who owns hubspot tickets", "merchandise email alerts",
        ),
        questions=("How do I change merchandise notification recipients?",
                   "How do I set the HubSpot ticket owner?", "How do I check the HubSpot setup?"),
        related=("merchandise-admin-requests",),
        order=30,
        introduced_in="2.25.0",
        blocks=(
            Block("steps", "steps", "Update the settings", steps=(
                "Open Management, then Merchandise Requests, then Settings.",
                "Choose the default owner and select Save owner.",
                "Add or remove notification recipients, then select Save recipients.",
                "Check that the saved settings are correct.",
            )),
            Block("merchandise-settings-figure", "figure", "See it on screen", figure_id="merchandise-settings"),
            Block("controls", "controls", "Settings and checks", controls=(
                Control("Save owner", "Saves the default HubSpot ticket owner for this environment.",
                        changes_data="Yes, audited.", reversible="Yes. Choose another owner or clear it.",
                        restrictions=_NO_VIEW_AS),
                Control("Save recipients", "Saves who receives team notifications in this environment.",
                        required="Valid email addresses, with no more than 10 recipients.",
                        changes_data="Yes, audited.", notifies="Saving does not send a notification.",
                        restrictions=_NO_VIEW_AS),
                Control("Check HubSpot setup", "Checks the account, pipeline, stage, owner and reference field.",
                        changes_data="No.", integration="Reads HubSpot only."),
            )),
            Block(
                "fields", "statuses", "Fields and buttons",
                entries=(
                    Entry("Search directory", "Finds a person, or a group for notifications."),
                    Entry(
                        "Enter manually and Add",
                        "Adds another email address to the list. Select Save recipients to save it.",
                    ),
                    Entry("Remove", "Takes an address off the list. Select Save recipients to save the change."),
                    Entry("Clear owner", "Removes the default owner. New tickets will not have an owner."),
                ),
            ),
            Block(
                "result", "statuses", "What these settings affect",
                entries=(
                    Entry("Default owner", "Used for new tickets only."),
                    Entry(
                        "Team notifications",
                        "Used for new requests. If delivery is turned off, no email is sent.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="data-synchronization",
        title="Review BambooHR synchronization",
        summary="See the automatic sync schedule, the next refresh and recent runs, and understand their results.",
        category="management-operations",
        answer="Open Management, Data Synchronization. The compact overview at the top shows the refresh "
               "frequency, the last successful refresh and a countdown to the next refresh, with the current "
               "status shown once. Select Diagnostics for the last attempted, dry and failed runs. The run "
               "history below lists every run.",
        feature_ids=("data-sync",),
        applies=_any(*f.SYNC),
        keywords=(
            "bamboohr sync", "synchronization failed", "run sync now", "dry run", "sync history", "run sync",
            "run a sync", "sync schedule", "next sync", "next refresh", "last successful refresh",
            "sync delayed", "sync countdown", "refresh frequency", "sync diagnostics", "sync error summary",
        ),
        synonyms=(
            "import bamboohr data", "update employee data now", "sync without saving", "see the last sync",
            "when did the last sync run", "start a sync", "trigger a sync", "preview sync changes",
            "refresh employee data", "when is the next sync", "how often does bamboohr sync",
            "is the automatic sync paused", "is a sync running right now", "when was data last updated",
        ),
        questions=("How do I check whether a sync worked?", "Why did the synchronization fail?",
                   "Where is the sync history?", "When will the next BambooHR sync run?"),
        intents=("how_to", "troubleshoot"),
        related=("audit-log",),
        order=10,
        blocks=(
            Block(
                "overview", "statuses", "Synchronisation overview",
                entries=(
                    Entry(
                        "Refresh frequency",
                        "How often the automatic sync runs, for example every 30 minutes or every 6 hours, at "
                        "fixed UTC times. It shows Paused and Automatic synchronisation paused when the schedule "
                        "is off. A manual run never moves the schedule.",
                    ),
                    Entry(
                        "Last successful refresh",
                        "The time of the latest live run that succeeded, in your local time with UTC "
                        "alongside. A dry run never counts, because it does not change data.",
                    ),
                    Entry(
                        "Next refresh",
                        "A live countdown to the next automatic run, with its local and UTC time and a thin bar "
                        "showing how far through the current cycle it is. It shows Next refresh: Not scheduled "
                        "when the schedule is off.",
                    ),
                    Entry(
                        "Status",
                        "The current state, shown once: On schedule, Running now, Last run failed, Delayed, "
                        "Paused or Not configured. An earlier failure followed by successful runs does not make "
                        "the status unhealthy.",
                    ),
                    Entry(
                        "Last run, Last run duration, Current activity and Health",
                        "The outcome, mode and source of the latest finished run, how long it took, whether a "
                        "sync is running now (Running or Idle), and the overall health.",
                    ),
                    Entry(
                        "Diagnostics",
                        "Select Diagnostics to show the last attempted run, the last dry run, the last failed "
                        "run and the configured schedule. It opens by itself only while a run is failing or "
                        "delayed. An earlier failure that later runs resolved is marked as historical.",
                    ),
                    Entry(
                        "Error messages",
                        "Errors are shown as a short summary, for example Database constraint conflict while "
                        "saving employee data. Technical details such as database names and SQL are never "
                        "shown. People who can run a sync can open Technical detail (redacted) on a failed run in "
                        "the run history.",
                    ),
                    Entry(
                        "Delayed",
                        "An automatic run was due more than 15 minutes ago and has not started. Check the run "
                        "history; if it continues, ask the people who look after the portal to check the "
                        "server.",
                    ),
                    Entry(
                        "Schedule unavailable",
                        "The overview could not be loaded. The run history below still works. Try again later.",
                    ),
                ),
            ),
            Block("steps", "steps", "Check a run", steps=(
                "Open Management, then Data Synchronization.",
                "Find the run in the history and check its status and mode.",
                "Review its results and any error message.",
            )),
            Block("run", "controls", "Run a synchronization", applies=_any(p.PERM_SYNC_RUN), controls=(
                Control("Run sync now", "Starts a BambooHR synchronization.",
                        when="When you need to investigate a problem, or updated data is needed sooner.",
                        confirmation="Yes. Check whether it is a dry run or a live run.",
                        changes_data="A live run can update portal data and access derived from BambooHR. A "
                                     "dry run does not apply data changes.",
                        integration="Reads BambooHR. It does not write to BambooHR.",
                        reversible="There is no undo for a live run.",
                        restrictions="Only one can run at a time. Live runs must be turned on for this "
                                     f"environment. {_NO_VIEW_AS}",
                        failure="If one is already running, wait for it to finish before trying again."),
            )),
            Block(
                "data-sync-figure", "figure", "See it on screen", figure_id="data-sync",
                applies=_any(p.PERM_SYNC_RUN),
            ),
            Block(
                "fields", "statuses", "Run options",
                applies=_any(p.PERM_SYNC_RUN),
                entries=(
                    Entry(
                        "Dry run (no writes)",
                        "Shows what would change without saving it. Clear it only for an approved live "
                        "run.",
                    ),
                ),
            ),
            Block(
                "values", "statuses", "Run details",
                entries=(
                    Entry("Status", "Success, Failed or Running."),
                    Entry("Mode", "Live can update portal data. Dry run does not."),
                    Entry(
                        "Source",
                        "Scheduled runs start automatically at the times shown under Automatic schedule. "
                        "Manual runs are started by a person.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="data-explorer",
        title="Use Data Explorer safely",
        summary="Read portal data when investigating a problem.",
        category="management-operations",
        answer="Open Management, Data Explorer and choose a table. You can view data here but not change it.",
        feature_ids=("data-explorer",),
        applies=_any(p.PERM_DATA_EXPLORER_VIEW),
        keywords=(
            "data explorer", "portal tables", "diagnostic data", "browse tables", "table rows",
        ),
        synonyms=(
            "view database records", "look at database tables", "see raw data", "search database rows",
            "read only data", "inspect stored records", "view stored data",
        ),
        questions=("How do I use Data Explorer?", "Can I edit data in Data Explorer?",
                   "What is Data Explorer for?"),
        order=20,
        blocks=(
            Block("steps", "steps", "View a table", steps=(
                "Open Management, then Data Explorer.",
                "Choose the table you need.",
                "Search or move between pages to find the relevant record.",
            )),
            Block("data-explorer-figure", "figure", "See it on screen", figure_id="data-explorer"),
            Block("privacy", "warning", "Protect personal information", paragraphs=(
                "Only view the data you need, and do not copy or share it unnecessarily. Use of Data "
                "Explorer can be audited.",
            )),
            Block(
                "fields", "statuses", "Fields",
                entries=(
                    Entry("Table", "Chooses the data to view."),
                    Entry("Search", "Finds rows in that table."),
                ),
            ),
            Block(
                "tables", "statuses", "Tables you can view",
                entries=(
                    Entry("People and clients", "Employees, Clients, Client Managers and Portal Users."),
                    Entry(
                        "Client links",
                        "Employee and client assignments, the managers linked to them, and user and "
                        "client assignments.",
                    ),
                    Entry("Teams", "Managers and their team members."),
                    Entry("Leave", "Leave types, balances and requests."),
                    Entry("Columns marked diagnostic", "Technical IDs used to investigate problems."),
                ),
            ),
        ),
    ),
    Article(
        id="audit-log",
        title="Investigate activity in the Audit Log",
        summary="Find recorded activity, such as who made a change and when.",
        category="management-operations",
        answer=(
            "Open Management, Audit Log and filter the events. Your permissions decide which types of event "
            "you can see."
        ),
        feature_ids=("audit-log",),
        applies=_any(*f.AUDIT),
        keywords=("audit log", "audit event", "who changed", "activity history"),
        synonyms=(
            "see recent admin actions", "activity log", "security events", "see user activity",
            "filter events by date", "sign in history", "log of changes", "check what an administrator did",
            "search recorded activity", "audit trail",
        ),
        questions=("How do I find out who changed something?", "How do I search the Audit Log?",
                   "Why can't I see an audit event?"),
        intents=("how_to", "troubleshoot"),
        order=30,
        blocks=(
            Block("steps", "steps", "Find an event", steps=(
                "Open Management, then Audit Log.",
                "Choose an activity category.",
                "Use the filters to narrow the results.",
                "Open the event and check the person, time and details.",
            )),
            Block("audit-log-figure", "figure", "See it on screen", figure_id="audit-log"),
            Block("limits", "note", "If you can't find an event", paragraphs=(
                "Clear the filters and check the dates. Some people can see operational events only, so a "
                "missing event does not prove that nothing happened.",
            )),
            Block(
                "categories", "statuses", "Activity categories",
                entries=(
                    Entry("Sessions & sign-in", "Sign-in and session activity."),
                    Entry(
                        "Users & Access",
                        "Role, relationship, preassignment, impersonation, derived access, account and "
                        "Data Explorer activity.",
                    ),
                    Entry("Sync & Operations", "Synchronization and other system activity."),
                    Entry("Dashboard Content", "Changes to announcements and news."),
                    Entry(
                        "Default dates",
                        "The list starts with the last 12 months. Clear Since to search further back.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="audit-retention",
        title="Review audit retention and legal holds",
        summary="Understand retention and see which audit records are protected.",
        category="management-operations",
        answer="Open Management, Audit Log, Retention & Legal Holds to review the policy and any active holds.",
        feature_ids=("audit-retention",),
        applies=_any(p.PERM_SECURITY_AUDIT_VIEW),
        keywords=("legal hold", "audit retention", "retention policy", "release a hold"),
        synonyms=(
            "how long audit records are kept", "keep records for a legal case", "stop records being deleted",
            "remove a legal hold", "change how long logs are kept", "legal hold reason",
            "audit record storage", "retention period", "preserve audit records",
        ),
        questions=("What is an audit legal hold?", "Where can I see the audit retention policy?",
                   "Which audit records are protected?"),
        intents=("explain", "how_to"),
        related=("audit-log",),
        order=40,
        blocks=(
            Block("steps", "steps", "Review retention", steps=(
                "Open Management, then Audit Log.",
                "Select Retention & Legal Holds.",
                "Review the policy, the projection and any active holds.",
            )),
            Block("meaning", "note", "What these mean", paragraphs=(
                "The projection is read-only. It shows how many records are past their searchable period and "
                "does not delete them.",
                "An active hold protects the records it covers from being removed by the retention process.",
            )),
            Block("holds", "controls", "Manage legal holds", applies=_HOLDS, controls=(
                Control("Place hold", "Protects all audit records, or only those in the scope you choose.",
                        who="Portal Administrators only.",
                        required="A reason and a scope. Unless it covers everything, also enter what to protect.",
                        changes_data="Yes, audited.", reversible="Yes. Release the hold.",
                        restrictions=_NO_VIEW_AS),
                Control("Release", "Ends the protection provided by that hold.",
                        who="Portal Administrators only.",
                        when="Only after the responsible person confirms it is no longer needed.",
                        confirmation="None. The hold is released as soon as you select the button.",
                        changes_data="Yes, audited. Other active holds still apply.",
                        restrictions=f"Records may become eligible for removal. {_NO_VIEW_AS}"),
            )),
            Block(
                "audit-retention-figure", "figure", "See it on screen", figure_id="audit-retention",
                applies=_HOLDS,
            ),
            Block(
                "fields", "statuses", "Fields and buttons",
                applies=_HOLDS,
                entries=(
                    Entry(
                        "Save",
                        "Saves how many days each type of record stays searchable. It does not delete "
                        "records.",
                    ),
                    Entry("Scope value", "The action, actor ID or target ID to protect. Not needed for All."),
                ),
            ),
            Block(
                "classes", "statuses", "Types of record",
                entries=(
                    Entry("Authentication & session", "Sign-in and session records."),
                    Entry("Administrative & access changes", "Changes to users, access and settings."),
                    Entry("Operational", "Synchronization and other system records."),
                    Entry(
                        "Archive status",
                        "The page says whether archiving is active. Changing the searchable period does "
                        "not delete records.",
                    ),
                ),
            ),
        ),
    ),
)
