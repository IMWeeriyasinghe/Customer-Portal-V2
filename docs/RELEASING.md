# Releasing — version governance

## One canonical source

The repo-root **`VERSION`** file is the single source of truth for the product's
semantic version. Everything else derives from it:

- API: `Settings.app_version` defaults to `VERSION` (`apps/api/app/core/config.py`),
  reported by `GET /api/v1/version`.
- Web: the deploy passes `NEXT_PUBLIC_APP_VERSION` = the value in `VERSION` at
  the deployed commit; shown by `VersionFooter` / the Management Overview.
- The Alembic migration head is **independent** and is reported separately by
  `/api/v1/version` (`migration`). Never derive one from the other.

Displayed everywhere as **`v<version> · <ENV> · <short-sha>`**, e.g.
`v2.2.0 · PROD · 805b2be` (the existing `shortVersionLabel()` in
`apps/web/lib/config.ts`).

## Format — strict 3-part SemVer

`MAJOR.MINOR.PATCH` (e.g. `2.2.0`). **Never** a 4-part `2.1.1.1` — the Git SHA
and build id already identify an individual build precisely.

| Part | When | Example |
|---|---|---|
| **PATCH** | only backward-compatible bug fixes since the last release | `2.1.1 → 2.1.2` |
| **MINOR** | any new backward-compatible functionality (endpoint, field, feature, additive migration) | `2.1.1 → 2.2.0` |
| **MAJOR** | a breaking / fundamentally incompatible change **AND** owner approval | `2.x.x → 3.0.0` |

**MAJOR never leaves `2` without the owner's explicit approval.** The guard
(below) blocks a MAJOR bump unless a committed `RELEASE_APPROVAL` file at the
repo root contains the line `APPROVE-MAJOR-<newversion>`.

## Workflow

1. **Release PR** — the PR that merges a batch of user-facing changes to
   `develop` for a Dev release. In that PR:
   - Edit `VERSION` to the new number per the table above.
   - Label the PR `release:patch` / `release:minor` / `release:major`.
   - Summarise the user-facing changes in `docs/ENVIRONMENT_RELEASES.md`.
2. **Guard** — `python scripts/check_version.py --expect <patch|minor|major>` runs
   in the PR check and again pre-deploy. It:
   - rejects a non-SemVer or 4-part version;
   - rejects a skipped bump (`2.1.1 → 2.3.0`) or a decrement;
   - rejects a MAJOR bump without `RELEASE_APPROVAL`;
   - warns (does not fail) if `VERSION` is unchanged but source changed — that
     is the normal case for a **re-deploy** or an **environment promotion** of
     the same release.
3. **Generate once, promote unchanged** — the version string is set once for the
   release and the **exact same** string is deployed to Dev → UAT → Prod. A
   re-deploy or a promotion never re-increments it. The deploy step runs
   `check_version.py --deploy-target <env> --deployed-version <version live on
   the env below>` to refuse per-environment drift.
4. **Tag** — on a successful Prod release, tag `v<version>` at the released
   commit. `check_version.py` uses the newest `v*` tag as "the last release".

## Rollback / hotfix

- **Rollback**: redeploy the previous release commit. Its `VERSION` file carries
  the previous number, so `/api/v1/version` reports the rolled-back version with
  no manual edit. Record the rollback as a new `ENVIRONMENT_RELEASES.md` row.
- **Hotfix**: branch from the released tag, fix, bump **PATCH**, release through
  Dev → UAT → Prod like any release.

## Conventional Commits

Encouraged for changelog quality; **not enforced** and **not** the version
source. The `VERSION` file + the release PR is the mechanism.
