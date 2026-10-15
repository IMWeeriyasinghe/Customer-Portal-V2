# Release Note — Design Pattern & Template

This is the one structure every Customer Portal V2 release note follows, in
chat, in a generated PDF, or pasted into Confluence. Matching an older note
(`docs/releases/Customer_Portal_V2_Release_Notes.pdf`, 2026-09-02) exactly is
the point: a reader who has seen one release note should never have to
relearn where to look in the next one.

## Why a fixed structure

A release note is read by people who did not watch the work happen -
stakeholders, IT, Portal Administrators. They skim for three things: *what
changed*, *does it affect me*, *who do I ask*. A fixed shape lets them find
each one in the same place every time, and lets whoever writes the next note
not have to invent the shape from scratch.

## The structure, in order

1. **Cover.** Product name (large, brand orange), `Release Notes — <date>`
   subtitle, and a status pill (`DISTRIBUTION READY` once verified; an
   honest in-progress label otherwise - never a pill that overstates
   readiness).
2. **Metadata table.** Exactly five rows, in this order:
   `Release` (a short human label, e.g. "2026-09 (Dev/UAT/Prod parity release
   + custom domains)") · `Release date` · `Prepared by` · `Audience` ·
   `Status`.
3. **Summary.** One short paragraph - the 2-3 sentence version of the whole
   release. Written so a reader who stops here still knows what happened.
4. **What's new.** One bold lead-in phrase per bullet, then a plain-language
   sentence or two - never engineering terms a non-technical reader would
   have to look up. Link to the relevant User Guide section when one exists.
   A supporting screenshot may follow a bullet when a picture genuinely
   clarifies it faster than more words would - not one per bullet reflexively.
5. **Where this is live.** A table: `Environment` · `Address` · `Status`.
   Every environment the release has reached, even if only "internal
   verification" or "internal development."
6. **What did not change in this release.** Explicit reassurance for the
   things people might worry changed but didn't (data handling, pricing,
   access model, an integration's own source system). Skip this section only
   when there is genuinely nothing worth reassuring on.
7. **Known limitations / follow-ups.** Said plainly, not buried: what's
   intentionally incomplete or deferred, and what the next step is. A
   feature "deployed but dormant" is called that explicitly.
8. **Related documents.** Links (repo-relative paths) to the User Guide,
   the environment release record, and any other doc a reader might need
   next.
9. **Support.** One line: where to go with questions about this release.

## What belongs in a release note vs. elsewhere

- Plain-language, reader-facing change descriptions → the release note.
- Root cause, exact commit SHAs, migration ids, deploy verification evidence
  → `docs/releases/ENVIRONMENT_RELEASES.md` (the technical record this note
  is a reader-facing summary *of*, never a duplicate source of truth).
- Feature-coverage detail, screenshots, how-to steps → the in-app User Guide
  (`apps/web/lib/docs/sections/`) and `docs/releases/PRODUCT_TOUR_COVERAGE.md`.

## Producing one

1. Pull the real "what changed" list from `docs/releases/ENVIRONMENT_RELEASES.md`
   for the version range being covered - never invent or assume a feature.
2. Rewrite each technical entry in plain language for the bullet it becomes.
3. Fill every section above, in order; don't skip a section silently - say
   "None this release" where that's the honest answer (e.g. no limitations).
4. Save the finished file as
   `docs/releases/Customer_Portal_V2_Release_Notes_v<version>.pdf` (or
   `_<date>.pdf` for a non-versioned environment-parity note, matching the
   2026-09-02 precedent) - never at the repo root (see `.gitignore`: these
   are local-only generated copies, not tracked source).
5. Record the note's existence in `docs/releases/ENVIRONMENT_RELEASES.md`'s
   entry for that release.
