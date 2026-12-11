"""Access, preassignment, invitation and onboarding articles, checked against the endpoints they describe."""
from app.help_centre import features as f
from app.help_centre.types import Article, Block, Control, Entry
from app.models import rbac as p
from app.services.content_applicability import Applicability


def _any(*keys: str) -> Applicability:
    return Applicability(any_permissions=keys)


_ADMIN_ROLE = Applicability(roles=(p.ROLE_PORTAL_ADMINISTRATOR,))
_USERS_MANAGE = _any(p.PERM_ACCESS_MANAGE, p.PERM_ACCESS_USERS_MANAGE)
_REL_MANAGE = _any(p.PERM_ACCESS_MANAGE, p.PERM_ACCESS_RELATIONSHIPS_MANAGE)
# The Team Assignments tab must open AND the action must be allowed.
_PRE_VIEW = _any(*f.PREASSIGNMENTS)
_PRE_MANAGE = _any(p.PERM_TEAM_ASSIGNMENTS_MANAGE, p.PERM_PREASSIGNMENTS_MANAGE)
_INVITE = _any(*f.INVITATIONS)

ARTICLES: tuple[Article, ...] = (
    Article(
        id="access-lookup",
        title="Check someone's access with Access Lookup",
        summary="See what the portal and BambooHR already know about a person.",
        category="management-access",
        answer=(
            "Open Management, Access & Relationships, Access Lookup, then search by email, name or client. "
            "It is read-only."
        ),
        feature_ids=("access-lookup",),
        applies=_any(*f.ACCESS_LOOKUP),
        keywords=("access lookup", "check access", "pre-login identity"),
        synonyms=(
            "look up someones account", "find a person before granting access",
            "does this person already have access", "search by email", "check if someone is in the system",
            "see what we know about a person", "existing access check",
        ),
        questions=("How do I check someone's access?", "What does Access Lookup show?",
                   "How do I look up a person before inviting them?"),
        related=("preassignments", "entra-match"),
        order=10,
        tour_ids=("release-2.10.0-team-visibility",),
        blocks=(
            Block("steps", "steps", "Look someone up", steps=(
                "Open Management, then Access & Relationships, then Access Lookup.",
                "Enter an email address, name or client.",
                "Choose a result to see its access details and where each one comes from.",
            )),
            Block("access-lookup-figure", "figure", "See it on screen", figure_id="access-lookup"),
            Block("safe", "note", "Safe to use", paragraphs=(
                "Access Lookup never grants, revokes, hides, restores, invites or sends anything.",
                "You only see people within your own permitted scope, so a missing result does not prove "
                "that someone has no access.",
            )),
            Block(
                "sections", "statuses", "What the details show",
                entries=(
                    Entry("BambooHR relationships", "Links found in BambooHR information."),
                    Entry("Portal Preassignment", "Access prepared before the person first signs in."),
                    Entry("Provisioned portal access", "Access already set up in the portal."),
                    Entry("Portal overrides", "Portal changes that affect who the person can see."),
                    Entry("Invitation", "The invitation status and, if available, the first sign-in."),
                    Entry(
                        "Effective access preview",
                        "How many people they can see, and where that access comes from.",
                    ),
                ),
            ),
            Block(
                "access-lookup-result-figure", "figure", "See it on screen", figure_id="access-lookup-result",
            ),
        ),
    ),
    Article(
        id="users",
        title="Manage portal users",
        summary="Review users, activate or deactivate them, and manage roles.",
        category="management-access",
        answer="Open Management, Access & Relationships, Users to review each person's status, roles and access.",
        feature_ids=("users",),
        applies=_any(*f.USERS),
        keywords=("deactivate user", "activate user", "manage roles", "access basis", "change user role"),
        synonyms=(
            "disable an account", "reactivate a user", "turn off a user account",
            "give someone an admin role", "remove a role", "list portal users", "enable a user",
            "change someones role", "assign a role", "inactive user",
            "give a user a role",
            "content editor role",
            "operations manager role",
        ),
        questions=("How do I find a portal user?", "What does access basis mean?",
                   "Where can I see a user's roles?"),
        related=("relationships-manage",),
        order=20,
        blocks=(
            Block("steps", "steps", "Review a user", steps=(
                "Open Management, then Access & Relationships, then Users.",
                "Search by email or name, and use the filters if needed.",
                "Select the person's email to see their details.",
            )),
            Block("basis", "note", "Access basis", paragraphs=(
                "Access basis summarises why someone has access, such as a role, a client relationship, a "
                "direct grant or access derived from BambooHR.",
            )),
            Block("status", "controls", "Activate or deactivate a user", applies=_USERS_MANAGE, controls=(
                Control("Deactivate or activate", "Changes whether the person can use the portal.",
                        who="People who can manage portal users.",
                        changes_data="Yes. Relationships and history are kept, and the change is audited.",
                        reversible="Yes. Activate the user again.",
                        restrictions="You cannot deactivate yourself, a protected administrator or the last "
                                     "active Portal Administrator. Not available during View-As.",
                        success="The user's status updates.",
                        failure="A message explains why the change was refused."),
            )),
            Block("roles", "controls", "Change roles", applies=_ADMIN_ROLE, controls=(
                Control("Manage roles", "Adds or removes a user's function roles.",
                        who="Portal Administrators only.",
                        changes_data="Yes. Each role added or removed is audited.",
                        reversible="Yes, while another administrator can make the change.",
                        restrictions="Only active users can gain roles. You cannot remove your own "
                                     "administrator role, a protected administrator's, or the last one. "
                                     "Not available during View-As.",
                        success="The user's assigned roles update.",
                        failure="If the portal says it couldn't confirm the update, use Retry refresh and "
                                "check the roles before trying again."),
            )),
            Block("users-figure", "figure", "See it on screen", figure_id="users", applies=Applicability(
                any_permissions=(p.PERM_ACCESS_MANAGE, p.PERM_ACCESS_USERS_MANAGE),
                roles=(p.ROLE_PORTAL_ADMINISTRATOR,),
            )),
            Block(
                "reconcile", "statuses", "Update derived access",
                applies=Applicability(all_permissions=(p.PERM_DERIVED_ACCESS_MANAGE,)),
                entries=(
                    Entry(
                        "Reconcile now",
                        "Checks this person's derived access against BambooHR information. It can add "
                        "or revoke grants.",
                    ),
                ),
            ),
            Block(
                "role-buttons", "statuses", "Role buttons",
                applies=_ADMIN_ROLE,
                entries=(
                    Entry("Save roles", "Saves the roles you selected."),
                    Entry("Manage access", "In By Role, opens that user so you can review their access."),
                ),
            ),
            Block(
                "user-roles-figure", "figure", "See it on screen", figure_id="user-roles",
                applies=_ADMIN_ROLE,
            ),
            Block(
                "basis-values", "statuses", "Access basis labels",
                entries=(
                    Entry("Portal User", "Basic access that every active user has."),
                    Entry("Role names", "The person has that role, such as Portal Content Editor."),
                    Entry(
                        "Portal Admin (legacy flag)",
                        "Administrator access from the older account setting, without a saved Portal "
                        "Administrator role.",
                    ),
                    Entry("Direct grant", "One or more permissions given only to this person."),
                    Entry("Client relationship", "An active client link set up in the portal."),
                    Entry("Client Manager", "An active Client Manager relationship."),
                    Entry(
                        "Client Manager (derived) or Business Partner (derived)",
                        "Access that comes from BambooHR.",
                    ),
                    Entry("Organisation-wide", "Can see all external clients."),
                    Entry(
                        "Derived access suppressed",
                        "An administrator has blocked one or more derived grants.",
                    ),
                    Entry(
                        "Quarantined",
                        "Automatic derived access updates have been stopped for this person. Ask "
                        "someone who manages Derived Access to investigate.",
                    ),
                ),
            ),
            Block(
                "roles-explained", "statuses", "What each role adds",
                entries=(
                    Entry(
                        "Organisation-wide Viewer",
                        "Can see all external clients. It adds no Management permissions.",
                    ),
                    Entry("Portal Content Editor", "Can view and manage Dashboard content."),
                    Entry(
                        "Portal Operations Manager",
                        "Can view and run synchronization, and can view operational audit events and "
                        "Derived Access.",
                    ),
                    Entry("Portal Administrator", "Has every Management permission."),
                    Entry(
                        "Portal Super Administrator",
                        "Has everything a Portal Administrator has. Only a Portal Super Administrator can "
                        "grant or remove this role.",
                    ),
                ),
            ),
            Block(
                "back-of-house", "statuses", "Back of House employees",
                applies=Applicability(requires_settings=("back_of_house_exclusion_enabled",)),
                entries=(
                    Entry(
                        "Who is hidden",
                        "Employees in the Back of House department, and employees whose department has not "
                        "been received from BambooHR yet, do not appear in team lists, searches, leave or "
                        "Management employee lists.",
                    ),
                    Entry(
                        "Who can see them",
                        "Only a Portal Super Administrator. A Portal Administrator does not see them, and "
                        "View-As never shows more than you can already see.",
                    ),
                    Entry(
                        "When it changes",
                        "A department change in BambooHR applies after the next synchronization. Nobody's "
                        "record is deleted.",
                    ),
                    Entry(
                        "In audit history",
                        "Their names show as Restricted employee. The history itself is kept unchanged.",
                    ),
                    Entry(
                        "If you open one directly",
                        "You get a Not found message, even with a copied link or ID. Team changes, Derived "
                        "Access suppressions and other changes for them are refused the same way.",
                    ),
                    Entry(
                        "Portal user accounts",
                        "Staff who sign in to the portal can still be managed as users. Only their employee "
                        "records, team links and leave are hidden.",
                    ),
                ),
            ),
            Block(
                "admin-safety", "statuses", "Administrator safety checks",
                applies=_USERS_MANAGE,
                entries=(
                    Entry(
                        "Last administrator",
                        "You cannot remove the last person with full administrator access. A Portal Super "
                        "Administrator counts as a full administrator.",
                    ),
                    Entry(
                        "Portal Super Administrator",
                        "A Portal Administrator cannot give, remove or deactivate this role, and cannot give "
                        "its permissions one by one. The protected system owner always keeps it.",
                    ),
                    Entry(
                        "View-As",
                        "While viewing as another user you can only look. Every change is refused.",
                    ),
                ),
            ),
            Block(
                "confirm", "statuses", "Deactivation takes effect immediately",
                applies=_USERS_MANAGE,
                entries=(
                    Entry(
                        "Confirmation",
                        "The portal asks you to confirm before deactivating someone. They immediately "
                        "lose access.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="relationships-manage",
        title="Manage client relationships",
        summary="Review, grant or revoke a person's relationship with a client.",
        category="management-access",
        answer=(
            "Open Management, Access & Relationships, Relationships to see who is linked to each client, and "
            "in which role."
        ),
        feature_ids=("relationships",),
        applies=_any(*f.RELATIONSHIPS),
        keywords=(
            "client relationship", "client user", "client manager", "diji cs", "client-wide access",
            "team-scoped access", "give client access",
        ),
        synonyms=(
            "link a person to a client", "connect a user with a client", "remove client access",
            "end a client relationship", "give a customer access to a client", "grant client access",
            "add a client relationship", "take away client access", "see who is linked to a client",
        ),
        questions=("Who is linked to a client?", "What is the difference between client-wide and team-scoped?",
                   "Where can I see client relationships?"),
        intents=("how_to", "explain"),
        related=("users", "preassignments"),
        order=30,
        blocks=(
            Block("scope", "statuses", "Client Manager scope", entries=(
                Entry("Client-wide", "The manager can see the client's team."),
                Entry("Team-scoped", "The manager sees their own team for that client, not everyone there."),
            )),
            Block("grant", "steps", "Grant a relationship", applies=_REL_MANAGE, steps=(
                "Agree the person's business role, client and scope first.",
                "Open Relationships and choose the user and client.",
                "Choose the type: CLIENT_USER, CLIENT_MANAGER or DIJI_CS. For a manager, also choose the scope.",
                "Grant the relationship, then check it in the list.",
            )),
            Block("revoke", "controls", "Revoke a relationship", applies=_REL_MANAGE, controls=(
                Control("Revoke", "Ends an active relationship.",
                        confirmation="Yes. Check the person, role and client in the confirmation.",
                        changes_data="Yes. It stays in the list as revoked.",
                        restrictions="Other access the person holds is separate and may remain. Not "
                                     "available during View-As.",
                        success="The relationship shows as revoked."),
            )),
            Block(
                "relationships-figure", "figure", "See it on screen", figure_id="relationships",
                applies=_REL_MANAGE,
            ),
            Block(
                "fields", "statuses", "Fields",
                applies=_REL_MANAGE,
                entries=(
                    Entry("User", "The person who needs access."),
                    Entry("Client", "The client they should be linked to."),
                    Entry("Type", "Client User, Client Manager or Diji CS."),
                    Entry("Manager scope", "Shown for Client Managers. Choose Client-wide or Team-scoped."),
                ),
            ),
            Block(
                "relationship-scope-figure", "figure", "See it on screen", figure_id="relationship-scope",
                applies=_REL_MANAGE,
            ),
            Block(
                "types", "statuses", "Relationship types on screen",
                entries=(
                    Entry("CLIENT_USER", "A client contact who can see people across that client."),
                    Entry("CLIENT_MANAGER", "A client manager with CLIENT_WIDE or TEAM_SCOPED access."),
                    Entry("DIJI_CS", "A Dijital Team Client Services user for that client."),
                    Entry("ACTIVE or REVOKED", "Shows whether the relationship is in use."),
                    Entry("Source", "Shows where the relationship came from, such as Portal."),
                ),
            ),
        ),
    ),
    Article(
        id="preassignments",
        title="Prepare access before someone first signs in",
        summary="Use a preassignment to set an agreed role, client and scope in advance.",
        category="management-team",
        answer=(
            "A preassignment records the access someone should receive when they first sign in. Agree the role, "
            "client and scope before one is created."
        ),
        feature_ids=("preassignments",),
        applies=_PRE_VIEW,
        keywords=(
            "preassignment", "pre-assignment", "before first sign in", "pending access",
            "portal preassignment", "approve preassignment", "preassign access",
        ),
        synonyms=(
            "set up access before someone logs in", "prepare access in advance", "access for a new starter",
            "approve pending access", "reject a preassignment", "access ready on first login",
            "access before first sign in", "give access before they log in", "pending access approval",
            "preapprove access",
            "turn down a preassignment",
            "pending preassignment",
        ),
        questions=("What is a preassignment?", "How do I prepare access before first sign-in?",
                   "Why didn't a preassignment take effect?"),
        intents=("explain", "how_to", "troubleshoot"),
        related=("eligible-recipients", "access-lookup"),
        popular=True,
        order=10,
        blocks=(
            Block("create", "steps", "Create a preassignment", applies=_PRE_MANAGE, steps=(
                "Confirm the person's email, business role, client and scope.",
                "Open Management, then Team Assignments, then Preassignments.",
                "Under Create preassignment, enter the email and choose the role.",
                "Choose an active client. Client Users and Client Managers must have one.",
                "For a Client Manager, choose Client-wide or Team-scoped. For Team-scoped, select the team.",
                "Create the preassignment and check it in the list.",
            )),
            Block(
                "preassignments-figure", "figure", "See it on screen", figure_id="preassignments",
                applies=_PRE_MANAGE,
            ),
            Block("existing", "warning", "If the email already has one", applies=_PRE_MANAGE, paragraphs=(
                "Each email has one preassignment. Creating another updates the existing one and returns it "
                "to Pending, so check the list first. One that has already been used must be reopened.",
                "Changing the client, role or manager scope can clear exclusions set before first sign-in.",
            )),
            Block("signin", "text", "What happens at sign-in", paragraphs=(
                "The portal uses a matching preassignment that is Pending or Approved. Approval is not "
                "required for it to take effect.",
                "For a Team-scoped manager, every selected team member must still be valid for the client. "
                "The portal never gives partial or Client-wide access instead.",
                "Saved exclusions carry over only if they are still valid. Once used, the preassignment "
                "shows as Converted.",
            )),
            Block("troubleshooting", "troubleshooting", "If it didn't take effect", entries=(
                Entry("It is still Pending or Approved after sign-in",
                      "Check that the email matches and the client is active. For a Team-scoped manager, "
                      "check that at least one team member is selected and all are still valid. The portal "
                      "can try again later."),
                Entry("It is Rejected", "Rejected preassignments are not used."),
            )),
            Block(
                "fields", "statuses", "Fields and buttons",
                applies=_PRE_MANAGE,
                entries=(
                    Entry("Email address", "The address the person will sign in with."),
                    Entry("Client", "Required for Client Users and Client Managers."),
                    Entry(
                        "Manager access scope or Edit manager access scope",
                        "Client-wide or Team-scoped. Shown for Client Managers.",
                    ),
                    Entry(
                        "Remove or Remove selection",
                        "Removes someone from the selected team before you save it.",
                    ),
                    Entry(
                        "Edit team",
                        "Changes the scope or team while the preassignment is Pending or Approved.",
                    ),
                ),
            ),
            Block(
                "preassignment-manager-figure", "figure", "See it on screen", figure_id="preassignment-manager",
                applies=_PRE_MANAGE,
            ),
            Block(
                "statuses", "statuses", "Preassignment statuses",
                entries=(
                    Entry("Pending", "Waiting for review. It can still be used at first sign-in."),
                    Entry("Approved", "Reviewed and ready to use at first sign-in."),
                    Entry("Rejected", "Will not be used."),
                    Entry("Converted", "Already used at sign-in."),
                ),
            ),
            Block(
                "decisions", "statuses", "Approve or reject",
                applies=_PRE_MANAGE,
                entries=(
                    Entry(
                        "Approve",
                        "Marks a Pending preassignment as Approved straight away. There is no "
                        "confirmation.",
                    ),
                    Entry("Reject", "Asks you to confirm, then stops the preassignment being used."),
                ),
            ),
        ),
    ),
    Article(
        id="eligible-recipients",
        title="Who appears in Eligible Recipients",
        summary="How the list is built, and why someone may be missing.",
        category="management-invitations",
        answer=(
            "Being in Microsoft Entra does not add someone to Eligible Recipients. The list comes from portal "
            "users, BambooHR manager emails, active Client Manager records, and Pending or Approved "
            "preassignments for Client User, Client Manager or Diji CS."
        ),
        feature_ids=("eligible-recipients", "preassignments", "access-lookup"),
        applies=_INVITE,
        keywords=("eligible recipient", "missing recipient", "user not appearing", "cannot find user",
                  "cannot find recipient", "missing external user"),
        synonyms=(
            "guest user not showing", "why is someone not on the recipient list", "who can be invited",
            "who can receive an invitation", "recipient missing", "cannot find someone to invite",
            "person does not appear in the list", "not in the invitation list", "recipient list is empty",
            "which people can i invite",
            "people i can send an invitation to",
        ),
        questions=("Why can't I find an external user in Portal Invitations?",
                   "Why is someone missing from Eligible Recipients?",
                   "How is the Eligible Recipients list decided?"),
        intents=("troubleshoot", "explain"),
        related=("entra-match", "preassignments", "customer-onboarding"),
        popular=True,
        order=10,
        tour_ids=("release-2.13.0-entra-directory-match",),
        blocks=(
            Block("check", "steps", "If someone is missing", steps=(
                "Check the email address and clear the search and filters.",
                "Confirm the person's business role, client and scope with the responsible team.",
                "Check whether they belong to one of the list's sources.",
                "If access is approved but not set up, ask someone with the right permission to set it up.",
                "Return to Eligible Recipients and search again.",
            )),
            Block("eligible-recipients-figure", "figure", "See it on screen", figure_id="eligible-recipients"),
            Block("never", "warning", "Don't grant access just to fill the list", paragraphs=(
                "Only set up access that has a confirmed business need. Never grant it just to make someone "
                "appear here.",
            )),
            Block("refresh", "note", "Refreshing the directory", paragraphs=(
                "Refresh directory updates the Microsoft Entra details used for matching. It does not create "
                "portal access or add people to this list.",
            )),
            Block(
                "buttons", "statuses", "Buttons",
                entries=(
                    Entry(
                        "Add invitation",
                        "Adds the person to Invitations & History. It does not send an email.",
                    ),
                    Entry(
                        "Open Delivery Controls",
                        "Shown only outside Production. It opens the list of approved test recipients.",
                    ),
                ),
            ),
        ),
    ),
    Article(
        id="entra-match",
        title="Understand Entra match and directory refresh",
        summary="What each match result means, and what refreshing the directory does.",
        category="management-invitations",
        answer=(
            "Entra match shows whether the portal found a Microsoft Entra record for a person. It is separate "
            "from eligibility, invitation status, email delivery and portal access."
        ),
        feature_ids=("eligible-recipients",),
        applies=_INVITE,
        keywords=(
            "entra match", "directory refresh", "refresh directory", "entra id", "not matched",
            "microsoft entra", "not checked",
        ),
        synonyms=(
            "microsoft directory match", "update the directory", "directory out of date", "match shows none",
            "matched by id", "refresh microsoft entra", "entra id lookup", "person not found in entra",
            "sync entra directory", "directory sync",
        ),
        questions=("What does Entra match mean?", "What does Refresh directory do?",
                   "Does an Entra match give someone portal access?"),
        intents=("explain", "how_to"),
        related=("eligible-recipients", "invitation-send"),
        order=20,
        tour_ids=("release-2.13.0-entra-directory-match",),
        blocks=(
            Block("results", "statuses", "Match results", entries=(
                Entry("Matched by ID", "Matched using the person's Microsoft Entra ID."),
                Entry("Matched by email", "Matched using their email address."),
                Entry("Not checked", "No directory synchronization has succeeded yet."),
                Entry("None", "The directory has been synchronized, but no match was found."),
            )),
            Block("refresh", "controls", "Refresh the directory", controls=(
                Control("Refresh directory", "Updates the Microsoft Entra details used for matching.",
                        when="When directory details may be out of date.",
                        changes_data="Yes, the portal's copy of directory details. It does not change access.",
                        integration="Reads Microsoft Entra.",
                        notifies="No.",
                        restrictions="Only one refresh can run at a time. Not available during View-As.",
                        success="The latest result is shown.",
                        failure="If one is already running, wait for it to finish."),
            )),
            Block("advice", "note", "Before you send", paragraphs=(
                "If the result is None, check the email address and the person's Microsoft account with the "
                "responsible team before sending an invitation.",
            )),
        ),
    ),
    Article(
        id="invitation-send",
        title="Preview and send a portal invitation",
        summary="Add a recipient, check the message and choose when to send it.",
        category="management-invitations",
        answer=(
            "Add the person from Eligible Recipients, preview the message in Invitations & History, then "
            "select Send. Adding someone does not email them."
        ),
        feature_ids=("invitation-history", "eligible-recipients"),
        applies=_INVITE,
        keywords=("send invitation", "invite a customer", "preview invitation", "resend invitation",
                  "revoke invitation", "reopen invitation", "entra b2b invite"),
        synonyms=(
            "email an invitation", "send someone an invite", "cancel an invitation",
            "reopen a revoked invitation", "see the invitation email before sending",
            "send the invite again", "withdraw an invitation", "invite someone to the portal",
            "add an invitation", "invitation greeting", "dear first name",
        ),
        questions=("How do I send a portal invitation?", "How do I preview an invitation?",
                   "Does adding an invitation send an email?", "What does Entra B2B invite do?"),
        related=("eligible-recipients", "entra-match", "customer-onboarding"),
        order=30,
        blocks=(
            Block("steps", "steps", "Send an invitation", steps=(
                "Confirm the person's approved access and email address.",
                "Find them in Eligible Recipients and select Add invitation.",
                "Open Invitations & History and find the invitation.",
                "Select Preview and check the message.",
                "Select Send, check the confirmation details, then confirm.",
                "Check the invitation and delivery statuses.",
            )),
            Block("invitation-history-figure", "figure", "See it on screen", figure_id="invitation-history"),
            Block("email", "warning", "Sending can email a real person", paragraphs=(
                "In Production, check the confirmation carefully: once you confirm, the portal attempts to "
                "email the recipient. Other environments limit who can receive invitations.",
            )),
            Block("controls", "controls", "Other actions", controls=(
                Control("Preview", "Shows the invitation message.", changes_data="No.", notifies="No."),
                Control("Resend", "Attempts to send the invitation again.",
                        confirmation="Yes.", changes_data="Yes. The attempt is recorded.",
                        notifies="Yes, if delivery is allowed."),
                Control("Revoke", "Marks the invitation as revoked.", confirmation="Yes.",
                        changes_data="Yes.", reversible="Use Reopen and resend.",
                        restrictions="It does not recall an email already sent. Review portal access "
                                     "separately."),
                Control("Reopen and resend", "Reopens a revoked invitation and attempts to send it.",
                        confirmation="Yes.", changes_data="Yes.", notifies="Yes, if delivery is allowed."),
                Control("Entra B2B invite", "Records the request in the audit history only.",
                        changes_data="Adds an audit record.",
                        integration="It does not create a Microsoft guest account.",
                        notifies="No. It does not send a Microsoft invitation.",
                        restrictions="Ask the team that manages Microsoft Entra to set up guest accounts."),
            )),
            Block(
                "invitation-preview-figure", "figure", "See it on screen", figure_id="invitation-preview",
            ),
            Block("greeting", "note", "How the email greets the person", paragraphs=(
                "The email opens with Dear and the person's first name, for example Dear Yasiru. The portal "
                "uses a first name it already holds for that email address. Otherwise it takes the first "
                "name from the part of the email address before the @ and the first dot.",
                "Shared mailboxes such as info, accounts, support or admin, and addresses without a clear "
                "first name, get Hello instead. Preview shows exactly the greeting that will be sent.",
            )),
            Block("separate", "note", "Four separate checks", paragraphs=(
                "Entra match, invitation status, delivery status and portal access are separate. A sent "
                "status records the portal's sending result. It does not prove that the email reached the "
                "person's inbox or that they have access.",
            )),
            Block(
                "production", "statuses", "Production confirmation",
                applies=Applicability(environments=("prod",)),
                entries=(
                    Entry("Send live invitation", "Confirms a real send. Check the recipient carefully first."),
                ),
            ),
        ),
    ),
    Article(
        id="customer-onboarding",
        title="Onboard an external customer",
        summary="The full process, from agreeing access to checking it after first sign-in.",
        category="workflows",
        answer=(
            "Agree the customer's access first. Make sure their Microsoft identity and portal access are set "
            "up, then preview and send the invitation and check their access after sign-in."
        ),
        feature_ids=("eligible-recipients", "invitation-history", "preassignments", "access-lookup",
                     "effective-access", "impersonation"),
        applies=_INVITE,
        keywords=("customer onboarding", "external user", "guest user", "invite external customer",
                  "onboard customer", "add an external user"),
        synonyms=(
            "onboard a client contact", "set up a new customer", "add a guest user",
            "invite an external user", "add a customer contact", "entra invitation",
            "new external customer", "create a guest account", "bring a new client user on board",
            "set up an external user",
        ),
        questions=("How do I onboard an external customer?", "How do I add an external user?",
                   "How do I invite a guest user?"),
        related=("eligible-recipients", "preassignments", "entra-match", "invitation-send", "access-lookup"),
        popular=True,
        workflow=True,
        order=10,
        blocks=(
            Block("identity", "text", "Identity and access are different", paragraphs=(
                "Microsoft Entra confirms who someone is. Portal roles, relationships and scope decide what "
                "they can see. A guest account alone does not give portal access.",
            )),
            Block("flow", "diagram", "The process", stages=(
                "Agree role, client and scope",
                "Confirm the Microsoft identity",
                "Set up portal access",
                "Check eligibility",
                "Preview and send",
                "First sign-in",
                "Check access",
            )),
            Block("steps", "steps", "Complete each stage", steps=(
                "Agree the customer's business role, client and scope with the responsible team.",
                "Ask the team that manages Microsoft Entra to confirm the customer's account.",
                "Check what access is already set up.",
                "If approved access is missing, ask someone with the right permission to set it up.",
                "Find the customer in Eligible Recipients and review their Entra match.",
                "Add the invitation, preview it, then choose Send and confirm.",
                "After first sign-in, check that the customer has only the access that was agreed.",
            )),
            Block("troubleshooting", "troubleshooting", "If something goes wrong", entries=(
                Entry("The customer is not in Eligible Recipients",
                      "Check their email and approved access. Refreshing the directory does not add them."),
                Entry("The customer cannot sign in",
                      "Check which Microsoft account they are using, then ask the team that manages "
                      "Microsoft Entra to check it. Also check that their portal account is active."),
                Entry("The customer can sign in but cannot see their team",
                      "Check their client, role and scope. For a Team-scoped manager, also check the team."),
            )),
            Block(
                "who", "statuses", "Who does each step",
                entries=(
                    Entry("Responsible client team", "Confirms the role, client and scope."),
                    Entry(
                        "Microsoft Entra team",
                        "Sets up or confirms the Microsoft account. The portal does not create guest "
                        "accounts.",
                    ),
                    Entry("Access administrator", "Sets up approved access or a preassignment."),
                    Entry(
                        "Invitation administrator",
                        "Checks eligibility, previews the invitation and confirms that it should be "
                        "sent.",
                    ),
                ),
            ),
            Block(
                "complete", "statuses", "When onboarding is complete",
                entries=(
                    Entry(
                        "Delivery is Sent",
                        "The mail service accepted the email. It may not have reached the inbox.",
                    ),
                    Entry(
                        "First sign-in is recorded",
                        "The person has signed in. Their access still needs checking.",
                    ),
                    Entry(
                        "Access is checked",
                        "The person can see only the approved client and team. A Team-scoped manager "
                        "can see only the agreed team.",
                    ),
                ),
            ),
        ),
    ),
)
