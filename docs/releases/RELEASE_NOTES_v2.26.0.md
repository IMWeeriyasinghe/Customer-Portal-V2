# v2.26.0: Help Centre and Portal Assistant

**Type:** MINOR, because it adds backward-compatible features. **Commit:** `7cca0fd974430da70ab20b86fe3f64957c541e00`
(PR #136). **Build:** `v2.26.0-202612011523`. **Migration head:** `a1b2c3d4e5v2` (unchanged).
**Status:** live in DEV, UAT and Production since 2026-12-01.

## Release summary

v2.26.0 replaces the old single-page user guide with a Help Centre and a Portal Assistant. Both use one set of guides
held on the API. The API filters each guide, section, screenshot, link and tour by what the signed-in person can access.

The Portal Assistant is **an integrated, context-aware, knowledge-based chatbot powered by the application's role-based
documentation**. It answers questions from those guides using fixed matching rules. It does not use generative AI or
any external service.

## Business benefits

- People can find out how to use the portal without asking the support team, at any time.
- Each person sees guidance for the features they can use, so they are not shown instructions they cannot follow.
- Administrators get step-by-step guidance for access, invitations, merchandise and audit work, which reduces mistakes.
- Help content is kept with the application and checked by tests, so it is harder for it to fall out of date.
- Guide text and screenshots are no longer public, which reduces the information available to someone who is not signed
  in.

## New features and enhancements

- **Help Centre** at `/help`: 60 guides, including 7 step-by-step workflows, with search, categories, previous and next
  links, a table of contents and links to the relevant portal pages. Old `/help?section=` links still work.
- **Screenshots:** 49 current screenshots, 47 with numbered annotations that match the written steps. They use
  synthetic data only.
- **Portal Assistant:** a panel available from every signed-in page. It understands greetings, how-to questions,
  explanations, troubleshooting, navigation requests and follow-up questions. If it is unsure, it offers a short list of
  guides.
- **Help in context:** 12 "How does this work?" links in places where mistakes are likely. Management sub-tabs can now
  be opened from a link.
- **Tours:** the 7 existing tours are now served by the API and filtered by access. Tour IDs and saved progress are
  unchanged.
- **What's New:** three v2.26.0 entries, and links from 17 earlier entries to their guides. Existing IDs and read status
  are unchanged. The missing `merchandise` category (finding D5) is fixed.

## Technical implementation summary

- **API:** new `app/help_centre` package (typed guides, feature registry, search, assistant and tours) and
  `/api/v1/help` routes. All routes need sign-in, use the person's effective access (including View-As) and return
  `private, no-store`. Audience rules are shared with What's New in `app/services/content_applicability.py`.
- **Web:** new Help Centre and assistant components. The old bundled guides, tour text and 28 public screenshots have
  been removed.
- **Search:** text is normalised, then matched by exact phrase, weighted words, a curated synonym list and limited
  spelling tolerance. Results are ranked with fixed thresholds. The same results are returned every time.
- No new packages, settings, database changes or Azure resources.
- **Controls:** 487 found; 209 named in guides, 268 routine controls grouped, and 10 excluded with reasons. See
  `docs/help/COVERAGE_MATRIX.csv`.

## Security and privacy improvements

- Guide text, tour text and screenshots are only sent to signed-in people who are allowed to see them. Restricted text
  is not in the web app's files.
- The 28 screenshot addresses removed in v2.25.6 stay unavailable. Tests stop them coming back.
- The assistant does not store questions, log them, put them in addresses or send them to another service.
  Conversations exist only in the browser's memory and are cleared when the panel is closed or access changes.
- The assistant cannot look up or change business records, or run administrative actions.
- Deactivated users are refused before any Help content is prepared.
- Help search and assistant questions are limited to 60 a minute for each person in each API process. **This is not a
  distributed limit**: with two processes, one person could send about 120 a minute.
- Help scripts that import the app must be run through `scripts/help_safe.py`, which stops them using live settings.

## Documentation coverage

- 60 guides cover every page, tab and sub-tab in the coverage matrix. Each meaningful control is either named in a guide,
  included in a group of routine controls, or excluded with a written reason.
- Maintenance rules are in `docs/help/AUTHORING.md`. Screenshots are listed in `docs/help/SCREENSHOT_INVENTORY.csv`.
- Tests fail on missing or duplicate IDs, broken links, missing images or descriptions, invalid annotations, unknown
  permissions and features without a guide. **Tests cannot judge whether text is accurate**, so reviewers must check it.

## Assistant capabilities

- Answers "how do I", "what does this mean" and "why can't I" questions from the guides the person can see.
- Suggests topics that match the current page, tab and sub-tab.
- Takes the person to a page only when there is one clear answer and they still have access to it.
- For questions about live data, such as a leave balance, it explains where to find the answer instead of looking it up.
- Gives the same neutral reply to unsupported questions and to questions about features the person cannot access.

## Verification results

- **Local tests:** backend 2,164 passed, 16 failed (all in the existing baseline; no new failures), 1 expected
  accuracy failure, 17 not run. Frontend 678/678. TypeScript clean. ESLint 0 errors, 3 known warnings. Ruff: 84 existing
  errors. Browser tests: 89 passed, 13 failed (11 baseline, plus D10 and T2, which also occur on v2.25.6).
- **Scenarios A–O** pass as API tests. G, H, M and N also pass in a browser.
- **Accuracy:** Set 4 93.3%, Set 5 95.6% (locked before scoring), combined 94.3%. No confident wrong answers and no
  confident answers to unsupported questions.
- **Accessibility:** no `axe` violations in the views checked. VoiceOver was not tested.
- **Performance (local):** search p95 5.4 ms, assistant p95 5.3 ms, index build 76 ms.
- **Live (UAT and Production, signed out only):** smoke tests 48/48 in each. Versions, commits and builds match. Help
  routes and all 49 screenshots need sign-in. The 28 removed addresses return 404. Sign-in opens correctly. Settings are
  unchanged. **No signed-in checks were done live by the release agent.**

## Known limitations

- **Remote CI has not run and has not passed.** UAT and Production were deployed under the owner's one-time CI exception
  for this release. See `docs/operations/CI_MAINTENANCE.md`.
- Assistant accuracy is below the 95% target on Set 4. 95% remains an ongoing improvement objective.
- The question limit applies to each API process, not across them.
- Text already on screen stays visible until the next check after someone's access is removed.
- Changing Help content needs an API release.
- VoiceOver has not been tested, and there are no signed-in timings from a live environment.
- Open findings are in `docs/help/DEFECTS.md`: D1–D4, D6–D12, T1 and T2. **D1 (invitation eligibility) is the highest
  priority.** This release does not resolve them.

## Deployment history

| Environment | Date (UTC) | API deployment | Web deployment | Result |
|---|---|---|---|---|
| DEV | 2026-12-01 | Status 4 | `5149cf1d-f414-438e-b3c0-2569e97c2cc7` | Signed-out checks passed |
| UAT | 2026-12-01 17:24–17:35 | `0cad4f91-616c-436e-a8b6-869ac6f076c9` | `1db6d47c-9655-4f70-b6ed-d3ea471345ac` | Smoke 48/48; signed-out checks passed |
| PROD | 2026-12-01 18:26–18:33 | `9b09bf23-fdaf-41a9-8037-2acd58f8e057` | `9ca5fd42-c684-45f5-8c23-c06cd57ccc53` | Smoke 48/48; signed-out checks passed |

Production was deployed after the 18:00 UTC BambooHR sync finished. The API was deployed before the web app.

Tags: `v2.26.0` and `dev-2.26.0` (unchanged), `uat-2.26.0` and `prod-2.26.0` (new). All four point to `7cca0fd`.

## Environment parity

| | DEV | UAT | PROD |
|---|---|---|---|
| API version / commit | 2.26.0 / `7cca0fd` | 2.26.0 / `7cca0fd` | 2.26.0 / `7cca0fd` |
| Web commit / build | `7cca0fd` / `v2.26.0-202612011523` | same | same |
| Migration | `a1b2c3d4e5v2` | `a1b2c3d4e5v2` | `a1b2c3d4e5v2` |
| API package sha256 | `b962895c…7423ec` | same | same |
| Web package sha256 | `522b5086…5f5d82` | `2212c7c0…841652` | `8a2c32bd…663b1d` |

Web packages differ by environment because each one contains its own API address and sign-in settings.

## Future enhancement opportunities

- Fix CI so it runs and passes on every pull request (`docs/operations/CI_MAINTENANCE.md`).
- Continue improving assistant accuracy towards 95% using new, separate question sets.
- Add signed-in live checks and a VoiceOver review to the release process.
- Consider privacy-safe feedback on whether guides were helpful.
- Consider a limit on questions that applies across API processes.
- Resolve the open findings, starting with D1.

## Rollback

Fix forward if possible. If a rollback is unavoidable, use v2.25.6 and roll back the web app before the API. **Never
deploy web v2.25.5 or earlier**, because that would make the old guide images public again.
