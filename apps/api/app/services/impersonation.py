"""
View-As target containment (architecture plan §9): impersonation.use is
necessary but not sufficient. A target is selectable only when its complete
effective visibility is contained within the operator's own.

Deliberately takes plain Scope objects + a couple of precomputed facts,
rather than DB/User arguments - callers (admin.py's list_view_as_candidates
and start_view_as) already compute scopes for other reasons (eligibility,
represented counts); this keeps that work from being duplicated.
"""
import uuid

from app.services.scope import Scope


def can_impersonate(
    *,
    operator_scope: Scope,
    target_scope: Scope,
    target_holds_function_role: bool,
    bench_client_ids: set[uuid.UUID],
) -> bool:
    # 0. v2.28.0 (CP-02) Back of House axis, checked before everything -
    #    even an unrestricted operator: a target who can see an employee the
    #    operator's exclusion hides would widen the operator's view.
    if operator_scope.excluded_employee_ids - target_scope.excluded_employee_ids:
        return False
    # 1. An unrestricted operator (portal_administrator role / is_portal_admin
    #    shim) covers everything - including another admin, matching today's
    #    behaviour (Portal-Admin-to-Portal-Admin View-As stays allowed: it
    #    never grants MORE than the target's own real scope).
    if operator_scope.unrestricted:
        return True
    # An unrestricted TARGET is only reachable by an unrestricted operator.
    if target_scope.unrestricted:
        return False

    # 2. All-clients axis: a target with org_wide_viewer-style breadth needs
    #    an operator with at least the same breadth.
    if target_scope.all_clients_read and not operator_scope.all_clients_read:
        return False

    # 3. Internal-bench axis.
    target_has_bench = bool(target_scope.visible_client_ids & bench_client_ids)
    operator_has_bench = bool(operator_scope.visible_client_ids & bench_client_ids)
    if target_has_bench and not operator_has_bench:
        return False

    # 4/5. Client + employee axes - skipped when the operator already covers
    #      every non-bench external client (all_clients_read), since that
    #      already implies containment for both.
    if not operator_scope.all_clients_read:
        if not target_scope.visible_client_ids <= operator_scope.visible_client_ids:
            return False
        if not target_scope.visible_employee_ids <= operator_scope.visible_employee_ids:
            return False

    # 6. Privilege axis: a target holding ANY function role is only
    #    reachable by an unrestricted operator (already returned True above).
    if target_holds_function_role:
        return False

    return True
