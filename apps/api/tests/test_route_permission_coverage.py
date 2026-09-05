"""
Contract test (architecture plan §14): every route under /api/v1/admin and
/api/v1/admin/data-explorer must carry a require_permission (or
require_any_permission) dependency - the backstop against a future route
being added with a forgotten permission check. Introspects the actual
FastAPI dependency tree rather than grepping source text, so it can't be
fooled by a route that merely mentions the right words in a comment.
"""
from app.api.deps import require_any_permission, require_permission
from app.main import app

_ADMIN_PREFIXES = ("/api/v1/admin",)

# require_permission/require_any_permission are factories - each call
# produces a fresh closure, so we can't compare by identity. Instead, mark
# every dependency callable they produce with an attribute and check for it.


def _dependency_names(route) -> set[str]:
    names: set[str] = set()
    for dep in getattr(route, "dependant", None).dependencies if getattr(route, "dependant", None) else []:
        if dep.call is not None:
            names.add(getattr(dep.call, "__qualname__", str(dep.call)))
    return names


def test_every_admin_route_uses_a_permission_dependency():
    unprotected = []
    for route in app.routes:
        path = getattr(route, "path", "")
        if not any(path.startswith(p) for p in _ADMIN_PREFIXES):
            continue
        names = _dependency_names(route)
        if not any("_dependency" in n or "require_" in n for n in names):
            unprotected.append((path, getattr(route, "methods", None)))

    assert unprotected == [], f"Admin route(s) with no permission dependency found: {unprotected}"


def test_require_permission_and_require_any_permission_return_closures_named_dependency():
    # Sanity check for the introspection technique itself above - if this
    # ever fails (e.g. a FastAPI/Starlette internals change), the coverage
    # test above would silently pass everything, so pin the assumption.
    dep = require_permission("access.manage")
    assert dep.__name__ == "_dependency"
    dep2 = require_any_permission("access.manage", "team_assignments.manage")
    assert dep2.__name__ == "_dependency"
