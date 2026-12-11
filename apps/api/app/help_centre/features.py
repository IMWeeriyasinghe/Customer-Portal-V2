"""
Feature registry: stable ids, audience and FIXED in-portal destinations.

Not an authorization system. Audiences mirror the web navigation
(navItems.ts and AdminView's CATEGORY/SUBTAB permission maps) and parity tests
fail when they drift. Pages and endpoints still enforce their own access.
"""
from app.help_centre.types import Feature
from app.models import rbac as p
from app.models.assignment import CLIENT_MANAGER, CLIENT_USER
from app.services.client_services import SERVICE_BROCHURES, SERVICE_MERCHANDISE
from app.services.content_applicability import Applicability


def _any(*keys: str) -> Applicability:
    return Applicability(any_permissions=keys)


ACCESS_LOOKUP = (
    p.PERM_ACCESS_LOOKUP_VIEW,
    p.PERM_ACCESS_MANAGE,
    p.PERM_ACCESS_RELATIONSHIPS_VIEW,
    p.PERM_ACCESS_RELATIONSHIPS_MANAGE,
)
USERS = (p.PERM_ACCESS_MANAGE, p.PERM_ACCESS_USERS_VIEW, p.PERM_ACCESS_USERS_MANAGE)
RELATIONSHIPS = (
    p.PERM_ACCESS_MANAGE,
    p.PERM_ACCESS_RELATIONSHIPS_VIEW,
    p.PERM_ACCESS_RELATIONSHIPS_MANAGE,
)
EFFECTIVE = (p.PERM_ACCESS_MANAGE, p.PERM_ACCESS_EFFECTIVE_VIEW, p.PERM_ACCESS_EFFECTIVE_MANAGE)
DERIVED = (p.PERM_DERIVED_ACCESS_VIEW, p.PERM_DERIVED_ACCESS_MANAGE)
# The Team Assignments TAB does not open for access.manage alone, although
# its sub-tab maps list that key - so it is deliberately absent here.
TEAM = (
    p.PERM_TEAM_ASSIGNMENTS_MANAGE,
    p.PERM_TEAM_ASSIGNMENTS_VIEW,
    p.PERM_TEAM_ASSIGNMENTS_MANAGE_ASSIGNMENTS,
    p.PERM_TEAM_ASSIGNMENTS_MANAGE_EXCLUSIONS,
)
PREASSIGNMENTS = (
    p.PERM_TEAM_ASSIGNMENTS_MANAGE,
    p.PERM_PREASSIGNMENTS_VIEW,
    p.PERM_PREASSIGNMENTS_MANAGE,
    p.PERM_TEAM_ASSIGNMENTS_VIEW,
    p.PERM_TEAM_ASSIGNMENTS_MANAGE_ASSIGNMENTS,
)
CONTENT = (p.PERM_DASHBOARD_CONTENT_VIEW, p.PERM_DASHBOARD_CONTENT_MANAGE)
CATALOGUE = (p.PERM_MERCHANDISE_CATALOGUE_VIEW, p.PERM_MERCHANDISE_CATALOGUE_MANAGE)
SYNC = (p.PERM_SYNC_VIEW, p.PERM_SYNC_RUN)
AUDIT = (p.PERM_OPERATIONAL_AUDIT_VIEW, p.PERM_SECURITY_AUDIT_VIEW)
INVITATIONS = (p.PERM_PORTAL_INVITATIONS_MANAGE,)

# Overview opens for anyone who can open at least one other Management tab.
OVERVIEW = tuple(
    dict.fromkeys(
        ACCESS_LOOKUP
        + USERS
        + RELATIONSHIPS
        + EFFECTIVE
        + DERIVED
        + TEAM
        + PREASSIGNMENTS
        + INVITATIONS
        + (p.PERM_IMPERSONATION_USE,)
        + CONTENT
        + (p.PERM_CLIENT_DOCUMENTS_MANAGE,)
        + CATALOGUE
        + (p.PERM_MERCHANDISE_REQUESTS_VIEW,)
        + SYNC
        + (p.PERM_DATA_EXPLORER_VIEW,)
        + AUDIT
    )
)

_MERCH = Applicability(client_services=(SERVICE_MERCHANDISE,))

# Team Member Leave Approval (v2.28.0): Client Users and Client Managers (portal or
# derived from BambooHR - compute_scope adds an ACTIVE derived Client Manager
# grant as a CLIENT_MANAGER relationship), or the
# Portal Super Administrator, while the UI flag is on. The endpoints still make
# the real decision (team scope, Front of House eligibility, View-As).
LEAVE_APPROVERS = Applicability(
    requires_settings=("leave_approval_ui_enabled",),
    any_of=(
        Applicability(assignment_types=(CLIENT_USER, CLIENT_MANAGER)),
        Applicability(roles=(p.ROLE_PORTAL_SUPER_ADMINISTRATOR,)),
    ),
)

FEATURES: tuple[Feature, ...] = (
    Feature("dashboard", "Dashboard", "Your summary and the latest announcements.", "Dashboard", "/",
            aliases=("home", "home page")),
    Feature("assigned-team", "Assigned Team", "The team members you can see.", "Assigned Team", "/staff",
            aliases=("staff", "my team", "team directory")),
    Feature("leave", "Leave", "Leave balances and requests for the people you can see.", "Leave", "/leave",
            aliases=("time off", "leave balances")),
    Feature("leave-approvals", "Leave Approvals", "Approve or reject team members' leave requests.", "Leave",
            "/leave?tab=approvals", LEAVE_APPROVERS,
            ("team member leave approval", "approve leave", "pending leave requests")),
    Feature("calendar", "Calendar", "Public holidays by month.", "Calendar", "/calendar",
            aliases=("public holidays", "holiday calendar")),
    Feature("client-services", "Client Services", "Services available to your organisation.",
            "Client Services", "/services",
            Applicability(client_services=(SERVICE_BROCHURES, SERVICE_MERCHANDISE)), ("services",)),
    Feature("brochures", "Brochures & Documents", "Documents shared with your organisation.",
            "Client Services", "/services/brochures",
            Applicability(client_services=(SERVICE_BROCHURES,)), ("brochures", "client documents")),
    Feature("merchandise", "Merchandise Requests", "Request merchandise, vouchers, hampers and wellness packs.",
            "Client Services", "/services/merchandise", _MERCH, ("order merchandise", "merchandise")),
    Feature("my-requests", "My Requests", "Follow your merchandise requests.",
            "Client Services", "/services/merchandise?tab=requests", _MERCH,
            ("my orders", "my merchandise requests")),
    Feature("whats-new", "What's New", "Recent improvements to features you can use.", "Help", "/whats-new",
            aliases=("release notes", "updates")),
    Feature("help-centre", "Help Centre", "Guides for the features you can use.", "Help", "/help",
            aliases=("user guide", "help")),
    Feature("management-overview", "Management Overview", "A status summary of the areas you manage.",
            "Management", "/admin?tab=overview", _any(*OVERVIEW), ("management", "admin overview")),
    Feature("access-lookup", "Access Lookup", "Check what is already known about a person's access.",
            "Management", "/admin?tab=access&acctab=lookup", _any(*ACCESS_LOOKUP)),
    Feature("users", "Users", "Portal users, status and roles.",
            "Management", "/admin?tab=access&acctab=users", _any(*USERS), ("user management", "portal users")),
    Feature("relationships", "Relationships", "Client relationships and manager scope.",
            "Management", "/admin?tab=access&acctab=relationships", _any(*RELATIONSHIPS),
            ("client relationships", "access and relationships")),
    Feature("effective-access", "Effective Access", "Where a user's permissions come from.",
            "Management", "/admin?tab=access&acctab=effective", _any(*EFFECTIVE), ("user permissions",)),
    Feature("derived-access", "Derived Access", "Access derived automatically from BambooHR.",
            "Management", "/admin?tab=access&acctab=derived", _any(*DERIVED)),
    Feature("team-assignments", "Team Assignments", "Teams for team-scoped Client Managers.",
            "Management", "/admin?tab=team&teamtab=assignments", _any(*TEAM)),
    Feature("preassignments", "Preassignments", "Access prepared before someone first signs in.",
            "Management", "/admin?tab=team&teamtab=preassignments", _any(*PREASSIGNMENTS),
            ("portal preassignment", "pre-assignment")),
    Feature("eligible-recipients", "Eligible Recipients", "People who can be added to the invitation list.",
            "Management", "/admin?tab=invitations&invtab=eligible", _any(*INVITATIONS),
            ("portal invitations",)),
    Feature("invitation-history", "Invitations & History", "Preview, send and track invitations.",
            "Management", "/admin?tab=invitations&invtab=history", _any(*INVITATIONS),
            ("invitation history",)),
    Feature("delivery-controls", "Delivery Controls", "Approved test recipients outside Production.",
            "Management", "/admin?tab=invitations&invtab=controls",
            Applicability(any_permissions=INVITATIONS, environments=("dev", "uat")), ("mail allowlist",)),
    Feature("delivery-test", "Delivery Test", "Check the mail channel with a diagnostic email.",
            "Management", "/admin?tab=invitations&invtab=test",
            Applicability(all_permissions=(*INVITATIONS, p.PERM_PORTAL_INVITATIONS_TEST_DELIVERY))),
    Feature("impersonation", "Impersonation (View As)", "See the portal as another person, read-only.",
            "Management", "/admin?tab=impersonation", _any(p.PERM_IMPERSONATION_USE),
            ("view as", "impersonation")),
    Feature("dashboard-content", "Dashboard Content", "Manage Dashboard announcements.",
            "Management", "/admin?tab=content", _any(*CONTENT), ("announcements management",)),
    Feature("client-documents", "Client Documents", "Manage the documents each client sees.",
            "Management", "/admin?tab=documents", _any(p.PERM_CLIENT_DOCUMENTS_MANAGE)),
    Feature("merchandise-catalogue", "Merchandise Catalogue", "Manage branded products.",
            "Management", "/admin?tab=catalogue", _any(*CATALOGUE)),
    Feature("merchandise-admin", "Merchandise Requests (Management)", "Review and process requests.",
            "Management", "/admin?tab=merchandise&merchtab=requests", _any(p.PERM_MERCHANDISE_REQUESTS_VIEW),
            ("merchandise administration",)),
    Feature("merchandise-settings", "Merchandise Settings", "Ticket owner and notification recipients.",
            "Management", "/admin?tab=merchandise&merchtab=settings",
            _any(p.PERM_MERCHANDISE_REQUESTS_VIEW)),
    Feature("data-sync", "Data Synchronization", "BambooHR synchronization runs.",
            "Management", "/admin?tab=sync", _any(*SYNC), ("data sync",)),
    Feature("data-explorer", "Data Explorer", "Read-only view of portal tables.",
            "Management", "/admin?tab=explorer", _any(p.PERM_DATA_EXPLORER_VIEW)),
    Feature("audit-log", "Audit Log", "Recorded portal activity.",
            "Management", "/admin?tab=audit&audittab=events", _any(*AUDIT), ("audit events",)),
    Feature("audit-retention", "Retention & Legal Holds", "Audit retention policy and protected records.",
            "Management", "/admin?tab=audit&audittab=retention", _any(p.PERM_SECURITY_AUDIT_VIEW),
            ("legal hold", "audit retention")),
)

FEATURES_BY_ID: dict[str, Feature] = {f.id: f for f in FEATURES}
