# API Reference

The FastAPI app generates OpenAPI documentation automatically:

- Interactive docs: `GET /docs` (Swagger UI)
- Raw schema: `GET /openapi.json`

This file lists the implemented endpoint catalogue against FLOW.md §8's required list, so gaps are visible without running the server.

## Health

| Method | Path | Status |
|---|---|---|
| GET | `/health/live` | Implemented |
| GET | `/health/ready` | Implemented (checks database connectivity) |

## P0 user-facing (FLOW.md §8)

| Method | Path | Status |
|---|---|---|
| GET | `/api/v1/me` | Implemented |
| GET | `/api/v1/dashboard` | Implemented |
| GET | `/api/v1/staff` | Implemented |
| GET | `/api/v1/staff/{employee_id}` | Implemented |
| GET | `/api/v1/staff/{employee_id}/leave-balances` | Implemented |
| GET | `/api/v1/staff/{employee_id}/leave-requests` | Implemented |

Sign-in/sign-out itself is handled client-side by MSAL.js against Entra directly (no backend endpoint needed) — see `apps/web/lib/msal.ts`.

## P0 admin (FLOW.md §8)

| Method | Path | Status |
|---|---|---|
| GET | `/api/v1/admin/users` | Implemented |
| GET | `/api/v1/admin/clients` | Implemented |
| GET | `/api/v1/admin/relationships` | Implemented |
| POST | `/api/v1/admin/user-client-assignments` | Implemented (idempotent grant) |
| PATCH | `/api/v1/admin/user-client-assignments/{id}` | Implemented (revoke only — `{"status": "REVOKED"}`) |
| POST | `/api/v1/admin/manager-employee-assignments` | Implemented (same-client validated) |
| PATCH | `/api/v1/admin/manager-employee-assignments/{id}` | Implemented (revoke only) |
| POST | `/api/v1/admin/employee-bp-assignments` | Implemented |
| PATCH | `/api/v1/admin/employee-bp-assignments/{id}` | Implemented (revoke only) |
| POST | `/api/v1/admin/view-as` | Implemented |
| DELETE | `/api/v1/admin/view-as/{session_id}` | Implemented |
| GET | `/api/v1/admin/audit-events` | Implemented |
| GET | `/api/v1/admin/sync-runs` | Implemented (read-only list) |
| POST | `/api/v1/admin/sync-runs` | **Not implemented** — triggering a live sync from the API requires real BambooHR credentials, which are not yet available (FLOW.md §17); the sync orchestrator itself (`app/services/sync/orchestrator.py`) is complete and fixture-tested, only the HTTP trigger endpoint and the BambooHR-fetch-to-normalized-row glue are outstanding |

## Response conventions

- All list endpoints return a plain JSON array (no envelope/pagination wrapper yet — result sets are small enough at this stage; add pagination before result sets grow unbounded).
- Errors follow FastAPI's default `{"detail": "..."}` shape; correlation IDs are present on sync runs and audit events but not yet echoed as a response header on every request (a straightforward addition for Gate 6 hardening if required before UAT).
- `404` is used identically for "does not exist" and "exists but out of scope" on every scope-checked detail endpoint — this is deliberate (FLOW.md §13 case 12), not an omission.
