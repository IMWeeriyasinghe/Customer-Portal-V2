# v2.26.0: Help Centre and Portal Assistant

**Type:** MINOR, because it adds backward-compatible features. **Approved for:** DEV only, for business review. This
release is not fully accepted and is not ready for Production.

## What's new

- **Help Centre:** 60 guides with search, 49 protected screenshots (47 annotated), step-by-step workflows and links to
  portal pages. The API filters guides, sections, images and links by each person's current access.
- **Portal Assistant:** answers questions using the same guides. It does not use AI or any external service, save
  questions, look up business records or make changes. If it is not sure, it offers a short list of guides.
- **Help in context:** "How does this work?" links, tours linked to guides, and Management sub-tabs that can be opened
  from a link.
- **What's New:** v2.26.0 updates, and links from earlier updates to their guides. Existing update IDs and read status
  are unchanged.

## Security and privacy

- Guide and tour text is no longer included in the web app's files. The public guide images removed in v2.25.6 stay
  removed, and tests stop them coming back.
- Deactivated users are refused before any Help content is prepared. If access is refused, the assistant clears earlier
  answers.
- Help search and assistant questions are limited to 60 a minute for each signed-in person, in each API process. **This
  is not a distributed rate limiter.**
- Help scripts that import the app now stop if they try to use live settings or connect beyond the local computer.

## Deployment

- No migration, new settings, packages or Azure resources.
- **Deploy the API before the web app.** Use a clean deployment for the web app only.
- **Never roll the web app back to v2.25.5 or earlier.** That would make the old guide images public again. If there is
  a problem, fix forward. If a rollback is unavoidable, use v2.25.6, and roll back the web app before the API.

## Known gaps

- **Remote CI did not run and has not passed.** The owner approved a one-time exception for v2.26.0 and PR #136, DEV
  only. It does not apply to UAT or Production. See `docs/operations/CI_MAINTENANCE.md`.
- The question limit applies to each API process. DEV runs two, so one person could send up to about 120 questions a
  minute.
- **Assistant accuracy:** the target is 95% correct top answers. Locked Set 4 scores 93.3%, below the target, and Set 5
  scores 95.6%. Neither set had a confident wrong answer. See `docs/help/AUTHORING.md`.
- VoiceOver has not been tested. Other accessibility checks have been done.
- Open findings are listed in `docs/help/DEFECTS.md`. D1 is the highest priority.
