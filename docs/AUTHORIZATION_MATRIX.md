# Authorization Matrix

Authoritative source of truth for role/relationship access, per FLOW.md §5, §13, §19. All rules are enforced server-side in `apps/api/app/services/scope.py` (`compute_scope`) — no endpoint computes its own scope logic independently.

## Roles and relationships

| Role | Storage | Scope granted |
|---|---|---|
| Portal Admin | `users.is_portal_admin = true` | Global; all actions audited |
| Client User | `user_client_assignments` row, `assignment_type=CLIENT_USER`, `status=ACTIVE` | Current employees of the assigned client(s) |
| Client Manager (client-wide) | `user_client_assignments` row, `assignment_type=CLIENT_MANAGER`, `manager_scope=CLIENT_WIDE`, `status=ACTIVE` | Current employees of the assigned client(s) |
| Client Manager (team-scoped) | `user_client_assignments` row, `assignment_type=CLIENT_MANAGER`, `manager_scope=TEAM_SCOPED`, `status=ACTIVE`, plus explicit `manager_employee_assignments` rows | Only the explicit employees listed; zero team members = zero employees, never the whole client |
| Diji CS | `user_client_assignments` row, `assignment_type=DIJI_CS`, `status=ACTIVE` | Current employees of the assigned client(s) |
| Diji BP | `employee_bp_assignments` row, `status=ACTIVE` | Only the explicitly assigned employee(s) |
| Authenticated, no relationship | A `users` row exists (provisioned on first Entra login) but no active relationship of any kind | Empty scope — visible_client_ids and visible_employee_ids are both empty sets |

A user may hold multiple relationships simultaneously (e.g. Client User for one client and Diji BP for an employee at another); `compute_scope` unions every active relationship's contribution.

## Endpoint policy

| Endpoint | Auth required | Additional check |
|---|---|---|
| `GET /health/live`, `/health/ready` | None | — |
| `GET /api/v1/me` | Authenticated | Returns the caller's own computed scope |
| `GET /api/v1/dashboard` | Authenticated | None (portal-wide announcements, not scope-sensitive) |
| `GET /api/v1/staff` | Authenticated | Server-computed scope; an optional `client_id` filter can only narrow, never widen, the caller's own scope |
| `GET /api/v1/staff/{id}` | Authenticated | 404 (not 403) for both a nonexistent id and an out-of-scope id — existence is never revealed |
| `GET /api/v1/staff/{id}/leave-balances`, `/leave-requests` | Authenticated | Identical scope check to `GET /api/v1/staff/{id}` |
| `POST`/`DELETE /api/v1/admin/view-as` | Portal Admin | Actor identity never changes; every start/end is an audit event |
| `GET /api/v1/admin/{users,clients,relationships,audit-events,sync-runs}` | Portal Admin | — |
| `POST`/`PATCH /api/v1/admin/user-client-assignments` | Portal Admin | Grant is idempotent (returns the existing active row rather than duplicating); revoke sets `status=REVOKED`, never deletes |
| `POST`/`PATCH /api/v1/admin/manager-employee-assignments` | Portal Admin | Same-client validation: the employee's current client must match the manager relationship's client, or the request is rejected (400) |
| `POST`/`PATCH /api/v1/admin/employee-bp-assignments` | Portal Admin | — |

## Test coverage (FLOW.md §13)

All 15 mandatory cases are automated in `apps/api/tests/authorization/`:

| # | Case | Test |
|---|---|---|
| 1 | Unauthenticated request → 401 | `test_matrix.py::test_case_01_*` |
| 2 | Authenticated, no relationship → empty scope | `test_matrix.py::test_case_02_*` |
| 3 | Client User cannot access another client, incl. via query param | `test_matrix.py::test_case_03_*` |
| 4 | Diji CS sees only their assigned clients | `test_matrix.py::test_case_04_*` |
| 5 | Client-wide Manager sees current client employees only | `test_matrix.py::test_case_05_*` |
| 6 | Team-scoped Manager sees only explicit team | `test_matrix.py::test_case_06_*` |
| 7 | Team-scoped Manager, empty team → zero employees | `test_matrix.py::test_case_07_*` |
| 8 | Diji BP sees only assigned employees | `test_matrix.py::test_case_08_*` |
| 9 | Revoked relationship grants no access | `test_matrix.py::test_case_09_*` |
| 10 | Admin API requires Portal Admin; non-admin → 403 | `test_matrix.py::test_case_10_*` |
| 11 | View-as is audited; actor identity never changes | `test_matrix.py::test_case_11_*` |
| 12 | Nonexistent and out-of-scope ids are indistinguishable (incl. leave endpoints) | `test_matrix.py::test_case_12_*`, `test_leave_and_dashboard.py::test_leave_endpoints_enforce_identical_scope_*` |
| 13 | Duplicate active relationship creation is idempotent | `test_matrix.py::test_case_13_*` |
| 14 | Repeated sync does not duplicate records | `../../tests/integration/test_sync.py::test_case_14_*` |
| 15 | Transient upstream failure preserves valid assignments | `../../tests/integration/test_sync.py::test_case_15_*` |

Additional Gate 5 coverage (`test_admin_relationships.py`): grant/idempotent-regrant/revoke of client relationships, same-client validation (both reject and accept paths), BP assignment grant/revoke effect on staff visibility, audit-event recording, and 403 enforcement across every new admin endpoint.

Run with: `cd apps/api && .venv/Scripts/python.exe -m pytest -q tests/authorization tests/integration` (or `pytest -q` for the full suite).
