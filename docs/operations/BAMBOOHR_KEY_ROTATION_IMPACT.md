# BambooHR API key: rotation impact assessment

**Status:** assessment only. Nothing has been rotated or changed, and this document contains no key values. Rotation
needs separate approval.

## Why this was written

During v2.26.0 development, some local Help scoring and coverage scripts ran without the safe launcher. Importing the
app loaded `apps/api/.env`, so a live BambooHR key was in those processes' memory.

| What we know | What we do not know |
|---|---|
| The scripts were written to print only guide and control data. | Whether anything else on the computer read the memory of those processes. |
| A later check of the same Help imports, with connections blocked, saw no connection attempts. | Whether any earlier run tried to connect. That check cannot show this. |
| The Help scripts now stop if they try to open a `.env` file. | Whether the local key is the same as any environment's key. Values were not compared. |

**There is no evidence that the key was exposed, but exposure has not been ruled out.**

## Where it is used

Checked on 2026-12-01 by searching the repository and reading Azure setting **names** only. For each setting, the query
also returned whether its value is a Key Vault reference, but never the value.

| Place | Reference | Effect of rotation |
|---|---|---|
| DEV API | `BAMBOO_API_KEY`, a Key Vault reference. No deployment slots. | BambooHR sync, scheduled or manual |
| UAT API | The same. No deployment slots. | The same |
| PROD API | The same. No deployment slots. | The same, **including live data** |
| Local computers | `apps/api/.env`, if present | Local operator scripts that use the key |
| Code | `app/core/config.py`, `app/integrations/bamboo/source.py`, `app/services/scheduler.py`, `app/api/v1/admin.py`, `apps/api/scripts/live_bamboo_sync.py`, `apps/api/scripts/_employee_number_preview_report.py` | No code changes expected. They read the same setting. |
| Infrastructure and docs | `infra/resources.bicep`, `infra/POST_DEPLOY_RBAC*.md`, `docs/operations/DEPLOYMENT_RUNBOOK.md` | Check whether the steps need updating |

`BAMBOO_COMPANY_DOMAIN`, `ENABLE_BAMBOO_SYNC_WRITES` and `BAMBOO_SYNC_SCHEDULER_ENABLED` also exist in all three
environments, and DEV also has `BAMBOO_SYNC_INTERVAL_HOURS`. These are not keys and would not change. Their values
were not read.

## Check before rotating

1. **Are the keys shared?** Find out whether the environments and local computers use one key or several, and whether
   they share a Key Vault secret. This affects how many places change at once.
2. **Does anything else use the key?** The repository and these three apps cannot show this. Ask the BambooHR
   administrator to check other apps, integrations and reports, including DijiOne. **No link to any other app has been
   found or ruled out.**
   The release record also lists a resource group outside this system, `rg-dt-customer-portal-bamboo-sync-prod`. Its
   name suggests that it might use BambooHR. Ask its owner. It was not accessed for this assessment.
3. **Whose BambooHR user is it?** The new key needs the same access, or syncs could miss data.
4. **Can both keys work for a while?** If not, syncs will fail from when the old key is revoked until each app uses the
   new one.

## Main risks

- **Failed syncs:** portal data and access that comes from BambooHR could become out of date.
- **Missing data:** a key with less access could still work but return less data. Check record counts, not just whether
  the sync succeeds.
- **Delayed update:** apps may keep using the old secret until their Key Vault reference refreshes or they restart. Find
  out which applies before revoking the old key.
- **Timing:** syncs start at 00:00, 06:00, 12:00 and 18:00 UTC. Do not change the key or restart an app near those times.

## Suggested order, if approved

1. Complete the checks above, then agree a time and who can stop or undo the change.
2. Create a new key with the same access. Keep the old one working, if BambooHR allows it.
3. Update DEV. Confirm that it uses the new key, run a **dry run** and compare record counts. If a secret is shared, all
   the apps that use it change together, so plan that as one change.
4. Repeat in UAT, then in PROD, each with its own approval. Watch the next scheduled sync each time.
5. Update any approved local copies securely. Remove copies that are not needed.
6. Once everything uses the new key, revoke the old one. Check the next sync in each environment.

**To undo it:** before the old key is revoked, restore the previous secret version and confirm that the app is using it.
After it is revoked, it cannot be restored, so a new key is needed.

## Recommendation

Plan a rotation. It is the only way to make any copy of the current key useless. With no evidence of exposure, finish
the checks first, because rushing could interrupt live syncs. **If there is any sign of misuse, treat it as an incident
and rotate the key immediately.**
