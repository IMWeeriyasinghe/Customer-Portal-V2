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
cd ../.. && apps/api/.venv/bin/python scripts/help_coverage.py
```

This updates `COVERAGE_MATRIX.csv` and `SCREENSHOT_INVENTORY.csv`. CI fails if the control list is out of date, or if
a guide does not name one of its important controls. For a new component file, add it to `FILES` or give a reason in
`EXCLUDED`, in `scripts/help_coverage.py`.

**What the checks cannot do:** they only find controls that can be read from the source and prove that a control is
named. They cannot tell whether its description is right, and they do not list options that come from data. A person
must review the content. Check any new `ROUTINE` match too, because it groups a control instead of requiring its name.

## Screenshots

Use only a new local database and the example data. Run the API with every integration off, and with every upload
folder inside a temporary folder. Fill the new database with `database/seed/seed_dev.py`. Start the API, then run
`database/seed/seed_help_examples.py` against it. To capture:

```bash
cd apps/web
HELP_CAPTURE=1 E2E_BASE_URL=http://localhost:3100 E2E_API_URL=http://127.0.0.1:8010 \
  npx playwright test e2e/help_screenshots.spec.ts --workers=1
```

The capture only runs against this computer, in `dev`, with HubSpot off and the example data in place. It also refuses
to save an image if it finds an email address that is not example data. It replaces the existing images only if every
image passes. **The check cannot recognise every kind of personal information, such as a name.** Look at every changed
image at full size, with its annotations, before committing it.

Keep images in `apps/api/app/help_centre/assets/`. **Never put a guide image in `apps/web/public`:** anyone could open
it without signing in.

## Search and assistant accuracy

When someone's wording does not find the right guide, add it to `example_questions.py`. Use questions that should have
no answer in `tests/help_questions/tuning_unsupported.txt` to check the cut-offs. Do not store real users' questions.

**Never tune against `verification.txt` or `verification_unsupported.txt`.** Once you use a verification question for
tuning, it is no longer independent. Move that set into the examples, then write a new one. Before scoring the new set:

1. Make sure no question matches an example or anything written in a guide. A test checks this.
2. Decide which guides are correct answers, then record a checksum.
3. Score it once and record the result, whatever it is. Do not change the accepted answers afterwards.

| Set | Correct top answer | Confident answers to unsupported questions | Now |
|---|---|---|---|
| 1 | 175 of 240 (72.9%) | 0 of 30 | Used for tuning |
| 2 | 225 of 240 (93.8%) | 0 of 30 | Used for tuning |
| 3 | 217 of 240 (90.4%) | 0 of 30 | Used for tuning |
| 4 | **215 of 240 (89.6%)** | **0 of 30** | Locked. Never used for tuning |

**The target is 95%, so it has not been met.** In set 4:

- The right guide was the answer or one of the choices for 232 of 240 questions (96.7%). This is a different measure
  and does not meet the target.
- One answer was confident but wrong: "what makes my view different from another person's" opened the View-As guide.

The test keeps the score at 215 or more. That number only stops accuracy getting worse. **It is not the target.**

The same author wrote the guides and all four sets. Sets 1 to 3 kept separate from tuning until they were scored, but
this is not the same as testing with real users. Questions from people who did not write the guides would be better
evidence.

## Tests

Run these in a safe environment, with no live settings or keys:

```bash
cd apps/api && python -m pytest -q tests/test_help_*.py tests/authorization/test_help*.py tests/test_whats_new_service.py
cd apps/web && npx vitest run --pool=forks
```
