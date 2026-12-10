# Maintaining the Help Centre and Portal Assistant

The Help Centre, its search, the Portal Assistant, contextual help and guided tours all use the content in
`apps/api/app/help_centre/`. There is no separate set of assistant answers. **Content changes need an API release.**

## When you change a feature

In the same pull request, check:

1. **Articles:** steps, fields, statuses, problems and links to related guides.
2. **Screenshots and annotations:** anything that looks different.
3. **Search:** keywords, synonyms and example questions.
4. **Assistant:** ask about the change in plain words. Check the answer, its links and "Show me".
5. **Destinations:** the link in `features.py`, including its tab or sub-tab.
6. **Permissions:** the rules for the article **and each section**. An action needs access to both its page and the
   action itself. An image uses the same rule as the section that shows it.
7. **What's New and tours:** links must lead to an article that exists.
8. **Coverage and tests:** see below.

## Writing

- Check every step, name and effect in the code or on screen. Use the exact words people see.
- For important controls, cover the points that apply: what it does, when and who, required and optional details,
  confirmation, data, integrations, emails, whether it can be undone, limits, success and failure.
- Describe what happens today. Do not explain how to get around a check.
- Never suggest giving someone access just to make them appear in a list.
- Do not use HTML, real people, real customers or email addresses.
- **Never change an article ID.** Links, tours and What's New use it.

Use `roles=(ROLE_PORTAL_ADMINISTRATOR,)` when an endpoint requires that role. Use `is_portal_admin` only when the
endpoint checks that flag. The Help rules do not give anyone access: pages and endpoints still make that decision.

## Coverage

After changing a control, or a guide that describes one, run:

```bash
cd apps/web && node scripts/help-controls.mjs > ../../docs/help/controls.json
cd ../.. && apps/api/.venv/bin/python -I scripts/help_coverage.py
```

This updates `COVERAGE_MATRIX.csv` and `SCREENSHOT_INVENTORY.csv`. CI fails if the control list is out of date, or if
a guide does not name one of its important controls. For a new component file, add it to `FILES` or give a reason in
`EXCLUDED`, in `scripts/help_coverage.py`.

**What the checks cannot do:** they only find controls that can be read from the source and prove that a control is
named. They cannot tell whether its description is right, and they do not list options that come from data, such as
statuses, roles, table names and limits. A person must check these against the code. Check any new `ROUTINE` match too, because it groups a control instead of requiring its name.

## Safe launcher (required)

Importing anything from `app` builds the app's settings. From `apps/api`, that reads `.env`, which can contain **live
credentials**. Run every Help script that imports the app through `scripts/help_safe.py`, including seeding, scoring
and the screenshot API. `scripts/help_coverage.py` already uses the same protection.

The launcher removes inherited settings and turns every integration off. It keeps databases and uploads in
`tmp/help-safe/`, which Git ignores. It stops the run if anything opens a `.env` file, connects beyond this computer,
starts another process, or leaves an unsafe setting. It protects against mistakes, but it is **not a security sandbox**
for untrusted code. Do not use it for the live operator scripts in `apps/api/scripts/`, and never run those for
documentation work.

## Screenshots

Use a new database name each time. From the repository root:

```bash
PY=apps/api/.venv/bin/python
$PY -I scripts/help_safe.py --db shots-1 -- -m alembic upgrade head
$PY -I scripts/help_safe.py --db shots-1 -- database/seed/seed_dev.py
$PY -I scripts/help_safe.py --db shots-1 -- -m uvicorn app.main:app --host 127.0.0.1 --port 8010
```

In a second terminal, also from the repository root, run `$PY -I database/seed/seed_help_examples.py
http://127.0.0.1:8010`. This script uses only the local API and does not import the app. Start the web app on port
3100 with `NEXT_PUBLIC_API_BASE_URL=http://127.0.0.1:8010`, then capture:

```bash
cd apps/web
HELP_CAPTURE=1 E2E_BASE_URL=http://localhost:3100 E2E_API_URL=http://127.0.0.1:8010 \
  npx playwright test e2e/help_screenshots.spec.ts --workers=1
```

The capture starts one View-As session for its image, then ends it. It never submits, sends, syncs or saves.

The capture only runs against this computer, in `dev`, with HubSpot off and the example data in place. It also refuses
to save an image if it finds an email address that is not example data. It replaces the existing images only if every
image passes. **The check cannot recognise every kind of personal information, such as a name.** Look at every changed
image at full size, with its annotations, before committing it.

Keep images in `apps/api/app/help_centre/assets/`. **Never put a guide image in `apps/web/public`:** anyone could open
it without signing in.

## Search and assistant accuracy

When someone's wording does not find the right guide, add it to `example_questions.py`. Use questions that should have
no answer in `tests/help_questions/tuning_unsupported.txt` to check the cut-offs. Do not store real users' questions.

**Never tune against the `verification*` files.** Once you use a set for tuning, it is no longer independent. Choose
matching settings by cross-validating on the example questions: hide some, score those, and repeat until each has been
hidden once. **Do not write new sets until one passes.** For a new set:

1. Make sure no question matches an example or anything written in a guide. A test checks this.
2. Decide which guides are correct answers, then **commit the set before scoring it** and add its checksum to the test.
3. Score it once and record the result, whatever it is. Do not change the accepted answers afterwards.

| Set | First score (top answer) | Confident wrong answers | Confident answers to unsupported questions | Now |
|---|---|---|---|---|
| 1 | 175 of 240 (72.9%) | Not recorded | 0 of 30 | Used for tuning |
| 2 | 225 of 240 (93.8%) | Not recorded | 0 of 30 | Used for tuning |
| 3 | 217 of 240 (90.4%) | Not recorded | 0 of 30 | Used for tuning |
| 4 | **215 of 240 (89.6%)** | 1 | 0 of 30 | Locked. Never used for tuning |
| 5 | **172 of 180 (95.6%)** | 0 | 0 of 30 | Locked. Committed before its only scoring run |
| 6 | **147 of 183 (80.3%)** | 0 | 0 of 30 | Locked. Committed before its only scoring run. Prepared by independent subagent; awaiting human review/approval |

**Set 6 review status (v2.28.0):** first and only score 147 of 183 (80.3%), recorded as its floor; **not human-approved**. No written rule here or in `docs/releases/RELEASING.md` makes human approval of a verification set a technical release gate: RELEASING.md requires the assistant's accuracy result to be *reviewed* before release, and v2.26.0 went to DEV with the 95% target unmet ("approved for DEV review only"). So Set 6 does not block a DEV deployment, but the owner must review this result before UAT/Production. Improving assistant accuracy is a separate work item; the matcher was not tuned against Set 6.

Set 4 was scored again after the matcher was final and is now **224 of 240 (93.3%)**. Current results:

| Measure | Set 4 | Set 5 |
|---|---|---|
| Correct top answer (**target: 95%**) | 93.3% | 95.6% |
| Correct guide is the answer or one of the choices | 97.9% | 99.4% |
| Answered directly and correctly | 60 | 41 |
| Correct guide was the first choice | 164 | 131 |
| Confident wrong answers | 0 | 0 |
| No suggestion (fallback) | 4 | 0 |
| Unsupported: fallback / choices / confident answer | 27 / 3 / 0 | 26 / 4 / 0 |

**Set 6 (v2.28.0)** was written by a separate agent that saw only guide ids, titles, summaries and features, never the
guide text, keywords or examples. Its only scoring run: 147 of 183 correct top answers (80.3%), 159 (86.9%) with the
correct guide among the choices, 32 answered directly and correctly, 115 correct as first choice, 0 confident wrong
answers, 16 fallbacks; unsupported 28 / 2 / 0. It is well below the target and is a strict expected failure in the
tests. Its minimum is its first score. Sets 4 and 5 cover the guides that existed when they were locked; the newest set
must cover every current guide.

**The 95% target has not been fully met.** Set 5 passes, but only by one question, and 180 questions leave a margin of
several points. Set 4 is below the target. Together they score 94.3% (396 of 420). In the tests, Set 4's 95% check is a
strict expected failure, so this gap stays visible. The separate minimum scores only stop results getting worse. They
are **not** the target.

**Safety comes before a direct answer.** In cross-validation, the old rule (a score of 0.72 and a lead of 0.12) gave 12
wrong direct answers to 1,363 hidden questions. The current rule (0.80 and 0.20) gave 1. More questions now get a short
list of choices, but the order of the guides does not change.

**Limits:** one author wrote the guides and every set. That author had seen Set 4's earlier mistakes before the final
changes, although the set was never used to choose them. Questions from business users during DEV and UAT testing would
be better evidence. Get agreement before collecting them, and do not store real users' questions from the assistant.

## Tests

Run these in a safe environment, with no live settings or keys. Do not run pytest from `apps/api` if that folder has a
`.env` file with live values:

```bash
cd apps/api && python -m pytest -q tests/test_help_*.py tests/authorization/test_help*.py tests/test_whats_new_service.py
cd apps/web && npx vitest run --pool=forks
```

`e2e/help_scenarios.spec.ts` checks a content change, View-As, a permission change and Production rules against real
server changes. It needs `e2e/support/scenario_api.py`, which has the command to start it. Then run the spec with
`HELP_SCENARIOS=1`.

## Request limit

Search and assistant questions share a limit of 60 a minute for each signed-in person, including during View-As. Other
endpoints are not affected. **This is not a distributed rate limiter.** Each API process keeps its own count, so several
workers or instances multiply the limit, and a restart resets it. It only stops one person keeping a single process
busy. A shared limit would need shared storage or a gateway, neither of which is approved. Question length (300
characters), words (24) and results (20) are also limited.
