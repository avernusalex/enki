# Changelog

## 0.1.2 - 2026-05-31

### Added
- Added the general `auditor` role for repository-wide code, architecture,
  documentation, and operations audits.
- Added versioned project-owned audit templates under `docs/llm/audit/**`.
- Added versioned project-owned ops templates under `docs/llm/ops/**`.
- Added a full audit evidence routing structure covering product, codebase,
  architecture, code health, quality, dependencies, security, operations,
  documentation, risks, and questions.
- Added updater protection for project-owned templates, with new template
  versions written to `.enki/reference/<flow>/<path>`.
- Added local `.git/info/exclude` management for Enki-installed files in target
  repositories.
- Added a pending-reference manifest and acknowledge commands so project-owned
  template updates survive manual pre-session `enki update` runs without asking
  about acknowledged decisions again.

### Changed
- Strengthened DevOps into a staff platform-style role with risk framing,
  mutation planning, blast-radius reporting, and R4 user-approval rules.
- Made DevOps consume `docs/llm/ops/**` as read-only rules rather than editing
  them.
- Updated agent boundaries and Codex permission profiles for Auditor and DevOps.
- Made acknowledged existing reference templates non-pending so Coordinator
  does not ask the user about the same template version on every session.

## 0.1.1

### Changed
- Improved the Architect role prompt and ADR decision-quality rules.
