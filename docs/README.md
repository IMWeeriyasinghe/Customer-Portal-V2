# Documentation index

Every doc in this repo lives under one of the folders below, by topic - never
loose at the repo root and never dumped straight into `docs/` itself. If
you're about to add a new doc and none of these folders fit, that's a sign
to either pick the closest one or, if a genuinely new topic, add a new
folder here rather than leaving it loose.

| Folder | What goes here |
|---|---|
| [`docs/releases/`](releases/) | Release notes (reader-facing), the environment release record (`ENVIRONMENT_RELEASES.md` - technical source of truth for what's deployed where), version governance (`RELEASING.md`), delivery status, and the release-note template/design pattern (`RELEASE_NOTE_TEMPLATE.md`). |
| [`docs/architecture/`](architecture/) | How the system is built: data/role model, API catalogue, authorization matrix, repository inventory. |
| [`docs/operations/`](operations/) | How to run it: deployment runbooks, promotion workflow, custom domains, audit retention, data migration. |
| [`docs/integrations/bamboohr/`](integrations/bamboohr/) | BambooHR field mappings and sync behavior. |
| [`docs/qa/`](qa/) | Parity/visibility verification records against the legacy system and across roles. |
| [`docs/handover/`](handover/) | User-facing deliverables: the User Manual, Technical Handover, and quick-reference guides (PDF/DOCX/HTML renders - generated, not tracked; see `.gitignore`). |

## Root-level files that stay at the repo root

`AGENTS.md`, `CONTRIBUTING.md`, `FLOW.md`, `README.md`, `VERSION`,
`RELEASE_MANIFEST` - these are read by tooling (`scripts/check_version.py`)
or are the first things a new contributor/agent needs, so they stay
discoverable at the root rather than a level down.

## Writing a new doc

- **A release note** (what shipped, for stakeholders/IT/admins): follow
  [`docs/releases/RELEASE_NOTE_TEMPLATE.md`](releases/RELEASE_NOTE_TEMPLATE.md)
  exactly - same structure every time, so a reader never has to relearn where
  to look.
- **Anything else**: pick the folder above that matches the topic. Keep the
  filename `SCREAMING_SNAKE_CASE.md`, matching the existing convention in
  each folder.
- Cross-reference with a repo-relative path (`docs/releases/ENVIRONMENT_RELEASES.md`),
  never an absolute local path - this repo has moved disk locations before.
