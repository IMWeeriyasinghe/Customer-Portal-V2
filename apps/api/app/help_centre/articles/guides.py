"""Getting started, detailed customer guides and troubleshooting. Each statement was checked in the code."""
from app.help_centre.types import Article, Block, Control, Entry
from app.services.client_services import SERVICE_BROCHURES, SERVICE_MERCHANDISE
from app.services.content_applicability import Applicability

_BROCHURES = Applicability(client_services=(SERVICE_BROCHURES,))
_MERCH = Applicability(client_services=(SERVICE_MERCHANDISE,))
_SERVICES = Applicability(client_services=(SERVICE_BROCHURES, SERVICE_MERCHANDISE))

ARTICLES: tuple[Article, ...] = (
    Article(
        id="getting-started",
        title="Get started with the Customer Portal",
        summary="Learn what each part of the portal is for.",
        category="getting-started",
        answer="Start on the Dashboard, then use the main menu to open the areas available to you.",
        feature_ids=("dashboard", "help-centre"),
        keywords=(
            "get started", "first time", "new to the portal", "portal overview", "what is the portal for",
            "purpose of the portal",
        ),
        synonyms=(
            "introduction to the portal", "what can i do here", "new user guide", "beginner guide",
            "where do i begin", "portal basics", "what the website does", "learn the portal",
            "main areas of the portal",
            "parts of the portal",
        ),
        questions=("How do I get started with the portal?", "What is the Customer Portal for?",
                   "I am new here, where do I begin?"),
        intents=("explain", "how_to"),
        related=("navigate-portal", "roles-and-access", "portal-assistant"),
        popular=True,
        order=10,
        tour_ids=(
            "onboarding-portal-admin", "onboarding-diji-cs", "onboarding-client-manager", "onboarding-client-user",
        ),
        introduced_in="2.26.0",
        blocks=(
            Block("areas", "statuses", "Main areas", entries=(
                Entry("Dashboard", "Announcements, news and a summary based on your access."),
                Entry("Assigned Team", "The team members you can see."),
                Entry("Leave", "Leave balances and requests. It is read-only."),
                Entry("Calendar", "Public holidays."),
                Entry("What's New", "Recent improvements to features you can use."),
            )),
            Block("services", "note", "Client Services", applies=_SERVICES, paragraphs=(
                "Client Services has the services available to your organisation.",
            )),
        ),
    ),
    Article(
        id="sign-in",
        title="Sign in to the portal",
        summary="Sign in with your Microsoft account, or as a guest.",
        category="getting-started",
        answer=(
            "Open the portal and sign in with the account you were invited with: your Microsoft account or, if "
            "you are a guest, possibly your Google account."
        ),
        keywords=("sign in", "log in", "microsoft account", "guest sign in"),
        synonyms=(
            "login", "logon", "how to access the portal", "log into my account", "sign in steps",
            "open the portal", "guest account login", "use my work account", "external guest login",
            "enter the portal",
            "sign in for the first time",
            "first sign in",
            "first time signing in",
        ),
        questions=("How do I sign in?", "Which account should I use to log in?",
                   "How does a guest sign in?"),
        related=("sign-in-problems", "roles-and-access"),
        order=20,
        blocks=(
            Block("steps", "steps", "Sign in", steps=(
                "Open the portal link you were given.",
                "Select Sign in with Microsoft. Guests also start here.",
                "Use your Microsoft account. If you were invited as a guest with a Google account, use that.",
                "If you have several accounts, choose the one linked to your portal access.",
            )),
            Block("access", "note", "Signing in and access are separate", paragraphs=(
                "Microsoft Entra ID confirms who you are. Your portal roles and client links decide what you "
                "can see. You can sign in successfully and still not see any team members.",
            )),
            Block(
                "button", "statuses", "Sign-in button",
                entries=(
                    Entry("Sign in with Microsoft", "Opens the Microsoft sign-in page. Guests use it too."),
                    Entry("Passwords", "There is no separate portal password to create or reset."),
                ),
            ),
        ),
    ),
    Article(
        id="roles-and-access",
        title="Understand what you can see",
        summary="Why people see different pages, team members and services.",
        category="getting-started",
        answer=(
            "What you see depends on your roles, the clients you are linked to and your scope, so two people "
            "can see different things."
        ),
        keywords=(
            "roles and access", "why can't i see", "client user", "permissions", "what is a client manager",
            "what can i see",
        ),
        synonyms=(
            "why my view is different", "coworker sees more", "what determines my access",
            "client user versus client manager", "my access level", "who can see what", "types of users",
            "see different information from others", "explain user roles",
            "kinds of users",
            "types of client user",
        ),
        questions=("Why do I see different things from a colleague?", "What decides what I can see?",
                   "What is the difference between a Client User and a Client Manager?"),
        intents=("explain",),
        related=("feature-missing", "missing-team-data"),
        order=30,
        blocks=(
            Block("links", "statuses", "Client links", entries=(
                Entry("Client User", "Can view people across the linked client."),
                Entry("Client Manager, Client-wide", "Can view people across the linked client."),
                Entry("Client Manager, Team-scoped", "Can view the people on their own team."),
                Entry("Diji CS", "Supports the clients they are linked to."),
            )),
            Block("filtered", "note", "Help matches your access", paragraphs=(
                "The Help Centre and Portal Assistant show only guides for features you can use.",
            )),
        ),
    ),
    Article(
        id="navigate-portal",
        title="Find your way around and sign out",
        summary="Use the main menu and your profile menu, on a computer or phone.",
        category="getting-started",
        answer="Use the main menu to open pages. Your profile menu has Help and sign out.",
        keywords=("main menu", "profile menu", "sign out", "navigation", "mobile menu"),
        synonyms=(
            "log out", "logout", "log off", "leave the portal", "signing out", "exit my account",
            "user menu", "hamburger menu", "move between pages", "switch pages",
        ),
        questions=("How do I sign out?", "Where is my profile menu?", "How do I open the menu on my phone?"),
        intents=("how_to", "navigate"),
        related=("getting-started", "product-tours-help"),
        order=40,
        blocks=(
            Block("steps", "steps", "Move around the portal", steps=(
                "Use the main menu to open a page. On a phone, open it with the menu button in the header.",
                "Select your name or initials to open your profile menu.",
                "Choose Help for the User Guide and Guided Tours, or sign out when you finish.",
            )),
            Block(
                "items", "statuses", "Menu items",
                entries=(
                    Entry("User menu", "Your name or initials at the top of the page."),
                    Entry("What's New", "Recent improvements to features you can use."),
                    Entry("Portal logo", "Takes you to the Dashboard."),
                ),
            ),
        ),
    ),
    Article(
        id="portal-assistant",
        title="Use the Portal Assistant",
        summary="Ask how the portal works, and go straight to pages you can use.",
        category="getting-started",
        answer=(
            "Select the Portal Assistant button at the bottom right and ask a question. It answers from this "
            "guide and cannot look up records or make changes."
        ),
        feature_ids=("help-centre",),
        keywords=("portal assistant", "ask a question", "chat", "assistant privacy"),
        synonyms=(
            "chatbot", "is my chat private", "are my questions saved", "chat history stored",
            "what can the assistant answer", "is this ai", "talk to the bot", "clear the conversation",
            "who reads my questions", "minimise the chat",
            "things to ask the assistant",
            "ask the assistant",
        ),
        questions=("How do I use the Portal Assistant?", "Does the assistant save my questions?",
                   "Can the Portal Assistant make changes for me?"),
        intents=("how_to", "explain"),
        related=("product-tours-help",),
        introduced_in="2.26.0",
        order=50,
        blocks=(
            Block("steps", "steps", "Ask a question", steps=(
                "Select the Portal Assistant button at the bottom right.",
                "Choose a suggested question, or type your own and select Send.",
                "Use the links in the answer to open the full guide or the page it describes.",
            )),
            Block(
                "assistant-answer-figure", "figure", "See it on screen", figure_id="assistant-answer",
            ),
            Block("portal-assistant-figure", "figure", "See it on screen", figure_id="portal-assistant"),
            Block("controls", "controls", "Window controls", controls=(
                Control("Clear", "Removes the conversation.", changes_data="No."),
                Control("Minimise", "Hides the window and keeps the conversation until you reload the page.",
                        changes_data="No."),
                Control("Close", "Closes the window and removes the conversation.", changes_data="No."),
            )),
            Block(
                "assistant-mobile-figure", "figure", "See it on screen", figure_id="assistant-mobile",
            ),
            Block("privacy", "note", "Privacy and limits", paragraphs=(
                "Your questions are not saved. They are not sent to an AI service.",
                "The assistant cannot look up people, leave or requests, and it cannot change anything. If "
                "it cannot find a good match, it says so.",
            )),
            Block(
                "links", "statuses", "Links in the assistant",
                entries=(
                    Entry("Open Portal Assistant", "The round button at the bottom right of the page."),
                    Entry("View full guide", "Opens the guide used for the answer."),
                    Entry("Open Help Centre", "Opens the User Guide home page."),
                    Entry("Minimise Portal Assistant", "Hides the window and keeps the conversation."),
                ),
            ),
        ),
    ),
    Article(
        id="leave-requests",
        title="Find leave requests and history",
        summary="Search recent requests and load older ones.",
        category="leave",
        answer=(
            "Open Leave and use the Recent Requests filters. It shows the last 90 days until you select "
            "Load full history."
        ),
        feature_ids=("leave",),
        keywords=("leave requests", "leave request history", "leave status", "older leave", "recent requests"),
        synonyms=(
            "past leave requests", "see previous leave", "find someones leave request",
            "leave request status", "requests older than 90 days", "approved leave requests",
            "load full history", "pending leave requests", "who is on leave",
            "leave requests from last year",
            "previous years leave requests",
        ),
        questions=("How do I find a leave request?", "Why are older leave requests missing?",
                   "How do I filter requests by leave type?"),
        related=("leave", "leave-analytics"),
        order=30,
        blocks=(
            Block("steps", "steps", "Find a request", steps=(
                "Open Leave and go to Recent Requests.",
                "Search by team member or approver name, or filter by leave type, status or approval source. "
                "If you can see more than one client, you "
                "can also filter by client.",
                "For older requests, select Load full history. This can take longer.",
            )),
            Block("read-only", "note", "You cannot change leave here", paragraphs=(
                "The portal shows leave from BambooHR. You cannot submit, change or approve leave here.",
            )),
        ),
    ),
    Article(
        id="leave-analytics",
        title="Understand the leave charts",
        summary="What the summary and charts on the Leave page show.",
        category="leave",
        answer="The Leave summary and charts use the balances and requests loaded on the page.",
        feature_ids=("leave",),
        keywords=(
            "leave analytics", "leave charts", "capacity planning", "approval rate", "leave trend",
            "leave statistics",
        ),
        synonyms=(
            "leave graphs", "leave charts meaning", "leave trends", "leave dashboard figures",
            "approval rate meaning", "people away in the next 30 days", "leave type distribution",
            "understand leave analytics", "leave reporting charts",
        ),
        questions=("What do the leave charts show?", "What is capacity planning on the Leave page?",
                   "Why did the leave charts change after loading full history?"),
        intents=("explain",),
        related=("leave", "leave-requests"),
        order=40,
        blocks=(
            Block("charts", "statuses", "Charts", entries=(
                Entry("Balance Summary by Leave Type", "Balances grouped by leave type."),
                Entry("Request Status Breakdown", "Loaded requests grouped by status."),
                Entry("Capacity Planning (next 30 days)",
                      "How many different people have an approved request on each day."),
                Entry("Monthly Leave Request Trend", "Loaded requests by month."),
                Entry("Leave Type Distribution", "Loaded requests grouped by leave type."),
            )),
            Block("history", "note", "Why the figures change", paragraphs=(
                "At first, request charts use the last 90 days. Loading the full history adds older requests, "
                "so these figures can change.",
            )),
        ),
    ),
    Article(
        id="client-services",
        title="Use Client Services",
        summary="Open the services available to your organisation.",
        category="client-services",
        answer="Open Client Services from the main menu, then choose a service.",
        feature_ids=("client-services",),
        applies=_SERVICES,
        keywords=("client services", "available services", "services page"),
        synonyms=(
            "services available", "list of services", "what services do we get", "open services",
            "find client services", "service cards", "which service can i use",
        ),
        questions=("Where is Client Services?", "What is in Client Services?",
                   "Which services can my organisation use?"),
        intents=("navigate", "explain"),
        order=5,
        blocks=(
            Block("steps", "steps", "Open a service", steps=(
                "Select Client Services in the main menu.",
                "Select Open on the service you need.",
            )),
            Block("brochures", "text", "Brochures & Documents", applies=_BROCHURES, paragraphs=(
                "View and download documents shared with your organisation.",
            )),
            Block("merchandise", "text", "Merchandise Requests", applies=_MERCH, paragraphs=(
                "Request merchandise and follow your requests.",
            )),
            Block(
                "client-services-figure", "figure", "See it on screen", figure_id="client-services",
                # The picture shows both services.
                applies=Applicability(any_of=(_MERCH,), client_services=(SERVICE_BROCHURES,)),
            ),
            Block(
                "open", "statuses", "Service cards",
                entries=(
                    Entry(
                        "Open",
                        "Opens the service. If you can use it for more than one client, the card shows "
                        "how many.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="merchandise-gifts",
        title="Request a voucher, hamper, wellness pack or custom item",
        summary="Choose an item and give the details it needs.",
        category="merchandise",
        answer=(
            "In Merchandise Requests, choose Gift Voucher, Gift Hamper, Wellness Pack or Other / Custom "
            "Request, add the details and select Submit request."
        ),
        feature_ids=("merchandise",),
        applies=_MERCH,
        keywords=("gift voucher", "gift hamper", "wellness pack", "custom request", "gift message",
                  "delivery date"),
        synonyms=(
            "voucher", "hamper", "wellness", "send a hamper", "reward an employee with a voucher",
            "request something not listed", "special item request", "order a gift", "gift card",
            "wellbeing pack", "add a gift message", "thank you gift", "custom merchandise item",
            "choose a delivery date",
        ),
        questions=("How do I request a gift voucher?", "How do I order a hamper?",
                   "How do I request an item that is not listed?"),
        related=("merchandise-request", "merchandise-track"),
        order=20,
        blocks=(
            Block("steps", "steps", "Make the request", steps=(
                "Open Client Services, then Merchandise Requests, and choose the item type.",
                "Add the details and quantity.",
                "Check the request, then select Submit request.",
            )),
            Block("details", "statuses", "Details for each type", entries=(
                Entry("Gift Voucher and Gift Hamper",
                      "Value in AUD, message and delivery date are optional. The date cannot be in the past."),
                Entry("Wellness Pack", "Use Special requirements for anything the team should know."),
                Entry("Other / Custom Request", "Enter the item name and describe what you need."),
            )),
            Block(
                "fields", "statuses", "Fields",
                entries=(
                    Entry("Custom item name", "The name of the item you need. Used for Other / Custom Request."),
                    Entry(
                        "Use Other / Custom Request",
                        "Changes to a custom request if the catalogue does not have what you need.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="sign-in-problems",
        title="Fix a sign-in problem",
        summary="What to try when you cannot sign in or your session ends.",
        category="troubleshooting",
        answer=(
            "Try again with the account you were invited with. If it still fails, ask your "
            "usual Dijital Team contact and share the exact message, but never your password."
        ),
        keywords=("cannot sign in", "session expired", "sign in problem", "login error", "locked out"),
        synonyms=(
            "can't log in", "login failed", "unable to sign in", "login keeps failing",
            "cannot access my account", "session timed out", "trouble signing in", "authentication error",
            "logged out unexpectedly", "sign in not working", "kicked out", "stuck at sign in",
        ),
        questions=("I can't sign in", "Why has my session expired?", "The portal will not let me log in"),
        intents=("troubleshoot",),
        related=("sign-in", "missing-team-data"),
        order=10,
        blocks=(
            Block("problems", "troubleshooting", "Common messages", entries=(
                Entry("Your session has expired", "Sign in again to continue."),
                Entry("The portal could not finish signing you in",
                      "This is usually temporary. Wait a moment, then try again."),
                Entry("Authentication configuration error",
                      "Signing in again will not fix this. Ask your Dijital Team contact for help."),
                Entry("You have several Microsoft accounts", "Use the one linked to your portal access."),
            )),
        ),
    ),
    Article(
        id="missing-team-data",
        title="Find out why people or leave are missing",
        summary="Checks for an empty page, missing people or missing leave balances.",
        category="troubleshooting",
        answer=(
            "Reset any filters and refresh the page. If something is still missing, it may be outside your "
            "access, or BambooHR may not have supplied it."
        ),
        feature_ids=("assigned-team", "leave"),
        keywords=("empty team", "missing people", "no team members", "no leave balance available",
                  "missing leave"),
        synonyms=(
            "blank team list", "my team list is empty", "people not showing", "leave balance not available",
            "cannot see my staff", "nobody is listed", "missing employees", "missing leave data",
            "no people displayed", "someone has disappeared from my team",
            "employees not showing up",
            "people missing from my team",
        ),
        questions=("Why is my team empty?", "Why are some people missing from the portal?",
                   "Why does it say no leave balance available?"),
        intents=("troubleshoot",),
        related=("assigned-team", "leave-balances", "roles-and-access"),
        order=20,
        blocks=(
            Block("problems", "troubleshooting", "What to check", entries=(
                Entry("The team list is empty",
                      "Reset your filters. You may not be linked to a client. A Team-scoped manager may not "
                      "have anyone on their team yet."),
                Entry("One person is missing", "They may be outside your access."),
                Entry("No leave balance available", "The portal has no balance to show for that person."),
                Entry("It still looks wrong",
                      "Ask your usual Dijital Team contact to check your access or the source information."),
            )),
        ),
    ),
    Article(
        id="feature-missing",
        title="Find out why a page or feature is missing",
        summary="Why a menu item, page or service may not be available.",
        category="troubleshooting",
        answer=(
            "A feature may be missing because your access does not include it, or because it is not available "
            "in this version of the portal. If you need it, ask your usual Dijital Team contact."
        ),
        keywords=(
            "feature missing", "page missing", "not available for your account", "menu missing",
            "menu option missing", "option gone",
        ),
        synonyms=(
            "menu item missing", "menu item disappeared", "button not showing", "cannot find a page",
            "no access to a feature", "feature unavailable", "option not visible", "tab is missing",
            "page not available", "lost access to a page",
            "feature i used before",
            "cannot see a feature",
        ),
        questions=("Why is a page missing from my menu?", "Why is a service not available for my account?",
                   "Why can't I use a feature?"),
        intents=("troubleshoot", "explain"),
        related=("roles-and-access",),
        order=30,
        blocks=(
            Block("checks", "steps", "What to check", steps=(
                "Check that you signed in with the right Microsoft account.",
                "Refresh the page in case your access changed.",
                "If you still need the feature, ask your usual Dijital Team contact.",
            )),
            Block(
                "not-found", "statuses", "If a page cannot be found",
                entries=(
                    Entry("Back to Dashboard", "Takes you to a page you can use."),
                ),
            ),
        ),
    ),
    Article(
        id="request-problems",
        title="Fix a merchandise request problem",
        summary="What to do when a request is not accepted, or you are not sure it was submitted.",
        category="troubleshooting",
        answer=(
            "Follow the message on the form. If you are not sure the request was submitted, check My Requests "
            "before starting another one, so you do not create a duplicate."
        ),
        feature_ids=("merchandise", "my-requests"),
        applies=_MERCH,
        keywords=("request failed", "request not submitted", "duplicate request", "request error"),
        synonyms=(
            "error submitting a request", "request did not submit", "request will not send",
            "submitted twice", "merchandise form error", "not sure if my order was sent",
            "submit button problem", "order failed", "order did not go through",
        ),
        questions=("My merchandise request failed", "How do I avoid sending the same request twice?",
                   "Did my merchandise request go through?"),
        intents=("troubleshoot",),
        related=("merchandise-request", "merchandise-track"),
        order=40,
        blocks=(
            Block("problems", "troubleshooting", "What to check", entries=(
                Entry("The form asks you to correct something",
                      "Fix the field in the message, then submit the request again."),
                Entry("You are not sure it went through",
                      "If the form offers Try again or Check status, use it: both reuse the same request. "
                      "Otherwise, check My Requests first."),
                Entry("A product option is not available", "Choose an available size or colour."),
            )),
        ),
    ),
)
