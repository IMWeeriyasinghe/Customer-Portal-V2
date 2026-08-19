# Dashboard visibility matrix (UAT Round 3 §4/§6a)

`GET /api/v1/dashboard` is not uniformly "portal-wide" or uniformly
"scoped" — this table is the explicit, field-by-field record of which is
which, per the UAT Round 3 brief's requirement to document and test the
boundary rather than leave it implicit in code.

| Field | Scope | Why |
|---|---|---|
| `dashboard.hero` / `dashboard.news` (announcement content) | **Global** — identical for every authenticated user, admin or not | Legacy Dashboard hero/news feed is genuine portal-wide editorial content (confirmed in Gate-0), not per-client data. `read_dashboard()` (`app/api/v1/dashboard.py`) depends only on `get_current_user`, never `Scope`. |
| `/me`'s `visible_client_count` | **Scoped** to the effective user (real identity, or the View-As target when a valid session header is presented) | Always derived from `Scope`/`compute_scope()`. |
| `/me`'s `visible_employee_count` | **Scoped**, same as above | Same. |
| `/me`'s `client_scope_kind` | **Scoped** — derived from the effective user's actual role/assignment type (`app/api/v1/me.py::_client_scope_kind`), never from raw relationship count | See §4's Client-Manager-with-2-clients regression test. |
| `/me`'s `client_relationships` | **Scoped** to the effective user's own real relationships | `compute_scope()` never returns another user's relationships. |
| `/me`'s `viewing_as` | **Request-scoped**: non-null only when *this specific request* carried a valid, active `X-View-As-Session` header | A browser tab that never received the session key gets `viewing_as: null` even while the admin has an active session in another tab — this is the session-binding guarantee (UAT Round 3 §6). |
| Dashboard role-aware quick-access cards (`DashboardView.tsx`'s `SummaryCard`s) | **Scoped** — sourced from `/me`, never from the global dashboard payload | A Client User/Client Manager never sees a portal-wide client-count card; Diji CS sees "Assigned Clients" (never labeled as a portal-wide total); Diji BP sees no client-count card at all. |

## Per-role summary (client-count card)

| `client_scope_kind` | Role | Card shown? | Label |
|---|---|---|---|
| `all` | Portal Admin | Always | "Total clients" |
| `assigned` | Diji CS | Always | "Assigned Clients" |
| `client` | Client User / Client Manager | Only when count ≠ 1 (no redundant "1 total client" card) | "Client(s) you have access to" |
| `employee` | Diji BP | Never (zero client relationships by definition) | — |

Verified live via Playwright screenshot capture (UAT Round 3 Gate 7/8) at
all 5 roles × all 5 required breakpoints — see the Round 3 delivery
report for the screenshot inventory and review notes.

## Multi-client privacy scoping (UAT Round 3 §7 sweep)

Re-confirmed this round (not just carried forward from Gate-0) against
the new classification (`Client.classification`) and View-As
(`get_effective_user`) code paths, since both touch the same
`Client`/`Scope` surfaces:

| Surface | Scoping mechanism | Re-verified this round |
|---|---|---|
| `GET /api/v1/staff`, `/staff/{id}` | `Scope.visible_employee_ids` / `visible_client_ids`, intersected server-side | `tests/authorization/test_client_classification.py`, `tests/authorization/test_view_as.py` |
| `GET /staff/{id}/photo` | Same scope check as detail (`_require_visible_employee`) | Unchanged this round; existing tests still pass |
| `GET /leave/team-balances`, `/leave/recent-requests` | `_scoped_employee_ids()` + client-id filter, same `Scope` | `test_client_classification.py`'s leave-endpoint assertions |
| Assigned Team / Leave client filters (`Combobox` options) | Always derived from already-fetched, already-scoped in-memory rows — never a new unscoped fetch | Confirmed via the `Combobox` rollout audit (§5) |
| `GET /api/v1/dashboard` | See table above | N/A (global by design) |
| Analytics (`LeaveView.tsx`'s `AnalyticsSection`) | Computed client-side from the same two already-scoped Leave bulk endpoints | No new endpoint/scope surface introduced |
| View-As (`GET /api/v1/staff` etc. under an active session) | `get_effective_user` substitutes the target only when the session-key header matches; `Scope` computed for the target's own real relationships, never widened | `tests/authorization/test_view_as.py` — 8 required role targets + the explicit session-binding regression case |

No response anywhere returns data outside the caller's (or, during
View-As, the effective user's) authorized scope. A multi-client
employee's relationships remain intersected with the caller's own scope
in every one of the surfaces above (`visible_client_relationships_for_employee`,
unchanged this round except for the added `classification` field).
