# v2.30.0 — Compact Data Synchronisation overview screenshots

Captured 2026-12-11 on a local machine only. API through `scripts/help_safe.py` on a fresh SQLite database
(`seed_dev.py` + `seed_help_examples.py`), port 8022; Next dev server on port 3100 (the help-safe CORS origin);
dev identity `admin@dijitalteam.example`. No BambooHR, Azure or cloud database was contacted; the scheduler stayed
disabled (help_safe enforces it).

Each state is **synthetic**: the browser's responses for `GET /admin/sync-status` and `GET /admin/sync-runs` were
replaced (Playwright route) with synthetic JSON in the exact API shape, so each schedule (paused, `*`/`0,30`,
`0,6,12,18`/`0`) and run state can be shown without changing server configuration. Error text is the server
sanitiser's fixed summary wording. Browser time zone: Europe/London (UTC+00:00 in December).

| File | What it shows |
|---|---|
| `01-paused.png` | Scheduler off: "Automatic synchronisation paused", Refresh frequency "Paused", Next refresh "Not scheduled" (no countdown, no progress bar), history below |
| `02-active-30-minute.png` | "Every 30 minutes", last successful refresh, live countdown with cycle progress bar, status "On schedule" |
| `03-active-6-hour.png` | "Every 6 hours", countdown to 18:00 UTC with progress bar |
| `04-diagnostics-expanded.png` | Diagnostics opened by the user: last attempted, last dry run, historical last failure marked "Historical - later runs completed successfully", configured schedule |
| `05-running.png` | "Running now", detail "Live · Manual run in progress since …", Current activity "Running" |
| `06-failed.png` | Active failure: "Last run failed" with the sanitised summary, Health "Failing", Diagnostics auto-expanded, failed history row with summary |
| `07-delayed.png` | Delayed 12:00 UTC slot, Health "Delayed", Diagnostics auto-expanded |
| `08-history-below-overview.png` | 1440×1300: compact overview with run history (incl. a failed row with summary) fully visible below |
| `09-tablet-820.png` | 820 px full page, failed state: hero metrics in three columns, secondary metrics in two |
| `10-mobile-390.png` | 390 px full page: hero metrics stacked, history below |

Help Centre figure `apps/api/app/help_centre/assets/data-sync.png` was regenerated separately with the standard
`e2e/help_screenshots.spec.ts` capture (real local API, scheduler paused).
