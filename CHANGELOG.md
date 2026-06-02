# Changelog

## 0.1.4 - 2026-06-02

### Added
- Added `developer-junior` role for small, low-risk implementation work — a
  cheaper-model counterpart to the senior `developer` for tasks that pass a
  strict triviality checklist (≤2 files, ≤~30 LOC, no new dependencies, no new
  modules/contracts, no concurrency, no security-sensitive surfaces).
- Added `agent-src-only-junior` Codex permission profile: same as
  `agent-src-only` but with manifests and lockfiles downgraded to read-only.
- Added Planner-driven Developer-level routing: every plan now ends with a
  `### Developer level` line (`junior` or `senior` with a one-line reason)
  that Coordinator uses to dispatch the implementation step.
- Added `ESCALATE TO SENIOR DEVELOPER` response shape for
  `developer-junior` — Coordinator automatically re-routes to senior without
  user involvement when a task turns out non-trivial.

### Changed
- Rewrote senior `developer` role in English with explicit Iteration Protocol,
  Dependency Policy, Code Quality Bar, Anti-Patterns, and Stop / Escalation
  Conditions. The role description now states it is the default and lists the
  signals that make a task non-trivial.
- Updated Planner role (all three formats) with the rule for selecting
  `junior` vs `senior` and added `Developer level` to its response template.
- Updated `docs/llm/pipeline.md` flow diagram, context-passing table, and
  model table to reflect the two developer levels and their Codex models
  (`gpt-5.4` for senior, `gpt-5.4-mini` + `low` reasoning for junior).
- Updated `docs/llm/boundaries.md` with a separate `Developer-Junior` row
  whose scope excludes manifests and lockfiles.
- Updated `AGENTS.md` Pipeline Discipline section to describe Developer-level
  selection and the auto re-route on junior escalation.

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
