# Release Note — Design Pattern & Template

This is the one structure every Customer Portal V2 release note follows, in
chat, in a generated PDF, or pasted into Confluence. Matching an older note
(`docs/releases/Customer_Portal_V2_Release_Summary_2026-10-05.pdf`) exactly
is the point: a reader who has seen one release note should never have to
relearn where to look in the next one.

## Visual design

- **Cover page**: full-bleed diagonal orange gradient (`#c43a24` → `#f1592a`
  → `#f3883f`), white text. `DIJITAL TEAM` wordmark top-left, bold serif
  headline ("Customer Portal V2 — What shipped, end to end"), one-paragraph
  subtitle, a three-stat row (Coverage / Releases / Environments), a
  "Prepared `<date>` · Customer Portal V2 · Internal distribution" footer
  line pinned to the bottom.
- **Interior pages**: warm cream background (`#FBF6EF`), dark warm-grey body
  text, serif headings, sans-serif body. An orange eyebrow label
  (`SECTION N`) above every `<h2>`. A thin footer rule with the document
  title (left) and page number (right).
- **Callout boxes**: pale orange fill (`#FBEEE2`), 1px warm-tan border,
  rounded corners, a bold orange all-caps label line (`AT A GLANCE`, `WHAT
  STAYED CONSTANT`, `TRACEABILITY`, etc.) — used for anything that needs to
  stand apart from the narrative: summary stats, caveats, technical
  traceability (PR/commit/migration), the screenshot-provenance note.
  Multiple callouts may sit side by side on the overview page.
- **Per-release sections**: a large serif version numeral (`2.14.0`) in
  brand orange beside the release's plain-language title, a release date
  underneath, then one left-bordered (orange, 2.5pt) block per feature
  within that release, each with a bold sub-heading. A real screenshot
  follows the feature description when one clarifies it, with a short
  italic-grey caption underneath - never a screenshot for its own sake.
  A traceability callout (PR/commit/classification/migration) closes the
  section.
- **Where it's running today**: a plain table (Environment / Version /
  Commit / Verified) with a green "Live & verified" pill in the last
  column, followed by a "release discipline" callout.
- Build it as a single static HTML file (inline CSS, screenshots inlined as
  base64 `data:` URIs) and render to PDF with Playwright's `page.pdf()`
  (A4, `printBackground: true`, zero margins - the page content itself
  defines its own margins) - this is what produced every PDF matching this
  pattern so far. The Claude Docs → PDF export pipeline cannot reproduce
  this design (no gradient cover, no custom callout boxes, no large
  pull-quote version numerals) and should not be used for this document
  type.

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

0. Start from `docs/releases/RELEASE_NOTE_TEMPLATE.html` - the actual HTML
   skeleton behind this design (cover, overview/TOC, timeline, per-release
   section, running-today table, screenshot-provenance note), with
   `{{IMG_*}}` placeholders for screenshots. Copy it, fill in the content,
   replace the placeholders with real base64-embedded screenshots, and
   render with Playwright (`page.pdf({format: "A4", printBackground: true,
   margin: {top:"0",bottom:"0",left:"0",right:"0"}})`) - see the "Visual
   design" section above for exactly why this path, not the Docs connector.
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
