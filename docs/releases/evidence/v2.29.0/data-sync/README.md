# v2.29.0 — Data Synchronisation overview (CP-01) screenshots

Captured 2026-12-11 on a local machine only: API through `scripts/help_safe.py` on a fresh SQLite database
(`seed_dev.py` data plus **synthetic** `sync_runs` / `sync_locks` rows), Next dev server on port 3100, dev identity
`admin@dijitalteam.example`. No BambooHR, Azure or cloud database was contacted. The scheduler itself stayed
disabled (help_safe enforces it); only the `/admin/sync-status` endpoint's settings were overridden per state to
show the enabled schedules. Browser time zone: Asia/Colombo (UTC+05:30), so local times differ from the UTC in
brackets. Each image was inspected individually.

| File | State |
|---|---|
| `01-paused.png` | Scheduler off: "Automatic synchronisation paused", "Next refresh: Not scheduled", configured slots shown for reference |
| `02-six-hourly.png` | UAT-style `0,6,12,18` / `0`: "Every 6 hours at 00:00, 06:00, 12:00 and 18:00 UTC", countdown to 12:00 UTC |
| `03-thirty-minute.png` | Production-style `*` / `0,30`: "Every 30 minutes", countdown to the next half hour |
| `04-running.png` | A manual live run in progress (RUNNING row + held `bamboo_sync` lock) |
| `05-failed.png` | Latest scheduled run FAILED (synthetic error text); last successful refresh is the earlier live run |
| `06-delayed.png` | The 06:00 UTC slot passed > 15 min ago with no scheduled run: delayed warning |

Known local-only artefact: the existing history table renders SQLite's naive timestamps as local time (e.g. 7:18 am
vs. the overview's 12:48 pm (07:18 UTC)). Azure SQL returns offset-aware values, so DEV/UAT/Prod are not affected;
the new overview normalises every timestamp to UTC with a `Z` suffix.
