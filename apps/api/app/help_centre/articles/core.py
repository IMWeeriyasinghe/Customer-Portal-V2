"""Articles that keep the original User Guide ids, rewritten against current behaviour."""
from app.help_centre import features as f
from app.help_centre.types import Article, Block, Control, Entry
from app.models import rbac as p
from app.services.content_applicability import Applicability


def _any(*keys: str) -> Applicability:
    return Applicability(any_permissions=keys)


_NO_VIEW_AS = "Not available during View-As."
_TEAM_ADD = _any(p.PERM_TEAM_ASSIGNMENTS_MANAGE, p.PERM_TEAM_ASSIGNMENTS_MANAGE_ASSIGNMENTS)
_TEAM_HIDE = _any(p.PERM_TEAM_ASSIGNMENTS_MANAGE, p.PERM_TEAM_ASSIGNMENTS_MANAGE_EXCLUSIONS)

ARTICLES: tuple[Article, ...] = (
    Article(
        id="dashboard",
        title="Use your Dashboard",
        summary="See your summary, announcements and news.",
        category="dashboard",
        answer="Dashboard shows announcements, news and a summary based on your own access.",
        feature_ids=("dashboard",),
        keywords=(
            "dashboard", "summary cards", "announcement", "news", "home page", "find announcements",
            "view announcements",
        ),
        synonyms=(
            "landing page", "announcements shown", "read the news", "pause the stories",
            "stop the stories rotating", "see company announcements", "view news", "front page",
            "dashboard numbers",
        ),
        questions=("What does the Dashboard show?", "How do I view announcements?",
                   "Why are my Dashboard totals different from someone else's?"),
        intents=("explain", "how_to"),
        related=("assigned-team", "leave"),
        popular=True,
        order=10,
        blocks=(
            Block("steps", "steps", "Look around the Dashboard", steps=(
                "Use the arrows or dots to move between featured announcements.",
                "Select a button on an announcement or story to open its link.",
                "Use the links on the summary cards to open related pages.",
                "Use the news controls to change stories, or to pause the rotation.",
            )),
            Block("dashboard-figure", "figure", "See it on screen", figure_id="dashboard"),
            Block("totals", "note", "About the totals", paragraphs=(
                "The totals reflect what you are allowed to see, so two people can see different numbers.",
            )),
            Block("dashboard-mobile-figure", "figure", "See it on screen", figure_id="dashboard-mobile"),
            Block(
                "fields", "statuses", "Story controls",
                entries=(
                    Entry(
                        "Pause story rotation or Resume story rotation",
                        "Stops or restarts the news changing by itself. Rotation stays off if your "
                        "device is set to reduce motion.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="assigned-team",
        title="Find people in Assigned Team",
        summary="Search for team members and view their details.",
        category="team",
        answer="Open Assigned Team, then search or filter the list. Select a person to see their details.",
        feature_ids=("assigned-team",),
        keywords=("assigned team", "team member details", "future starter", "employee details", "find employee",
                  "employee visibility"),
        synonyms=(
            "look up a team member", "search for a colleague", "see who is on my team",
            "employee phone number", "find staff contact details", "team directory", "view employee profile",
            "filter the team list", "email address of a team member",
        ),
        questions=("How do I find a team member?", "Why can't I see someone in Assigned Team?",
                   "How do I view a team member's details?"),
        intents=("how_to", "troubleshoot"),
        related=("leave",),
        popular=True,
        order=10,
        blocks=(
            Block("steps", "steps", "Find someone", steps=(
                "Open Assigned Team.",
                "Search by name or role. If you can see more than one client, you can also search by client.",
                "Use the available role, client and status filters.",
                "Select the person to open their details.",
            )),
            Block("assigned-team-figure", "figure", "See it on screen", figure_id="assigned-team"),
            Block("details", "note", "What the details include", paragraphs=(
                "Details can include contact information, client assignment, work details and leave. Some "
                "information may be unavailable or hidden because of your access.",
            )),
            Block(
                "team-member-details-figure", "figure", "See it on screen", figure_id="team-member-details",
            ),
            Block("missing", "troubleshooting", "If someone is missing", entries=(
                Entry("They are not in the list",
                      "Reset the filters and try again. You may not have access to that person. A "
                      "Team-scoped manager sees their own team, not everyone at the client."),
            )),
            Block(
                "future", "statuses", "Future starters",
                entries=(
                    Entry(
                        "Future starter",
                        "Someone whose start date is in the future. Their status appears in the list.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="leave",
        title="Use the Leave page",
        summary="Review leave balances and requests, and download reports.",
        category="leave",
        answer=(
            "Open Leave to see balances and recent requests for the people you can view. You cannot submit or "
            "approve leave here."
        ),
        feature_ids=("leave",),
        keywords=(
            "leave history", "leave request", "export report", "export leave balances", "load full history",
            "team leave", "check leave",
        ),
        synonyms=(
            "leave page", "download leave data", "leave csv", "leave report", "export leave report",
            "print leave balances", "see who has leave", "is leave read only", "can i approve leave",
            "request time off",
        ),
        questions=("Where can I see leave information?", "How do I export leave balances?",
                   "How do I see older leave requests?"),
        related=("leave-balances", "calendar"),
        popular=True,
        order=10,
        blocks=(
            Block("steps", "steps", "Review leave", steps=(
                "Open Leave.",
                "Search or filter the balances, then select a person to see each leave type.",
                "Use the Recent Requests filters to find a request.",
                "To see requests older than 90 days, select Load full history.",
            )),
            Block("leave-figure", "figure", "See it on screen", figure_id="leave"),
            Block("exports", "controls", "Downloads", controls=(
                Control("Export Report", "Downloads a CSV file of the leave requests loaded on the page.",
                        changes_data="No.",
                        restrictions="For older requests, load the full history first. Synthetic test requests "
                                     "are never included."),
                Control("Export Leave Balances",
                        "Downloads a CSV file of balances for everyone in your filtered list, on every page.",
                        changes_data="No."),
            )),
            Block("approval", "controls", "Who approved a request", controls=(
                Control("View approval history for a team member",
                        "The History button on a Recent Requests row. Opens the request details: team member, "
                        "request, decision (approval source and approver) and activity. Information that was "
                        "never recorded is marked as unavailable.",
                        changes_data="No."),
                Control("View details and history for a team member",
                        "The Details button on a Recent Requests card. On a phone, requests are shown as cards "
                        "and the details fill the screen.", changes_data="No."),
                Control("Approval Source", "Filters Recent Requests by Customer Portal, BambooHR, Approval "
                        "source unverified or No decision yet.", changes_data="No."),
            )),
            Block("privacy", "warning", "Protect downloaded files", paragraphs=(
                "These files contain personal information. Store them securely and share them only with "
                "people who are allowed to see them.",
            )),
            Block(
                "history-button", "statuses", "See older requests",
                entries=(
                    Entry(
                        "Showing last 90 days · Load full history",
                        "Loads every older leave request you can view. The button disappears once they "
                        "have loaded.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="product-tours-help",
        title="Find help, updates and guided tours",
        summary="Use the Help Centre, What's New and guided tours.",
        category="whats-new",
        answer=(
            "Open Help in your profile menu for the User Guide and Guided Tours. What's New is also in the "
            "main menu."
        ),
        feature_ids=("help-centre", "whats-new"),
        keywords=("guided tour", "what's new", "unread update", "replay tour", "user guide", "new badge"),
        synonyms=(
            "restart a tour", "start a walkthrough", "latest updates", "latest features",
            "mark updates as read", "release updates", "see recent changes", "repeat the introduction tour",
            "notification badge", "find the user guide",
        ),
        questions=("How do I replay a guided tour?", "Where can I see what's new?",
                   "How do I clear the new updates badge?"),
        related=("dashboard",),
        order=10,
        tour_ids=("release-2.14.0-product-tours-help",),
        introduced_in="2.22.0",
        blocks=(
            Block("steps", "steps", "Find help", steps=(
                "Open your profile menu and select Help.",
                "Choose User Guide or Guided Tours.",
                "For recent updates, open What's New from the main menu.",
            )),
            Block(
                "help-centre-figure", "figure", "See it on screen", figure_id="help-centre",
            ),
            Block("unread", "note", "The new updates badge", paragraphs=(
                "View an update on the What's New page, or select Mark all as read, to clear it from the "
                "badge. Hiding the Dashboard card does not mark updates as read.",
                "You can replay a tour after finishing or skipping it, as long as it is still available to "
                "you. Tours and What's New updates are tracked separately.",
            )),
            Block(
                "buttons", "statuses", "Help and tour buttons",
                entries=(
                    Entry(
                        "How does this work?",
                        "Opens the guide for that part of the page without leaving it.",
                    ),
                    Entry("Open full guide or Open full User Guide", "Opens the User Guide."),
                    Entry("Enlarge screenshot", "Shows a larger picture."),
                    Entry("Ask a question", "Opens the Portal Assistant."),
                    Entry("Take the guided tour", "Starts a tour you can use."),
                    Entry("Play (▶)", "Starts a tour from the Guided Tours list."),
                    Entry("Learn more", "Opens the related guide."),
                    Entry("Maybe later", "Closes the tour. It can be offered again after 24 hours."),
                    Entry("Skip this tour", "Stops the tour being offered. You can still replay it."),
                    Entry("Explore What's New or See What's New", "Opens the What's New page."),
                ),
            ),
        ),
    ),
    Article(
        id="management-overview",
        title="Use Management Overview",
        summary="See a summary of the Management areas you can access.",
        category="management-operations",
        answer=(
            "Open Management to see the Overview. The information and shortcuts shown depend on your "
            "permissions."
        ),
        feature_ids=("management-overview",),
        applies=_any(*f.OVERVIEW),
        keywords=("management overview", "admin overview", "needs attention", "management shortcuts"),
        synonyms=(
            "management summary page", "management home", "management status", "see pending items",
            "what needs my attention", "management dashboard",
        ),
        questions=("What does Management Overview show?", "Why can't I see all Management tabs?",
                   "How do I open the Management Overview?"),
        intents=("explain", "how_to"),
        order=5,
        blocks=(
            Block("steps", "steps", "Use the Overview", steps=(
                "Open Management and select Overview.",
                "Review any items that need attention.",
                "Use an available shortcut to open the related area.",
            )),
            Block("management-overview-figure", "figure", "See it on screen", figure_id="management-overview"),
            Block("access", "note", "What you can see", paragraphs=(
                "You see only the tabs and information your permissions allow. You do not need to be a "
                "Portal Administrator to see the Overview.",
            )),
            Block(
                "links", "statuses", "Shortcuts",
                entries=(
                    Entry(
                        "Shortcut links",
                        "Open the Management areas available to you, such as Data Synchronization, Full "
                        "Audit Log, Impersonation or Invitations.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="access-relationships",
        title="Choose the right access area",
        summary="Find the right part of Access & Relationships for your task.",
        category="management-access",
        answer=(
            "Access & Relationships contains separate areas for different access tasks. You see only the "
            "areas you have permission to use."
        ),
        feature_ids=("access-lookup", "users", "relationships", "effective-access", "derived-access"),
        applies=_any(*f.ACCESS_LOOKUP, *f.USERS, *f.RELATIONSHIPS, *f.EFFECTIVE, *f.DERIVED),
        keywords=("access and relationships", "access areas", "access tabs"),
        synonyms=(
            "which access section", "difference between access tabs", "access menu explained",
            "access and relationships overview", "explain the access section", "where do i manage access",
        ),
        questions=("Which access area should I use?", "What is in Access & Relationships?",
                   "How is Access & Relationships organised?"),
        intents=("explain", "navigate"),
        related=("access-lookup", "users", "relationships-manage"),
        order=5,
        blocks=(
            Block("lookup", "text", "Access Lookup", applies=_any(*f.ACCESS_LOOKUP), paragraphs=(
                "Check what is already known about a person. This area is read-only.",
            )),
            Block("users", "text", "Users", applies=_any(*f.USERS), paragraphs=(
                "Review portal users, their status and their roles.",
            )),
            Block("relationships", "text", "Relationships", applies=_any(*f.RELATIONSHIPS), paragraphs=(
                "Review how people are linked to clients, and each Client Manager's scope.",
            )),
            Block("effective", "text", "Effective Access", applies=_any(*f.EFFECTIVE), paragraphs=(
                "Review a user's permissions and where they come from.",
            )),
            Block("derived", "text", "Derived Access", applies=_any(*f.DERIVED), paragraphs=(
                "Review the status of access derived from BambooHR.",
            )),
        ),
    ),
    Article(
        id="team-assignments",
        title="Manage a Client Manager's team",
        summary="Review or change who a Team-scoped manager can see.",
        category="management-team",
        answer=(
            "Open Management, Team Assignments and choose the manager's client relationship to see their "
            "current team."
        ),
        feature_ids=("team-assignments",),
        applies=_any(*f.TEAM),
        keywords=("team assignment", "team-scoped manager", "add to team", "effective team",
                  "assign team member"),
        synonyms=(
            "remove someone from a managers team", "change team members", "update a managers team",
            "assign employees to a manager", "give a manager a team member", "see a managers staff",
            "add an employee to a team",
        ),
        questions=("How do I see a manager's team?", "How do I find a Team-scoped manager?",
                   "Who can a Team-scoped manager see?"),
        related=("team-exclusions",),
        order=20,
        tour_ids=("release-2.10.0-team-visibility",),
        blocks=(
            Block("steps", "steps", "Review a team", steps=(
                "Open Management, then Team Assignments.",
                "Choose the manager and client under Team-scoped manager relationship.",
                "Review the team and where each person came from.",
            )),
            Block("change", "controls", "Change a team", applies=_TEAM_ADD, controls=(
                Control("Add to team", "Adds the selected person to the manager's team in the portal.",
                        required="A manager relationship and a valid person from the same client.",
                        changes_data="Yes, in the portal. It does not change BambooHR.",
                        reversible="Yes. Remove the person from the team.", restrictions=_NO_VIEW_AS),
                Control("Remove", "Removes someone who was added to the team in the portal.",
                        confirmation="Yes.",
                        changes_data="Yes, in the portal. It does not change BambooHR.",
                        reversible="Yes. Add the person again.",
                        restrictions="It does not remove someone who is on the team through BambooHR. "
                                     f"{_NO_VIEW_AS}"),
            )),
            Block(
                "team-assignments-figure", "figure", "See it on screen", figure_id="team-assignments",
                applies=_TEAM_ADD,
            ),
            Block(
                "fields", "statuses", "Fields and buttons",
                applies=_TEAM_ADD,
                entries=(
                    Entry(
                        "Team-scoped manager relationship",
                        "The manager and client whose team you want to change.",
                    ),
                    Entry("Employee", "The person to add. They must belong to the same client."),
                    Entry(
                        "Switch relationship",
                        "When you open a pending team from Access Lookup, returns to the normal list.",
                    ),
                ),
            ),
            Block(
                "team-of-manager-figure", "figure", "See it on screen", figure_id="team-of-manager",
                applies=_TEAM_ADD,
            ),
            Block(
                "sources", "statuses", "Where a team member came from",
                entries=(
                    Entry(
                        "BambooHR",
                        "The person comes from BambooHR team information. If a manager should not see "
                        "them, use Hide, not Remove.",
                    ),
                    Entry("Portal added", "The person was added in the portal. Remove ends only that link."),
                    Entry(
                        "BambooHR + Portal added",
                        "Both apply. Removing the portal link does not remove the BambooHR link.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="team-exclusions",
        title="Hide or restore a team member",
        summary="Change whether one manager can see someone on their BambooHR team.",
        category="management-team",
        answer=(
            "Use Hide for someone on a manager's team through BambooHR, and Restore to undo it. Neither "
            "action changes BambooHR."
        ),
        feature_ids=("team-assignments",),
        applies=_TEAM_HIDE,
        keywords=("hide employee", "restore employee", "team exclusion", "remove employee visibility",
                  "exclude team member"),
        synonyms=(
            "stop a manager seeing an employee", "make an employee invisible to a manager",
            "unhide an employee", "undo a hidden employee", "restore someone i hid",
            "hide someone from a manager", "hide team member",
        ),
        questions=("How do I hide an employee from a manager?", "How do I restore a hidden team member?",
                   "What is the difference between Hide and Remove?"),
        intents=("how_to", "explain"),
        related=("team-assignments",),
        order=30,
        tour_ids=("release-2.10.0-team-visibility",),
        blocks=(
            Block("steps", "steps", "Hide or restore someone", steps=(
                "Open Management, then Team Assignments, and choose the manager and client.",
                "Find the person in the team.",
                "Select Hide and check the confirmation, or select Restore to undo an earlier hide.",
                "Check the updated team.",
            )),
            Block("scope", "note", "What changes", paragraphs=(
                "Hide affects only that manager's view for the selected client. Other managers are not "
                "affected.",
                "Someone added to the team in the portal cannot be hidden. They must be removed instead, "
                f"which may need a different permission. Hide and Restore: {_NO_VIEW_AS.lower()}",
            )),
        ),
    ),
    Article(
        id="portal-invitations",
        title="Find your way around Portal Invitations",
        summary="Understand which invitation area to use.",
        category="management-invitations",
        answer=(
            "Use Eligible Recipients to find and add people. Use Invitations & History to preview, send and "
            "track invitations."
        ),
        feature_ids=("eligible-recipients", "invitation-history", "delivery-test", "delivery-controls"),
        applies=_any(*f.INVITATIONS),
        keywords=("portal invitations overview", "invitation areas", "invitation tabs"),
        synonyms=(
            "invitation section overview", "explain invitation tabs", "what each invitation tab does",
            "where do i manage invitations", "difference between invitation areas",
        ),
        questions=("Which Portal Invitations area should I use?", "How is Portal Invitations organised?",
                   "What can I do in Portal Invitations?"),
        intents=("explain", "navigate"),
        related=("eligible-recipients", "entra-match", "invitation-send"),
        order=5,
        blocks=(
            Block("areas", "statuses", "Main areas", entries=(
                Entry("Eligible Recipients", "Find people, check their Entra match and add invitations."),
                Entry("Invitations & History", "Preview, send and track invitations."),
            )),
            Block(
                "test", "note", "Delivery Test",
                applies=Applicability(all_permissions=(p.PERM_PORTAL_INVITATIONS_TEST_DELIVERY,)),
                paragraphs=(
                    "Sends a real test email when email delivery is on. It does not create an invitation or "
                    "give anyone access.",
                ),
            ),
            Block(
                "controls", "note", "Delivery Controls",
                applies=Applicability(environments=("dev", "uat")),
                paragraphs=(
                    "Shows who can receive invitations in this test environment. Only Portal Administrators "
                    "can change the list.",
                ),
            ),
        ),
    ),
    Article(
        id="dashboard-content",
        title="Manage Dashboard announcements",
        summary="Review or update the content shown on the Dashboard.",
        category="management-content",
        answer="Open Management, Dashboard Content to review the announcements and news in the content library.",
        feature_ids=("dashboard-content",),
        applies=_any(*f.CONTENT),
        keywords=("create announcement", "edit announcement", "hero carousel", "schedule announcement",
                  "dashboard content", "news item"),
        synonyms=(
            "deactivate an announcement", "delete a news item", "change a dashboard story", "edit a hero",
            "change the order of stories", "remove an announcement", "update a news item",
            "take down an announcement", "manage announcements",
        ),
        questions=("How do I manage announcements?", "Where is the Dashboard content library?",
                   "How do I find an existing announcement?"),
        order=10,
        blocks=(
            Block("steps", "steps", "Find content", steps=(
                "Open Management, then Dashboard Content.",
                "Go to the Content library.",
                "Use search and filters to find an item.",
            )),
            Block(
                "manage", "controls", "Create or change content",
                applies=_any(p.PERM_DASHBOARD_CONTENT_MANAGE),
                controls=(
                    Control("Create or Save changes", "Saves an announcement or news item.",
                            required="A title and display area.",
                            optional="Supporting text, a button link, an image with alt text, a PDF, a sort "
                                     "order, and start and end dates.",
                            changes_data="Yes. Active content can appear straight away, depending on its "
                                         "dates.",
                            reversible="You can edit the item again.", restrictions=_NO_VIEW_AS),
                    Control("Delete", "Permanently deletes the item.", confirmation="Yes.",
                            changes_data="Yes.", reversible="No.", restrictions=_NO_VIEW_AS),
                ),
            ),
            Block(
                "dashboard-content-figure", "figure", "See it on screen", figure_id="dashboard-content",
                applies=_any(p.PERM_DASHBOARD_CONTENT_MANAGE),
            ),
            Block(
                "fields", "statuses", "Fields and buttons",
                applies=_any(p.PERM_DASHBOARD_CONTENT_MANAGE),
                entries=(
                    Entry("+ Create new content", "Clears the form so you can add a new item."),
                    Entry("Announcement title", "The main text. Required."),
                    Entry("Optional supporting text", "Shown with the title."),
                    Entry("CTA label and CTA URL", "The text and link for a button. Use https://."),
                    Entry(
                        "Upload image and Image alt text",
                        "Adds a picture and its description for people who use screen readers.",
                    ),
                    Entry(
                        "Upload PDF, Download and Remove",
                        "Add, check or remove the attachment. Select Save changes to save your edits.",
                    ),
                    Entry("Area", "Choose Hero for the main carousel or News for stories."),
                    Entry("Sort order", "Controls the order of items. Lower numbers come first."),
                    Entry("Start date and End date", "Control when the item can be shown. Both are optional."),
                    Entry(
                        "Deactivate or Activate",
                        "Hides an item or allows it to be shown again, without deleting it.",
                    ),
                    Entry("Edit", "Opens the item in the form."),
                ),
            ),
            Block(
                "content-status", "statuses", "Content statuses",
                entries=(
                    Entry("Live", "Active and within its dates."),
                    Entry("Scheduled", "Active, but its start date is in the future."),
                    Entry("Expired", "Its end date has passed."),
                    Entry("Inactive", "Turned off."),
                ),
            ),
            Block(
                "limits", "statuses", "File limits",
                applies=_any(p.PERM_DASHBOARD_CONTENT_MANAGE),
                entries=(
                    Entry("Image", "Up to 5 MB by default."),
                    Entry("PDF attachment", "Up to 10 MB by default."),
                    Entry(
                        "If a file is too large",
                        "The upload is refused and the message shows the limit. Choose a smaller file.",
                    ),
                ),
            ),
        ),
    ),
)
