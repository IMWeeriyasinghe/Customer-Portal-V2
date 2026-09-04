"""
Classifies a stored AuditEvent.action string as "operational" or "security"
for the operational_audit.view / security_audit.view permission split
(architecture plan §7).

Deny-by-default: an action not in the explicit operational allowlist is
"security" - a newly added audit action is security-only until a reviewer
explicitly promotes it here. This is a static map keyed on the stable,
namespaced action strings already used throughout app/services/audit.py call
sites - never inferred from the action string's shape.
"""
from typing import Literal

AuditActionClass = Literal["operational", "security"]

# Sync execution, scheduler health, verification and reconcile RESULTS only -
# no identity, access, impersonation or configuration event belongs here.
# Configuration/emergency-control changes to derived access
# (derived_access_config.activate/.pause/.emergency_rollback/
# .auto_maintenance_enabled/.auto_maintenance_disabled) are deliberately
# EXCLUDED - security-only, even though they're derived-access-adjacent
# (confirmed decision).
OPERATIONAL_AUDIT_ACTIONS: frozenset[str] = frozenset(
    {
        "sync_run.trigger",
        "derived_access.verify",
        "derived_access_config.reconcile_all",
    }
)


def audit_action_class(action: str) -> AuditActionClass:
    return "operational" if action in OPERATIONAL_AUDIT_ACTIONS else "security"
