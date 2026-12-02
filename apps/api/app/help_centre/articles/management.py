"""Detailed Management guides and workflows. Steps need both the page's and the action's permission."""
from app.help_centre import features as f
from app.help_centre.types import Article, Block, Control, Entry
from app.models import rbac as p
from app.services.content_applicability import Applicability


def _any(*keys: str) -> Applicability:
    return Applicability(any_permissions=keys)


_NO_VIEW_AS = "Not available during View-As."
_INVITE = _any(*f.INVITATIONS)
_REL_MANAGE = _any(p.PERM_ACCESS_MANAGE, p.PERM_ACCESS_RELATIONSHIPS_MANAGE)
_DERIVED_MANAGE = _any(p.PERM_DERIVED_ACCESS_MANAGE)
_TEAM_ADD = _any(p.PERM_TEAM_ASSIGNMENTS_MANAGE, p.PERM_TEAM_ASSIGNMENTS_MANAGE_ASSIGNMENTS)
_TEAM_HIDE = _any(p.PERM_TEAM_ASSIGNMENTS_MANAGE, p.PERM_TEAM_ASSIGNMENTS_MANAGE_EXCLUSIONS)
_EFFECTIVE_ADMIN = Applicability(roles=(p.ROLE_PORTAL_ADMINISTRATOR,))
_DELIVERY_TEST = Applicability(
    all_permissions=(p.PERM_PORTAL_INVITATIONS_MANAGE, p.PERM_PORTAL_INVITATIONS_TEST_DELIVERY)
)
_DELIVERY_CONTROLS = Applicability(
    any_permissions=f.INVITATIONS, environments=("dev", "uat")
)
_SUPPRESS = Applicability(
    any_permissions=f.USERS, all_permissions=(p.PERM_DERIVED_ACCESS_MANAGE,)
)

ARTICLES: tuple[Article, ...] = (
    Article(
        id="effective-access",
        title="See where a user's permissions come from",
        summary="Check the permissions a user has from roles and direct grants.",
        category="management-access",
        answer=(
            "Open Management, Access & Relationships, Effective Access, then select a user to see their "
            "permissions and where each one comes from."
        ),
        feature_ids=("effective-access",),
        applies=_any(*f.EFFECTIVE),
        keywords=("effective access", "direct grant", "permission source", "user permissions", "grant permission"),
        synonyms=(
            "extra permission for one user", "list all of a users permissions",
            "give someone an individual permission", "remove a direct permission",
            "why does a user have this permission", "grant an individual capability", "single permission",
            "check someones permissions", "what is a user allowed to do",
        ),
        questions=("How do I check a user's permissions?", "Where does a user's permission come from?",
                   "What is effective access?"),
        intents=("how_to", "explain"),
        related=("users", "access-lookup"),
        order=60,
        blocks=(
            Block("steps", "steps", "Review a user", steps=(
                "Open Management, Access & Relationships, then Effective Access.",
                "Search for the user. You can also filter by role, permission or direct grants.",
                "Select the user and review their roles, inherited permissions and direct grants.",
            )),
            Block("effective-access-figure", "figure", "See it on screen", figure_id="effective-access"),
            Block("additive", "note", "Direct grants only add access", paragraphs=(
                "A direct grant adds one permission. It never removes a permission that comes from a role.",
            )),
            Block("change", "controls", "Change direct grants", applies=_EFFECTIVE_ADMIN, controls=(
                Control("Grant", "Gives one user one extra Management permission.",
                        who="Portal Administrators only.", required="A reason and an active user.",
                        changes_data="Yes. It is recorded in the audit log.",
                        reversible="Yes. Revoke the grant.",
                        restrictions="You cannot grant a permission to yourself. Some permissions cannot be "
                                     f"granted to individual users. {_NO_VIEW_AS}"),
                Control("Revoke", "Removes a direct grant. The user keeps any access that comes from a role.",
                        who="Portal Administrators only.", changes_data="Yes. It is recorded in the audit log.",
                        restrictions=f"The protected administrator's grants cannot be revoked. {_NO_VIEW_AS}"),
            )),
            Block(
                "effective-access-user-figure", "figure", "See it on screen", figure_id="effective-access-user",
                applies=_EFFECTIVE_ADMIN,
            ),
            Block(
                "fields", "statuses", "Fields and buttons",
                applies=_EFFECTIVE_ADMIN,
                entries=(
                    Entry("Individual capability grants", "Opens or closes this section."),
                    Entry("Reason for granting", "Explains why the person needs the permission. Required."),
                    Entry("Remove grant", "Confirms that you want to revoke the direct grant. Keep it cancels."),
                ),
            ),
            Block(
                "areas", "statuses", "Permission sources",
                entries=(
                    Entry(
                        "Basic access",
                        "Every active user has it. It cannot be granted or revoked for one person.",
                    ),
                    Entry(
                        "Inherited",
                        "Comes from one of the person's roles. Removing a direct grant does not remove "
                        "it.",
                    ),
                    Entry("Direct grant", "Given only to this person."),
                    Entry(
                        "Retired permissions",
                        "Older broad permissions may still work, but cannot be granted again. Use the "
                        "newer, specific ones.",
                    ),
                    Entry("Administrator only", "Available only through the Portal Administrator role."),
                ),
            ),
        ),
    ),
    Article(
        id="derived-access",
        title="Understand Derived Access",
        summary="Review Business Partner and Client Manager access that comes from BambooHR.",
        category="management-access",
        answer=(
            "Derived Access can give Business Partners and Client Managers access based on BambooHR. Check "
            "the current status before anyone makes a change."
        ),
        feature_ids=("derived-access",),
        applies=_any(*f.DERIVED),
        keywords=("derived access", "reconcile", "automatic maintenance", "emergency rollback", "bamboohr access"),
        synonyms=(
            "access created by bamboohr", "automatic access rules", "turn off derived access",
            "reconcile access", "preview access changes", "automatic business partner access",
            "turn on automatic maintenance", "stop all derived access", "automated access",
        ),
        questions=("What is Derived Access?", "How do I check Derived Access?",
                   "Is Derived Access switched on?"),
        intents=("explain", "how_to"),
        related=("effective-access", "users"),
        order=70,
        blocks=(
            Block("steps", "steps", "Review the status", steps=(
                "Open Management, Access & Relationships, then Derived Access.",
                "Check the phase, whether grants are being used, automatic maintenance and the last "
                "reconciliation.",
            )),
            Block("order", "diagram", "Safe order for changes", applies=_DERIVED_MANAGE, stages=(
                "Preview changes", "Reconcile all users", "Review the results", "Activate derived access",
                "Enable automatic maintenance",
            )),
            Block(
                "derived-access-figure", "figure", "See it on screen", figure_id="derived-access",
                applies=_DERIVED_MANAGE,
            ),
            Block("controls", "controls", "What each button does", applies=_DERIVED_MANAGE, controls=(
                Control("Preview changes", "Shows what would change.", changes_data="No."),
                Control("Reconcile all users",
                        "Creates, checks and revokes derived grants to match BambooHR information.",
                        confirmation="Yes.", changes_data="Yes, in the portal. It does not change BambooHR.",
                        restrictions=_NO_VIEW_AS),
                Control("Activate derived access", "Starts using the reconciled grants.",
                        confirmation="Yes. Production requires an exact phrase.",
                        changes_data="Yes. People's access can change.", reversible="Yes. Use Pause.",
                        restrictions="Reconcile first. An emergency setting can block activation. "
                                     f"{_NO_VIEW_AS}"),
                Control("Pause derived access",
                        "Keeps the grants but stops using them, and turns automatic maintenance off.",
                        confirmation="Yes.", changes_data="Yes. People can lose access.",
                        reversible="Follow the steps on the page to activate it again.",
                        restrictions=_NO_VIEW_AS),
                Control("Enable automatic maintenance",
                        "Keeps grants up to date during BambooHR synchronization and when people sign in. The "
                        "same button turns it off.", changes_data="Yes.", reversible="Yes.",
                        restrictions=f"It can be turned on only when the page allows it. {_NO_VIEW_AS}"),
                Control("Emergency rollback",
                        "Immediately pauses Derived Access and turns automatic maintenance off.",
                        when="Derived Access needs to stop immediately.", confirmation="Yes.",
                        changes_data="Yes. Grants and audit history are kept, but people can lose access.",
                        reversible="Follow the steps on the page to activate it again.",
                        restrictions=_NO_VIEW_AS),
            )),
        ),
    ),
    Article(
        id="derived-access-suppression",
        title="Suppress one person's derived access",
        summary="Stop a single derived grant for one user, or allow it again.",
        category="management-access",
        answer=(
            "Open the person's details in Users, find the derived access, select Suppress and give a reason. "
            "That derived grant is revoked immediately."
        ),
        feature_ids=("users",),
        applies=_SUPPRESS,
        keywords=("suppress derived access", "lift suppression", "stop derived grant"),
        synonyms=(
            "stop a derived grant for one person", "block one derived grant",
            "block a persons automatic access", "undo a suppression", "remove someones derived access",
            "stop bamboohr access for one user", "turn off automatic access for a person",
        ),
        questions=("How do I suppress someone's derived access?", "How do I lift a suppression?",
                   "How do I stop one derived grant?"),
        related=("users", "derived-access"),
        order=75,
        blocks=(
            Block("steps", "steps", "Suppress a grant", steps=(
                "Open Management, Access & Relationships, then Users.",
                "Select the person's email address to open their details.",
                "Find the derived access, select Suppress and enter a reason.",
            )),
            Block("effect", "warning", "What changes", paragraphs=(
                "Only that derived grant is revoked. Access from other roles, relationships or grants stays.",
                "Lift suppression removes the block. Check the person's access afterwards, because lifting "
                f"it may not give access back immediately. {_NO_VIEW_AS}",
            )),
        ),
    ),
    Article(
        id="manager-scope",
        title="Choose a Client Manager's scope",
        summary="The difference between Client-wide and Team-scoped access.",
        category="management-access",
        answer=(
            "Client-wide managers see people across the client. Team-scoped managers see only their own team, "
            "so an empty team means they see nobody."
        ),
        feature_ids=("relationships",),
        applies=_any(*f.RELATIONSHIPS),
        keywords=("manager scope", "client-wide", "team-scoped", "client manager scope"),
        synonyms=(
            "client wide", "team scoped", "explain client wide access", "scope options",
            "limit a manager to their team", "whole client or team only", "meaning of team scoped",
            "meaning of client wide", "which scope is best", "difference between manager scopes",
            "see everyone at the client",
            "manager sees only their team",
            "which scope",
        ),
        questions=("How does a Client-wide scope differ from a Team-scoped one?",
                   "Which manager scope should I choose?",
                   "What happens if a Team-scoped manager has an empty team?"),
        intents=("explain",),
        related=("relationships-manage",),
        order=45,
        blocks=(
            Block("scopes", "statuses", "Manager scopes", entries=(
                Entry("Client-wide", "The manager can see people across that client."),
                Entry("Team-scoped", "The manager can see only their own team for that client."),
            )),
            Block("choose", "warning", "Before choosing", applies=_REL_MANAGE, paragraphs=(
                "Agree the scope with the person responsible for the client. Choose the smallest scope that "
                "meets the business need, and never use Client-wide just to fix an empty team.",
            )),
        ),
    ),
    Article(
        id="pending-manager-team",
        title="Prepare a team before a manager first signs in",
        summary="Set up a Team-scoped manager's team while their preassignment is waiting.",
        category="management-team",
        answer=(
            "Find the manager in Access Lookup, then select Manage team visibility to prepare the team on "
            "their pending or approved preassignment."
        ),
        feature_ids=("access-lookup",),
        applies=Applicability(any_permissions=f.ACCESS_LOOKUP, any_of=(_TEAM_ADD, _TEAM_HIDE)),
        keywords=("pending team", "team before sign in", "manage team visibility", "prospective team"),
        synonyms=(
            "set up a team for a new manager", "choose a team before first login",
            "team for someone who has not signed in", "prepare a new managers team",
            "manager not signed in yet", "advance team setup", "team before the manager signs in",
        ),
        questions=("How do I prepare a team before a manager signs in?", "What is a pending team?",
                   "How do I manage team visibility before first sign-in?"),
        related=("preassignments", "team-assignments"),
        order=50,
        blocks=(
            Block("steps", "steps", "Prepare the team", steps=(
                "Open Access Lookup and find the manager's email address.",
                "Check that their Team-scoped Client Manager preassignment is Pending or Approved.",
                "Select Manage team visibility.",
                "Review the team and make only the changes you are allowed to make.",
            )),
            Block("signin", "warning", "Check the team before they sign in", paragraphs=(
                "At first sign-in, the team must not be empty and everyone on it must be valid. If not, the "
                "manager gets no access from this preassignment: not for part of the team, and not "
                "Client-wide.",
            )),
            Block(
                "fields", "statuses", "Fields and buttons",
                entries=(
                    Entry("Employee", "The person to add. Shown only if you can add team members."),
                    Entry("Add to pending team", "Adds that person to the prepared team."),
                    Entry("Edit team", "If you can manage preassignments, you can also change the team there."),
                ),
            ),
        ),
    ),
    Article(
        id="invitation-statuses",
        title="Understand invitation and delivery statuses",
        summary="What the Status and Delivery columns mean.",
        category="management-invitations",
        answer=(
            "Status shows the progress of the invitation record. Delivery shows the email result. Use "
            "Delivery to check an email, because a Recorded status does not prove that it was sent."
        ),
        feature_ids=("invitation-history",),
        applies=_INVITE,
        keywords=("invitation status", "delivery status", "recorded", "blocked by policy", "ready to send",
                  "send failed", "entra unmatched"),
        synonyms=(
            "did the email get delivered", "did they get the invitation",
            "why was the invitation not delivered", "has the invite been sent", "invitation failed",
            "recorded status meaning", "has the person logged in", "not sent delivery disabled",
            "email status", "invitation delivery failed",
        ),
        questions=("What do the invitation statuses mean?", "Was the invitation email sent?",
                   "What does blocked by policy mean?"),
        intents=("explain", "troubleshoot"),
        related=("invitation-send", "entra-match"),
        order=50,
        blocks=(
            Block("status", "statuses", "Status", entries=(
                Entry("Ready to send", "The invitation has been added but not sent."),
                Entry("Entra unmatched", "No Entra match was recorded. This is not a delivery result."),
                Entry("Recorded", "A send attempt was recorded. Check Delivery for the email result."),
                Entry("Recorded (resend)", "A resend attempt was recorded. Check Delivery for the result."),
                Entry("Send failed", "The send attempt failed. Check Delivery for details."),
                Entry("Logged in", "The person's first sign-in has been recorded."),
                Entry("Revoked", "The invitation was revoked. This does not remove portal access."),
            )),
            Block("delivery", "statuses", "Delivery", entries=(
                Entry("Not attempted", "No email has been attempted."),
                Entry("Blocked by policy", "The delivery rules did not allow this email."),
                Entry("Not sent — delivery disabled", "Email delivery is turned off."),
                Entry("Sent", "The mail service accepted the email. This does not prove it reached the inbox."),
                Entry("Failed", "The mail service did not accept the email."),
            )),
        ),
    ),
    Article(
        id="delivery-test",
        title="Test email delivery",
        summary="Send a fixed test email to check the mail service.",
        category="management-invitations",
        answer=(
            "Open Portal Invitations, then Delivery Test. Enter an approved address and select Send test "
            "email. This sends a real email when delivery is turned on."
        ),
        feature_ids=("delivery-test",),
        applies=_DELIVERY_TEST,
        keywords=(
            "delivery test", "test email", "diagnostic email", "mail service", "check email works",
        ),
        synonyms=(
            "send a diagnostic message", "is email working", "verify the mail channel",
            "try out email delivery", "test the mail service", "check that emails work", "email test limits",
            "confirm email delivery works",
            "deliver a test message",
        ),
        questions=("How do I test email delivery?", "Does Delivery Test send a real email?",
                   "How do I send a diagnostic email?"),
        related=("invitation-statuses",),
        order=70,
        blocks=(
            Block("steps", "steps", "Send a test", steps=(
                "Open Management, Portal Invitations, then Delivery Test.",
                "Check the environment and whether testing is enabled.",
                "Enter an address you are allowed to use for testing, then select Send test email.",
                "In Production, check the details and confirm.",
                "Review the result under Recent delivery tests.",
            )),
            Block("delivery-test-figure", "figure", "See it on screen", figure_id="delivery-test"),
            Block("effect", "warning", "Before you send", paragraphs=(
                "The message is fixed. It does not invite anyone, create an Entra guest or give access.",
                "There are limits on how often you can send, and every test is recorded. Accepted does not "
                f"prove the email reached the inbox. {_NO_VIEW_AS}",
            )),
            Block(
                "fields", "statuses", "Fields and buttons",
                entries=(
                    Entry("Recipient email address", "Where the test email goes. Plus signs are not accepted."),
                    Entry(
                        "Send live diagnostic",
                        "The final confirmation in Production. It sends a real email.",
                    ),
                ),
            ),
            Block(
                "limits-detail", "statuses", "Sending limits",
                entries=(
                    Entry(
                        "Default limits",
                        "Wait 60 seconds between tests, with up to 5 an hour and 20 a day. An "
                        "environment can use different limits.",
                    ),
                    Entry(
                        "A limit has been reached",
                        "Wait, then try again. Do not use another account to avoid the limit.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="delivery-controls",
        title="Review approved test recipients",
        summary="See which addresses can receive invitations in a test environment.",
        category="management-invitations",
        answer="Open Portal Invitations, then Delivery Controls, to see the approved test recipients.",
        feature_ids=("delivery-controls",),
        applies=_DELIVERY_CONTROLS,
        keywords=("delivery controls", "approved recipients", "allowlist", "test recipient"),
        synonyms=(
            "who is on the delivery allowlist", "allow an email address for testing",
            "approve a test email address", "remove a test recipient", "safe recipients list",
            "who can get test emails", "block a test recipient",
        ),
        questions=("Who can receive invitations in this test environment?", "What are Delivery Controls?",
                   "How do I check the approved test recipients?"),
        intents=("how_to", "explain"),
        related=("invitation-statuses",),
        order=80,
        blocks=(
            Block("steps", "steps", "Review the list", steps=(
                "Open Management, Portal Invitations, then Delivery Controls.",
                "Check each address, its status and its source.",
            )),
            Block(
                "change", "controls", "Change the list",
                applies=Applicability(is_portal_admin=True),
                controls=(
                    Control("Add recipient", "Approves an address for testing. It does not send an email.",
                            who="Portal Administrators only.", required="An allowed email address.",
                            optional="A note.", changes_data="Yes.", notifies="No.",
                            reversible="Yes. Remove or disable a portal-managed address.",
                            restrictions="Addresses with a plus sign are not accepted. UAT accepts company "
                                         f"addresses only. {_NO_VIEW_AS}"),
                ),
            ),
            Block(
                "delivery-controls-figure", "figure", "See it on screen", figure_id="delivery-controls",
                applies=Applicability(is_portal_admin=True),
            ),
            Block("sent", "note", "Emails already sent", paragraphs=(
                "Removing or disabling an address does not affect invitations already sent.",
            )),
            Block(
                "fields", "statuses", "Fields",
                applies=Applicability(is_portal_admin=True),
                entries=(
                    Entry("Recipient email to approve", "The address to add. Adding it does not send an email."),
                    Entry("Enable or Disable", "Allows or stops delivery to an address managed in the portal."),
                ),
            ),
        ),
    ),
    Article(
        id="workflow-check-access",
        title="Workflow: Investigate someone's access",
        summary="Check what a person should see before making any changes.",
        category="workflows",
        answer=(
            "Agree what access the person needs, then compare it with what the portal shows. Check first, "
            "and change access only after the reason is clear and approved."
        ),
        applies=_any(*f.ACCESS_LOOKUP, *f.EFFECTIVE, *f.RELATIONSHIPS, p.PERM_IMPERSONATION_USE),
        keywords=("investigate access", "access problem", "customer cannot see their team",
                  "check access before changing"),
        synonyms=(
            "why cant a customer see their data", "troubleshoot access", "diagnose an access issue",
            "investigate missing access", "customer reports missing people", "user cannot see a client",
            "customer sees the wrong people", "fix a customers access", "review access safely",
            "access is wrong",
        ),
        questions=("How do I investigate an access problem?", "A customer cannot see their team",
                   "How do I check access before changing it?"),
        intents=("troubleshoot", "how_to"),
        related=("access-lookup", "effective-access", "manager-scope", "team-assignments", "impersonation"),
        workflow=True,
        order=20,
        blocks=(
            Block("start", "steps", "Start here", steps=(
                "Ask which page, client and people should be visible, and what the person sees instead.",
                "Confirm the approved role, client and scope.",
            )),
            Block("lookup", "steps", "Check the person's records", applies=_any(*f.ACCESS_LOOKUP), steps=(
                "Find them in Access Lookup. Check that you have the right person and review what is recorded.",
            )),
            Block("relationships", "steps", "Check client access", applies=_any(*f.RELATIONSHIPS), steps=(
                "In Relationships, check the client, type, status and manager scope.",
            )),
            Block("team", "steps", "Check a manager's team", applies=_any(*f.TEAM), steps=(
                "For a Team-scoped manager, check that the right people are on their team.",
            )),
            Block("effective", "steps", "Check Management permissions", applies=_any(*f.EFFECTIVE), steps=(
                "In Effective Access, check their permissions and where each one comes from.",
            )),
            Block("view-as", "steps", "Check what they see", applies=_any(p.PERM_IMPERSONATION_USE), steps=(
                "Use View-As with a clear reason. It is read-only and recorded. End the session when you "
                "finish.",
            )),
            Block("finish", "note", "Before anything changes", paragraphs=(
                "Make only the approved change, then check the result. Never give wider access as a quick fix.",
            )),
        ),
    ),
    Article(
        id="workflow-client-manager",
        title="Workflow: Assign or update a Client Manager",
        summary="Set the right client link and scope, then check the result.",
        category="workflows",
        answer=(
            "Agree the client and scope, check the person's current relationships, make the approved change, "
            "then check what they can see."
        ),
        feature_ids=("relationships",),
        applies=_REL_MANAGE,
        keywords=("assign client manager", "update client manager", "assign a manager", "change client manager",
                  "give customer access"),
        synonyms=(
            "make someone a client manager", "appoint a client manager", "replace a client manager",
            "new manager for a client", "move a manager to another client", "swap client managers",
            "set up a client manager",
        ),
        questions=("How do I assign a Client Manager?", "How do I change a manager's client access?",
                   "How do I give a customer manager access?"),
        related=("manager-scope", "relationships-manage", "team-assignments"),
        workflow=True,
        order=30,
        blocks=(
            Block("flow", "diagram", "Process", stages=(
                "Agree the client and scope", "Check current relationships", "Make the approved change",
                "Set up the team, if Team-scoped", "Check the result",
            )),
            Block("steps", "steps", "Make the change", steps=(
                "Confirm the person, client and approved scope.",
                "In Relationships, check for an existing relationship with that client.",
                "Choose the person, the client, Client Manager and the scope, then select Grant. If an old "
                "relationship is no longer approved, revoke it separately.",
                "Check the relationship list.",
            )),
            Block("team", "steps", "For a Team-scoped manager", applies=_TEAM_ADD, steps=(
                "Open Team Assignments, choose the manager and client, then check the team before adding anyone.",
            )),
        ),
    ),
    Article(
        id="workflow-announcement",
        title="Workflow: Publish Dashboard content",
        summary="Prepare, schedule and check an announcement or news item.",
        category="workflows",
        answer="Prepare the item in Dashboard Content, check its area and dates, then create it and review it.",
        feature_ids=("dashboard-content",),
        applies=_any(p.PERM_DASHBOARD_CONTENT_MANAGE),
        keywords=("publish announcement", "create announcement", "schedule news", "publish news"),
        synonyms=(
            "post an announcement", "write a news story", "publish a story", "share news with customers",
            "schedule an announcement", "create a hero banner", "add a dashboard announcement",
            "put news on the home page", "announce something",
        ),
        questions=("How do I publish an announcement?", "How do I schedule a news item?",
                   "How do I add a story to the Dashboard?"),
        related=("dashboard-content",),
        workflow=True,
        order=40,
        blocks=(
            Block("steps", "steps", "Publish an item", steps=(
                "Open Management, then Dashboard Content, and select Create new content.",
                "Add the title and any supporting text, link, image or PDF. Describe the image in Image alt "
                "text.",
                "Choose Hero or News, then check the order and the start and end dates.",
                "Check for personal or confidential information, then select Create.",
                "Check the item's status in the list. When it is live, check it on the Dashboard.",
            )),
        ),
    ),
    Article(
        id="workflow-client-document",
        title="Workflow: Share a document or link with clients",
        summary="Upload a PDF or add an external link, choosing the right audience.",
        category="workflows",
        answer=(
            "Open Management then Client Documents. Choose the audience (Client Specific or All Clients), "
            "the content type (uploaded file or external link), and complete the form."
        ),
        feature_ids=("client-documents",),
        applies=Applicability(
            any_permissions=(p.PERM_CLIENT_DOCUMENTS_MANAGE,), requires_settings=("client_documents_enabled",)
        ),
        keywords=("share document", "share pdf with client", "add external link", "all clients resource"),
        synonyms=(
            "send a client a document", "give a client a brochure", "uploaded to the wrong client",
            "publish a client document safely", "document shared by mistake", "sent the wrong pdf",
            "wrong client document", "make a pdf available to a client",
            "share a link with all users", "publish a resource for everyone",
        ),
        questions=(
            "How do I share a document with a client?",
            "How do I make sure a document reaches the right client?",
            "What if I shared the wrong document?",
            "How do I add an external link to Brochures & Documents?",
            "How do I share something with all portal users?",
        ),
        related=("client-documents-manage",),
        workflow=True,
        order=50,
        blocks=(
            Block("steps-file", "steps", "Upload a PDF", steps=(
                "Check that the PDF is approved and has no information about anyone else.",
                "Open Management, then Client Documents.",
                "Set Audience to Client Specific and choose the client, or All Clients to share with everyone.",
                "Set Content type to Uploaded file, enter a clear name, choose the PDF and "
                "select Upload document.",
                "Find it in the list, then select View to check the file.",
            )),
            Block("steps-link", "steps", "Add an external link", steps=(
                "Open Management, then Client Documents.",
                "Set Audience (Client Specific for one client, All Clients for all portal users).",
                "Set Content type to External link, enter the name and the HTTPS URL, then select Add link.",
                "Find it in the list and select Open to verify the link.",
            )),
            Block("wrong", "warning", "If it is the wrong file, client or audience", paragraphs=(
                "Remove it immediately. Someone may already have downloaded or opened it, so follow your "
                "organisation's privacy incident process.",
            )),
        ),
    ),
    Article(
        id="workflow-merchandise",
        title="Workflow: Follow up a merchandise request",
        summary="Review a request and resolve an unclear HubSpot result.",
        category="workflows",
        answer=(
            "Open the request's details, check its HubSpot status, and confirm any unclear result before "
            "allowing a retry."
        ),
        feature_ids=("merchandise-admin",),
        applies=Applicability(
            any_permissions=(p.PERM_MERCHANDISE_REQUESTS_VIEW,),
            requires_settings=("merchandise_requests_enabled",),
        ),
        keywords=("fulfil merchandise", "process merchandise request", "unclear hubspot status",
                  "duplicate ticket"),
        synonyms=(
            "fulfil an order", "handle a customer order", "review a new merchandise request",
            "deal with an unclear ticket", "fulfil a merchandise request", "avoid creating two tickets",
            "customer order follow up", "what to do with a new order",
        ),
        questions=("How do I process a merchandise request?", "What should I do when a HubSpot result is unclear?",
                   "How do I avoid a duplicate HubSpot ticket?"),
        related=("merchandise-admin-requests", "merchandise-settings"),
        workflow=True,
        order=60,
        blocks=(
            Block("steps", "steps", "Review the request", steps=(
                "Open Management, Merchandise Requests, then Requests.",
                "Use the status filter, then select Details.",
                "Check the item, quantity, client, notes and any artwork.",
                "Check the HubSpot status. Do not assume there is no ticket because a result is unclear.",
            )),
            Block(
                "resolve", "warning", "If the result is unclear",
                paragraphs=(
                    "Search HubSpot using the request reference before allowing a retry. If there is a "
                    "ticket, link it. Allow a retry only after confirming there is no ticket, or you may "
                    "create a duplicate.",
                ),
            ),
        ),
    ),
    Article(
        id="workflow-operations",
        title="Workflow: Investigate a sync problem or change",
        summary="Use sync results and audit records to find out what happened.",
        category="workflows",
        answer=(
            "Note when the problem started, then check the records you can view from around that time. Find "
            "the cause before making any changes."
        ),
        applies=_any(*f.SYNC, *f.AUDIT),
        keywords=("investigate sync", "sync failed", "who changed this", "investigate audit", "missing sync data"),
        synonyms=(
            "find who changed a setting", "investigate a change", "why is data not updating",
            "employee data is out of date", "sync did not work", "data has not synced", "trace a change",
            "sync error", "old synchronized data", "troubleshoot a sync",
            "look into a change",
            "something changed unexpectedly",
        ),
        questions=("How do I investigate a failed sync?", "How do I find out who made a change?",
                   "Why is synchronized information out of date?"),
        intents=("troubleshoot", "how_to"),
        related=("data-synchronization", "audit-log"),
        workflow=True,
        order=70,
        blocks=(
            Block("start", "steps", "Start here", steps=(
                "Note what is wrong, who is affected and when it started.",
            )),
            Block("sync", "steps", "Check synchronization", applies=_any(*f.SYNC), steps=(
                "Open Data Synchronization and find the run. Check its mode, status and result.",
                "A dry run does not update portal information.",
            )),
            Block("rerun", "warning", "Before another run", applies=_any(p.PERM_SYNC_RUN), paragraphs=(
                "Find out why the earlier run failed. Start with a dry run unless a live run has been approved.",
            )),
            Block("audit", "steps", "Check the audit log", applies=_any(*f.AUDIT), steps=(
                "Open Audit Log and use the dates, activity type, person and search filters.",
                "You may see only some types of events. If there is no result, that does not prove nothing "
                "happened.",
            )),
        ),
    ),
)
