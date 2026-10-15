# API Reference

The FastAPI app generates OpenAPI documentation automatically:

- Interactive docs: `GET /docs` (Swagger UI)
- Raw schema: `GET /openapi.json`

This file lists the implemented endpoint catalogue against FLOW.md §8's required list, so gaps are visible without running the server.

## Health / meta

| Method | Path | Status |
|---|---|---|
| GET | `/health/live` | Implemented |
| GET | `/health/ready` | Implemented (checks database connectivity) |
| GET | `/api/v1/config` | Implemented — unauthenticated; reports `environment` and `dev_auth_enabled` so the frontend never has to assume dev mode |
| GET | `/api/v1/dev/identities` | Implemented — dev-only, 404s outside `ENVIRONMENT=dev`; lists seeded identities for the local role selector |

## P0 user-facing (FLOW.md §8)

| Method | Path | Status |
|---|---|---|
| GET | `/api/v1/me` | Implemented |
| GET | `/api/v1/dashboard` | Implemented |
| GET | `/api/v1/staff` | Implemented — optional `client_id`, `q` (search), `limit`/`offset` (pagination, `X-Total-Count` header) |
| GET | `/api/v1/staff/{employee_id}` | Implemented |
| GET | `/api/v1/staff/{employee_id}/leave-balances` | Implemented |
| GET | `/api/v1/staff/{employee_id}/leave-requests` | Implemented |

Sign-in/sign-out itself is handled client-side by MSAL.js against Entra directly (no backend endpoint needed) — see `apps/web/lib/msal.ts`. Locally, `X-Dev-User-Email` substitutes for a real token when `ENVIRONMENT=dev` (see `docs/architecture/AUTHORIZATION_MATRIX.md`).

## P0 admin (FLOW.md §8)

| Method | Path | Status |
|---|---|---|
| GET | `/api/v1/admin/users` | Implemented |
| GET | `/api/v1/admin/clients` | Implemented |
| GET | `/api/v1/admin/employees` | Implemented — global list (admin is not scope-filtered), used to populate team-member/BP-assignment pickers |
| GET | `/api/v1/admin/relationships` | Implemented |
| POST | `/api/v1/admin/user-client-assignments` | Implemented (idempotent grant; `manager_scope` required/used only for `CLIENT_MANAGER`) |
| PATCH | `/api/v1/admin/user-client-assignments/{id}` | Implemented (revoke only — `{"status": "REVOKED"}`) |
| POST | `/api/v1/admin/manager-employee-assignments` | Implemented (same-client validated) |
| PATCH | `/api/v1/admin/manager-employee-assignments/{id}` | Implemented (revoke only) |
| POST | `/api/v1/admin/employee-bp-assignments` | Implemented |
| PATCH | `/api/v1/admin/employee-bp-assignments/{id}` | Implemented (revoke only) |
| GET | `/api/v1/admin/preassignments` | Implemented |
| POST | `/api/v1/admin/preassignments` | Implemented (idempotent per email; status starts `PENDING`) |
| PATCH | `/api/v1/admin/preassignments/{id}` | Implemented — accepts `APPROVED`/`REJECTED` |
| GET | `/api/v1/admin/announcements` | Implemented — admin view shows every announcement regardless of active/date-window status |
| POST | `/api/v1/admin/announcements` | Implemented |
| PATCH | `/api/v1/admin/announcements/{id}` | Implemented (partial update) |
| DELETE | `/api/v1/admin/announcements/{id}` | Implemented |
| POST | `/api/v1/admin/view-as` | Implemented |
| DELETE | `/api/v1/admin/view-as/{session_id}` | Implemented |
| GET | `/api/v1/admin/audit-events` | Implemented |
| GET | `/api/v1/admin/sync-runs` | Implemented (read-only list) |
| POST | `/api/v1/admin/sync-runs` | **Not implemented** — triggering a live sync from the API requires real BambooHR credentials, which are not yet available (FLOW.md §17); the sync orchestrator itself (`app/services/sync/orchestrator.py`) is complete and fixture-tested, only the HTTP trigger endpoint and the BambooHR-fetch-to-normalized-row glue are outstanding |

## Response conventions

- All list endpoints return a plain JSON array; `GET /api/v1/staff` additionally reports total match count via the `X-Total-Count` response header when `limit`/`offset` are used.
- Every response carries an `X-Correlation-Id` header (generated if the caller didn't supply one) via `app/core/middleware.py`.
- Validation errors (422) use a consistent `{"detail": "Request validation failed", "errors": [...]}` shape rather than FastAPI's bare errors list.
- Other errors follow `{"detail": "..."}`.
- `404` is used identically for "does not exist" and "exists but out of scope" on every scope-checked detail endpoint — this is deliberate (FLOW.md §13 case 12), not an omission.
