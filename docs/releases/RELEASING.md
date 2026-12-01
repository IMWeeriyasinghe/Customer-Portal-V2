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

## Release classification — the explicit mechanism

The bump size (`patch` / `minor` / `major` / `none`) is **not** decided ad hoc
at deploy time. It comes from one committed source, in priority order:

1. `--expect <patch|minor|major|none>` on the guard (wire it from a **required
   release-PR label** `release:patch` / `release:minor` / `release:major` in
   CI), **or**
2. the `classification` field of a committed repo-root **`RELEASE_MANIFEST`**
   (JSON): `{"version": "2.2.0", "classification": "minor", "notes": "…"}`.

Whichever is used, `check_version.py` asserts the `VERSION` file's actual delta
from the last `vX.Y.Z` tag matches that classification. `check_version.py
--compute [--from-manifest]` prints the next version the classification
implies, so an operator/CI can `python scripts/check_version.py --compute
--from-manifest > VERSION` rather than hand-editing.

## Workflow

1. **Release PR** — the PR that merges a batch of user-facing changes to
   `develop` for a Dev release. In that PR:
   - Set the classification: label the PR `release:<size>` **and/or** commit a
     `RELEASE_MANIFEST` with `"classification"`.
   - Set `VERSION` — either hand-edit per the table above, or
     `python scripts/check_version.py --compute --from-manifest > VERSION`.
   - Summarise the user-facing changes in `docs/releases/ENVIRONMENT_RELEASES.md`.
2. **Guard** — `python scripts/check_version.py --from-manifest` (or `--expect
   <size>`) runs in the PR check and again pre-deploy. It:
   - rejects a non-SemVer or 4-part version (`2.1.1.1`);
   - rejects a skipped bump (`2.1.1 → 2.3.0`) or a decrement;
   - rejects a MAJOR bump without `RELEASE_APPROVAL` (`APPROVE-MAJOR-<version>`);
   - fails if the manifest classification contradicts the actual `VERSION`
     delta;
   - warns (does not fail) if `VERSION` is unchanged but source changed — the
     normal case for a **re-deploy** or an **environment promotion** of the
     same release.
3. **Generate once, promote unchanged** — the version string is set once and
   the **exact same** string is deployed Dev → UAT → Prod. A re-deploy or a
   promotion never re-increments it. The deploy step runs
   `check_version.py --deploy-target <env> --deployed-version <version live on
   the env below> --api-version <built API version> --frontend-version <built
   frontend version>` to refuse per-environment **and** frontend/API build
   drift.
4. **Tag** — cut an annotated `v<version>` tag at the released commit.
   `check_version.py --check-tag pre` (in the release PR) refuses if the tag
   already exists; `--check-tag post` (at deploy) requires it and warns if it
   is not at `HEAD`. `check_version.py` uses the newest `v*` tag as "the last
   release" for classification.

## Help Centre releases

- Guide, assistant and tour content comes from the API. **Deploy the API before the web app** when a release needs
  both, starting with v2.26.0. Make sure the API package includes every image in `app/help_centre/assets/`.
- Before release, review the Help impact (`docs/help/AUTHORING.md`), the coverage check, and the assistant's accuracy
  result.
- After deployment, check that old `/docs/screenshots/*` addresses return 404 and that images under
  `/api/v1/help/assets/` need sign-in.
- **Never roll the web app back to v2.25.5 or earlier.** That would make old guide images, including one with personal
  details, public again. Fix forward instead.

## Rollback / hotfix

- **Rollback**: redeploy the previous release commit. Its `VERSION` file carries
  the previous number, so `/api/v1/version` reports the rolled-back version with
  no manual edit. Record the rollback as a new `ENVIRONMENT_RELEASES.md` row.
- **Hotfix**: branch from the released tag, fix, bump **PATCH**, release through
  Dev → UAT → Prod like any release.

## Conventional Commits

Encouraged for changelog quality; **not enforced** and **not** the version
source. The `VERSION` file + the release PR is the mechanism.
