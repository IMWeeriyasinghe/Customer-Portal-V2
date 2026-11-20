"""
Classifies a stored AuditEvent.action string (or a synthesized scheduled-sync
timeline entry, which has no action string) into a UI display category for the
Audit History tabs - All Activity / Users & Access / Sync & Operations /
Dashboard Content.

This is a presentational grouping layered strictly ON TOP OF the existing,
unchanged operational_audit.view / security_audit.view permission split
(app/services/audit_classification.py) - it never affects which rows a caller
is allowed to see, only how already-authorized rows are grouped. See the
investigation report's §2.3 for the full reasoning.

Deny-by-default, same convention as audit_classification.py: an action not in
the map defaults to "users_access" (the broadest, most identity/access-review-
oriented tab) so a newly added action is never silently invisible - it is
simply grouped generically until a reviewer adds it here. "All Activity" is
unaffected either way, since it applies no category filter.

Classification principle for future additions: individual grant lifecycle
events and configuration/emergency-control changes are access DECISIONS ->
users_access; verification/reconciliation/failure events are automated-process
EXECUTION RESULTS -> sync_operations.
"""
from typing import Literal

AuditCategory = Literal["users_access", "sync_operations", "dashboard_content", "sessions"]

ALL_AUDIT_CATEGORIES: tuple[AuditCategory, ...] = (
    "users_access",
    "sync_operations",
    "dashboard_content",
    "sessions",
)

AUDIT_ACTION_CATEGORY: dict[str, AuditCategory] = {
    # --- Sessions & sign-in ------------------------------------------------
    "auth.session_started": "sessions",
    "auth.session_ended": "sessions",
    "auth.login_failed": "sessions",
    "view_as.start": "sessions",
    "view_as.end": "sessions",
    "view_as.expired": "sessions",
    "view_as.blocked": "sessions",
    # --- Sync & Operations -------------------------------------------------
    "sync_run.trigger": "sync_operations",
    "derived_access.verify": "sync_operations",
    "derived_access_config.reconcile_all": "sync_operations",
    "derived_access.reconciliation_failed": "sync_operations",
    # --- Dashboard Content ---------------------------------------------------
    "announcement.create": "dashboard_content",
    "announcement.update": "dashboard_content",
    "announcement.delete": "dashboard_content",
    # Client Services documents (v2.16.0) - Dijital-managed content, grouped
    # with the other managed content (announcements + their attachments).
    "client_document.uploaded": "dashboard_content",
    "client_document.updated": "dashboard_content",
    "client_document.replaced": "dashboard_content",
    "client_document.deleted": "dashboard_content",
    "client_document.storage_cleanup_failed": "dashboard_content",
    # Merchandise catalogue (v2.20.0) - Dijital-managed content, like documents.
    "merchandise_product.created": "dashboard_content",
    "merchandise_product.updated": "dashboard_content",
    "merchandise_product.variants_updated": "dashboard_content",
    "merchandise_product.published": "dashboard_content",
    "merchandise_product.unpublished": "dashboard_content",
    "merchandise_product.archived": "dashboard_content",
    "merchandise_product.restored": "dashboard_content",
    "merchandise_product.image_added": "dashboard_content",
    "merchandise_product.image_replaced": "dashboard_content",
    "merchandise_product.image_removed": "dashboard_content",
    "merchandise_product.images_reordered": "dashboard_content",
    # Merchandise requests (v2.17.0): an outbound integration's execution
    # results -> operational, like sync runs.
    "merchandise_request.submitted": "sync_operations",
    "merchandise_request.recorded": "sync_operations",
    "merchandise_request.failed": "sync_operations",
    "merchandise_request.uncertain": "sync_operations",
    "merchandise_request.reconciled": "sync_operations",
    "merchandise_request.released_for_retry": "sync_operations",
    "merchandise_request.ticket_linked": "sync_operations",
    "merchandise_request.hubspot_linked": "sync_operations",
    # --- Users & Access (everything else - identity, roles, relationships,
    # preassignments, impersonation, derived-access grants/config, purge) ---
    "role.granted": "users_access",
    "role.revoked": "users_access",
    "permission.granted": "users_access",
    "permission.revoked": "users_access",
    "audit_retention.config_updated": "users_access",
    "audit_retention.dry_run": "users_access",
    "audit_retention.refused": "users_access",
    "audit_retention.archived": "users_access",
    "audit_retention.purged": "users_access",
    "audit_retention.archive_verify_failed": "users_access",
    "audit_hold.placed": "users_access",
    "audit_hold.released": "users_access",
    "data_explorer.export": "users_access",
    "user.portal_admin_granted": "users_access",
    "user.portal_admin_revoked": "users_access",
    "user.activate": "users_access",
    "user.deactivate": "users_access",
    "user.owner_protection_enforced": "users_access",
    "identity.email_updated": "users_access",
    "identity.duplicate_email_detected": "users_access",
    "user_client_assignment.grant": "users_access",
    "user_client_assignment.revoke": "users_access",
    "manager_employee_assignment.grant": "users_access",
    "manager_employee_assignment.revoke": "users_access",
    "team_member_exclusion.hide": "users_access",
    "team_member_exclusion.restore": "users_access",
    "preassignment.create": "users_access",
    "preassignment.approved": "users_access",
    "preassignment.rejected": "users_access",
    "preassignment.reopen": "users_access",
    "preassignment.convert": "users_access",
    "preassignment.convert_blocked": "users_access",
    "data_explorer.view": "users_access",
    "employee.purge": "users_access",
    "derived_access.create": "users_access",
    "derived_access.reactivate": "users_access",
    "derived_access.revoke": "users_access",
    "derived_access.suppress": "users_access",
    "derived_access.unsuppress": "users_access",
    "derived_access_config.activate": "users_access",
    "derived_access_config.pause": "users_access",
    "derived_access_config.emergency_rollback": "users_access",
    "derived_access_config.auto_maintenance_enabled": "users_access",
    "derived_access_config.auto_maintenance_disabled": "users_access",
    # --- Portal Invitations (2.3.0) ---
    "invitation.created": "users_access",
    "invitation.sent": "users_access",
    "invitation.send_failed": "users_access",
    "invitation.resent": "users_access",
    "invitation.revoked": "users_access",
    "invitation.entra_b2b_invited": "users_access",
    "invitation.welcome_submitted": "users_access",
    "invitation.first_login_completed": "users_access",
    "invitation.directory_refreshed": "users_access",
}


def audit_action_category(action: str) -> AuditCategory:
    return AUDIT_ACTION_CATEGORY.get(action, "users_access")
