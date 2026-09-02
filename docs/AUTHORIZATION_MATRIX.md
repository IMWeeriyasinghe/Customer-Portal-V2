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
| Business Partner (derived) | `derived_access_grants` row, `kind=BUSINESS_PARTNER`, `status=ACTIVE`, `source=BAMBOOHR_REPORTS_TO` — materialised where `employees.manager_email` (BambooHR "Reports To") matches the caller's verified email. Read only when `DERIVED_ACCESS_READ_ENABLED` and the user is not quarantined. | Exactly those employees (employee-level only) — never their client, co-workers, or a second client relationship. See `docs/DERIVED_ACCESS_ROLLOUT.md`. |
| Client Manager (derived) | `derived_access_grants` row, `kind=CLIENT_MANAGER`, `manager_scope=TEAM_SCOPED`, `status=ACTIVE`, `source=BAMBOOHR_CLIENT_DETAILS` — from the BambooHR Client Details client-manager junctions. Same flag / quarantine gate. | The client + exactly the currently-linked employees (resolved live). Never client-wide, never a whole-client fallback. |
| Authenticated, no relationship | A `users` row exists (provisioned on first Entra login) but no active relationship of any kind | Empty scope — visible_client_ids and visible_employee_ids are both empty sets |

A user may hold multiple relationships simultaneously (e.g. Client User for one client and a derived Business Partner for a reporting line at another); `compute_scope` unions every active relationship's contribution.

> **Note (2026-09-02):** the former `employee_bp_assignments` table was dropped (migration `b3c4d5e6f7a8`). Business Partner is now the derived concept above. See `docs/DERIVED_ACCESS_ROLLOUT.md` for the approved business rule (BambooHR "Reports To" == Portal Business Partner) and the per-environment flag state.

## Local identity verification (dev-only)

`app/core/dev_auth.py` provides an `X-Dev-User-Email` header bypass **gated by a literal `settings.environment == "dev"` check against the server's own deployment configuration** — never a client-supplied value. It is structurally impossible to reach in uat/prod:

- `is_dev_auth_available()` returns `True` only when `ENVIRONMENT=dev` on the server itself.
- `GET /api/v1/config` truthfully reports `dev_auth_enabled` so the frontend never has to assume; the frontend's dev identity selector only renders when the backend says so.
- `GET /api/v1/dev/identities` 404s outside `dev`.
- The header never fabricates a user — it only authenticates as an already-seeded `User` row (`resolve_dev_user`); an unknown email still gets 401.
- 11 backend tests (`tests/test_dev_auth.py`, `tests/test_dev_auth_endpoint.py`) and 5 frontend tests (`__tests__/useAuth.test.tsx`) prove this safety property end-to-end, including that a stale client-side identity selection never activates dev mode if the backend reports `dev_auth_enabled=false`.

This is how every seeded role is exercised locally without a real Entra tenant — see `apps/api/scripts/smoke_test.py` for a live, non-mocked run through all of them.

## Endpoint policy

| Endpoint | Auth required | Additional check |
|---|---|---|
| `GET /health/live`, `/health/ready` | None | — |
| `GET /api/v1/config` | None | Read-only; never reveals secrets, only environment name + dev_auth_enabled |
| `GET /api/v1/dev/identities` | None (dev-only) | 404s outside a `dev` deployment |
| `GET /api/v1/me` | Authenticated | Returns the caller's own computed scope |
| `GET /api/v1/dashboard` | Authenticated | None (portal-wide announcements, not scope-sensitive) |
| `GET /api/v1/staff` | Authenticated | Server-computed scope; optional `client_id`/`q`/`limit`/`offset` can only narrow, never widen, the caller's own scope; total match count via `X-Total-Count` |
| `GET /api/v1/staff/{id}` | Authenticated | 404 (not 403) for both a nonexistent id and an out-of-scope id — existence is never revealed |
| `GET /api/v1/staff/{id}/leave-balances`, `/leave-requests` | Authenticated | Identical scope check to `GET /api/v1/staff/{id}` |
| `POST`/`DELETE /api/v1/admin/view-as` | Portal Admin | Actor identity never changes; every start/end is an audit event |
| `GET /api/v1/admin/{users,clients,employees,relationships,audit-events,sync-runs,preassignments,announcements}` | Portal Admin | — |
| `POST`/`PATCH /api/v1/admin/user-client-assignments` | Portal Admin | Grant is idempotent (returns the existing active row rather than duplicating); revoke sets `status=REVOKED`, never deletes |
| `POST`/`PATCH /api/v1/admin/manager-employee-assignments` | Portal Admin | Same-client validation: the employee's current client must match the manager relationship's client, or the request is rejected (400) |
| `POST`/`PATCH /api/v1/admin/employee-bp-assignments` | Portal Admin | — |
| `POST`/`PATCH /api/v1/admin/preassignments` | Portal Admin | PATCH only accepts `APPROVED`/`REJECTED` |
| `POST`/`PATCH`/`DELETE /api/v1/admin/announcements` | Portal Admin | Feeds directly into the public `GET /api/v1/dashboard` read path |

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

Additional coverage: `test_admin_relationships.py` (grant/idempotent-regrant/revoke of client relationships, same-client validation both paths, BP assignment grant/revoke effect on staff visibility, audit-event recording, 403 enforcement); `test_admin_more.py` (admin employees list, preassignment lifecycle, announcement CRUD, staff search/pagination never widening non-admin scope); `test_dev_auth*.py` (dev-bypass safety, see above).

Run with: `cd apps/api && .venv/Scripts/python.exe -m pytest -q` (82 passing as of this writing). For a live, non-mocked run against a real running server: `apps/api/.venv/Scripts/python.exe apps/api/scripts/smoke_test.py` (requires the API running with `ENVIRONMENT=dev` and the database seeded).
