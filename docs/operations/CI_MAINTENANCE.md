# CI maintenance

**Status:** open. This is separate from v2.26.0. It was required before UAT, but the owner approved a one-time exception for v2.26.0 (see below). **It is still not resolved.** Nothing here has been changed. Do not change billing, integrations or repository settings without approval from their owner.

## The problem

GitHub Actions has **never run in this repository**. On 2026-12-01, GitHub showed 0 runs, even though Actions was enabled for all actions and the `CI` workflow was active. PRs #134, #135 and #136 had no checks. Closing and reopening #136 once did not start a run. "Ready to merge" on a PR only means there are no conflicts. **It does not mean CI passed.**

v2.26.0 was deployed to DEV under a **one-time exception** for that release and PR #136.

On 2026-12-01 the owner approved a second **one-time, release-specific exception** for v2.26.0 (`7cca0fd`) in UAT and Production, including the "before UAT" requirement above. They acknowledged that no Actions run exists, remote CI has not passed, there are 84 Ruff errors and 16 backend failures, and 17 excluded tests have unknown results. v2.26.0 was deployed to UAT and Production that day.

**Neither exception changes the rule that CI must pass. They do not apply to any later release.** The next release to UAT or Production needs passing CI or a new, explicit decision by the owner.

## Investigation 2026-12-11 (v2.28.0, PR #141)

Evidence gathered with the repository owner's existing `gh` login (scopes `repo`, `workflow`, `gist`, `read:org`):

- Repository: private, owned by a personal account, default branch `main`, not archived, not disabled, not a fork.
- Actions: `enabled: true`, `allowed_actions: all`; default workflow permissions `read`. `CI` workflow (id 345820915) is `active`
  and present, byte-identical, on `main`, `develop` and the PR branch. It is valid YAML, a regular file (mode 100644), ASCII,
  with no BOM, CR or tab characters. Its triggers are `pull_request` (all branches) and `push` to `main`/`develop`.
- No commit message on any branch contains a skip-CI marker.
- GitHub records the events: `PushEvent`s to `develop` (2026-12-02) and to the PR branch, and a `PullRequestEvent`
  (2026-12-10). Yet `actions/runs` has `total_count: 0`, for this workflow and for the repository overall.
- githubstatus.com: Actions and Pull Requests operational.
- **Not account billing:** another private repository on the same account, pushed by the same user, has a `ci.yml` and
  ran Actions successfully between 2026-09-11 and 2026-10-20, a period in which this repository still had 0 runs.
  So private-repository Actions worked for the account while this repository produced none.
- Attempted fix: the workflow was disabled and re-enabled through the API, and PR #141 was closed and reopened.
  Still 0 runs. A new commit was pushed to the PR branch afterwards (this one).
- **Fixed (repository layer):** re-applying the repository Actions policy (`PUT /repos/.../actions/permissions` with the same
  values, `enabled=true`, `allowed_actions=all`) made GitHub create the repository's first ever run, 48720249812.
- **Remaining (account layer, owner only):** both jobs were not started: "recent account payments have failed or your
  spending limit needs to be increased". Fix in the account's Billing & plans settings, then re-run.
- Render: a `render` GitHub App check suite is queued on each head commit. The repository has no `render.yaml`, no
  webhooks, no environments and no deployments; the portal is hosted on Azure. It does not gate merging (branch
  protection is unavailable on this plan). Its owner and purpose are still unknown; it was not changed.

## To investigate

The cause is not known. These are things to check, not findings:

| Item | What to check | Who |
|---|---|---|
| Billing and usage limits | Whether payment, a spending limit or included minutes stop workflows in this private repository. Not checked yet. | GitHub account owner |
| Account and repository settings | Whether an account restriction or Actions policy stops `pull_request` and `push` events | GitHub account owner |
| Branch protection | The current plan does not offer it for this private repository, so GitHub cannot require CI before merging | GitHub account owner |
| **Render** | Commits `ebd7512` and `983f7aa` each have a queued check suite from the `render` app. GitHub shows no deployments, and the checks on `983f7aa` found no check runs. The repository has no `render.yaml`. What happens inside Render cannot be seen from here. Find out who owns the integration, what it can access, whether it is needed, and whether it builds or hosts anything. **Do not remove it until its owner agrees.** | Repository owner and the integration's owner |

## CI would fail even if it ran

| Item | Known state | Needed |
|---|---|---|
| Ruff | **84 existing errors**, so the first backend check fails | A separate clean-up |
| Backend tests | **16 fail locally**, and all were in the 17-failure v2.25.5 baseline. Names are below. | Find each cause. Some may come from the local setup, so CI results could differ. |
| Tests not run locally | **17 tests** are skipped, because they use the local `dev.db` or write to the real `data/` folder. CI would run them, and their results there are unknown. | Make them use temporary data, then run them all |
| Dashboard and Leave tests | T1: some tests can fail when the computer is busy | Remove the timing problem |
| Browser tests | 13 failed locally: 11 from the baseline, plus D10 and T2. CI does not run browser tests. | Decide whether it should |

<details><summary>The 16 backend failures</summary>

- `authorization/test_calendar.py`: `test_visible_to_a_user_with_no_client_relationship`
- `authorization/test_client_classification.py`: `test_leave_endpoints_agree_with_the_classifier`
- `authorization/test_derived_access_scope.py`: `test_staff_leave_and_photo_endpoints_are_scoped_by_a_bp_grant`
- `authorization/test_employee_number_api.py`: `test_team_balances_and_recent_requests_expose_employee_number`
- `authorization/test_leave_client_resolution.py`: 2 tests whose names start with `test_recent_requests_`
- `authorization/test_leave_employee_driven_balances.py`: `test_employee_with_leave_requests_but_no_snapshot_appears_in_both_endpoints`
- `authorization/test_leave_team_endpoints.py`: 3 tests starting with `test_falls_back_to_`, `test_has_photo_reflects_employee_photo_url` and `test_recent_requests_computes_inclusive_duration_days`
- `test_azure_sql_connection.py`: `test_make_engine_attaches_listener_only_for_mssql_url`
- `test_live_bamboo_sync_cli_safety.py`: `test_unsafe_target_path_rejects_outside_the_repository`
- `test_scheduler.py`: 2 tests whose names start with `test_scheduled_sync_`

</details>

## Done when

1. CI starts by itself for a pull request and a push to `develop`.
2. Every step passes, without skipping or hiding failures just to get a pass.
3. Someone has reviewed who owns Render, what it can access and whether it is needed.
4. The rule that CI must pass is enforced. If GitHub cannot do this, agree a manual check and write it down.
5. Git branches match the release process: see below.

## Release-process reconciliation

v2.26.0 was promoted to UAT and Production from `develop`, with the owner's approval, rather than from `main`. `main` is still at `2ba9757`, behind `develop`. The release tag `v2.26.0` still says "DEV validation only"; it was deliberately left unchanged, and the later approval is recorded in the `uat-2.26.0` and `prod-2.26.0` tags and in `docs/releases/ENVIRONMENT_RELEASES.md`.

| Item | Needed |
|---|---|
| `main` behind `develop` | Bring `main` up to the released commit through a reviewed pull request, so it is again the release baseline |
| Release tags | Agree whether future `vX.Y.Z` tags are created only after UAT and Production approval, so their messages stay accurate |
| Exceptions | Record any future exception in this file and in the release register before deploying |

