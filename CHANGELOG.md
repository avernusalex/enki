# Changelog

## 0.1.7 - 2026-06-18

### Changed
- Completed the role-rigor migration by rewriting the last three
  old-generation roles — `reviewer`, `fixer`, `validator` — in English,
  language-agnostic, and to the same standard as the roles they sit next to.
- **Reviewer** (all three formats): added a Review Quality Bar (12 criteria)
  mirroring Developer/Test-writer so review is never weaker than authoring;
  explicit Severity Definitions (blocker/major/minor) for deterministic
  verdicts; an agent-definition parity check (a diff that updates one or two of
  the three agent formats but not all is a blocker — a duty `boundaries.md`
  named but the role never carried); a "wrong test is a finding, not a silent
  pass" rule that closes the green-tests TDD bypass; a Scope-fidelity criterion;
  a DevOps-diff review section with its own criteria and a matching DevOps block
  in the report format; Review Round Discipline (round 2 reviews only the fix
  delta, so the loop converges); `WebFetch` to verify external-library behavior
  from docs; Anti-Patterns and Stop/Escalation Conditions; removed the praise
  section.
- **Fixer** (all three formats): closed the TDD hole — Fixer never writes
  `tests/**`; a finding that a test is wrong is escalated so Coordinator
  re-routes it to Test-writer. Added a Verification Protocol, a finding-by-
  finding report (with `YES (all applied)` vs `PARTIAL (escalated)`),
  Anti-Patterns, and explicit Stop/Escalation Conditions.
- **Validator** (all three formats): turned the weak-model role into a
  deterministic protocol — run every non-destructive command (do not stop at the
  first failure), report each command's exact exit code, derive the verdict
  mechanically from exit codes (never from impression); a destructive-looking
  command is skipped and flagged rather than run; the report is per-command (no
  fixed Tests/Lint/Typecheck buckets the project may not have); runtime health
  is judged by exit code, not a separate opinion. Added a "do not duplicate
  Reviewer" boundary mirroring Reviewer's "not duplicated with Validator".
- Updated `docs/llm/boundaries.md` and `docs/llm/pipeline.md` (root and template
  copies) to match: Fixer's row forbids `tests/**` and routes wrong-test fixes
  to Test-writer; Validator's Bash scope lists the Coordinator-provided commands
  (including optional runtime/health) and bars destructive ones; the pipeline
  flow notes the Fixer→Test-writer re-route and corrects Validator's model to
  `haiku`.

## 0.1.6 - 2026-06-18

### Added
- Added a chat command convention so flows are invoked with a reserved prefix:
  a message to the agent that starts with `enki ` (trailing space) is a flow
  command with the grammar `enki <flow>[:<mode>] <prompt>`. New Enki-managed
  registry `docs/llm/commands.md` is the single source of truth for the
  grammar, the Coordinator dispatch rules, and the list of flows
  (`pipeline`, `pipeline:plan`, `audit`, `sync`). `<prompt>` is either a
  selector for an existing artifact (e.g. `enki pipeline 01`) or a goal the
  Coordinator turns into a draft spec whose acceptance criteria the user must
  confirm before the flow runs. An unknown flow is answered with the available
  list, never a guess. `commands.md` is Enki-managed (overwritten by
  `enki update`); new commands are added via a PR against upstream, not
  locally. `commands.md` is registered read-only in the Auditor Codex
  permission profile alongside the other governance files.

### Removed
- **BREAKING:** Removed the old natural-language trigger phrases
  ("start milestone N" / "приступи к майлстоуну N", "sync state" /
  "синкни память", "audit" / "аудит") from `AGENTS.md`. They are replaced by
  the `enki <flow> <prompt>` command convention above. The `AGENTS.md`
  "Trigger Phrases" section is now "Command Convention", and the
  `docs/llm/pipeline.md` trigger section uses `enki pipeline <prompt>`. After
  `enki update`, installed repositories must use the new prefix.

### Changed
- Rewrote the senior `planner` role (all three formats) in English with an
  explicit Iteration Protocol (read spec → read real code → derive observable
  contract per AC → open-source check → file list → test plan → level
  selection → quality bar), a Plan Quality Bar self-check table, a planning
  Anti-Patterns list, and explicit Stop / Escalation Conditions. This brings
  Planner — the root of the pipeline — up to the rigor level of the roles it
  feeds (`developer`, `test-writer`). The level-selection rules now refer to
  the `developer-junior` / `test-writer-junior` Triviality Checklists instead
  of restating them verbatim, removing duplication that could drift. The
  Coordinator response format is now English (`### Approach`, `### Files`,
  etc.) and gained a `### Plan Quality Bar` section.
- Removed the leaked environment-specific infrastructure binding
  `kubectl get --context=homekube` from the Planner role; read-only discovery
  is now described neutrally as commands allowed by the project's ops rules.
- Neutralized infrastructure and language bindings in the `validator` role
  (all three formats): `kubectl get pods -n <ns>` cluster-health is now a
  generic runtime/health-check command, the destructive-command example no
  longer hardcodes `kubectl delete`, and the CLARIFICATION example no longer
  assumes a Python project or a Kubernetes namespace.
- Neutralized the language binding in the `fixer` role response format
  (all three formats): the test-run example `$ pytest ...` is now a generic
  `$ <test cmd>`, and the example path lost its `.py` extension.
- Neutralized the `pytest.raises` reference in the `AGENTS.md` Pipeline
  Discipline section (root and template copies) to "a simple expected-exception
  test", matching the flow's language-neutral positioning.
- Made the test-writing roles fully language-agnostic so the pipeline works on
  any ecosystem (Python, Go, Terraform, PHP, ...), not just Python/pytest.
  Every framework-specific token was removed from the role prompts; agents now
  learn the project's conventions from its existing tests instead of assuming a
  named tool:
  - Senior `test-writer` (all three formats): the Test Level Taxonomy, Test
    Double Policy (renamed from "Mock / Real Policy"), Negative-case Checklist,
    Quality Bar, and Anti-Patterns no longer name `pytest`, `conftest.py`,
    `fixtures`, `freezegun`/`time-machine`, `testcontainers`, `sqlite`,
    `vcr.py`/`responses`/`respx`/`pytest-httpx`, `unittest.mock`/`pytest-mock`,
    `tmp_path`, `pydantic`, or `AssertionError`/`ImportError`. They describe the
    universal concept (shared test setup, test double, controlled clock,
    disposable real instance, missing-symbol failure) and instruct the agent to
    mirror the project's framework. Speed budgets are now relative to the
    project's own suite rather than fixed millisecond numbers. Added an explicit
    "Stay language-agnostic" directive.
  - `test-writer-junior` (all three formats): the Triviality Checklist no longer
    uses `conftest.py`/`pytest.raises`/`unittest.mock`/`freezegun`/`parametrize`
    as structural rules. "No new shared test setup of any kind (fixtures,
    bootstrap, base test classes, shared helpers — whatever form the project
    uses)" replaces "No new `conftest.py`", preserving the same triviality
    intent across languages.
- Made the `developer` and `developer-junior` roles (all three formats)
  ecosystem-neutral: "Root build configs: `pyproject.toml`, `requirements*.txt`,
  `package.json`, ..." is now "the project's manifests and lockfiles, in
  whatever form its ecosystem uses". Removed the `.py` extension from the
  `reviewer` response-format example path.
- Reworked the `.codex/config.toml` permission profiles to enforce only the
  pipeline's own directory conventions (`src`, `tests`, `deploy`, `docs`),
  which are language-neutral. Removed the language-specific file globs
  (`tests/conftest.py`, `tests/**/conftest.py`, `pyproject.toml`,
  `requirements*.txt`, `package.json`, `package-lock.json`) that re-locked the
  flow to Python/JS. A generic `*.lock` glob is kept because it matches
  lockfiles across ecosystems. File-level rules ("test-writers add no
  dependency", "junior adds no shared test setup") now rely on the role prompts
  plus the Coordinator's post-hoc `git diff` enforcement, which the flow
  already uses as its primary boundary check.
- Updated `docs/llm/boundaries.md` and `docs/llm/pipeline.md` (root and template
  copies) to match: per-agent scopes describe "shared test setup" and "the
  project's manifests/lockfiles" instead of `conftest.py` and Python manifest
  names, and the Test-writer-Junior model rationale says "expected-exception
  tests" instead of `pytest.raises`.

### Added
- Added `test-writer-junior` role for trivial test work — pure-function
  happy paths and simple `pytest.raises` error paths that mirror an existing
  pattern. Strict triviality checklist: no new `conftest.py` / fixtures, no
  mocks, no async, no integration, no new dependencies. Escalates to senior
  Test-writer via `ESCALATE TO SENIOR TEST-WRITER` the moment the task
  exceeds the checklist.
- Added `agent-tests-only-junior` Codex permission profile: same as
  `agent-tests-only` but with `tests/conftest.py` and `tests/**/conftest.py`
  downgraded to read-only — structural enforcement of the "no new fixtures"
  rule.
- Added Planner-driven Test-writer-level routing: every plan now ends with a
  `### Test-writer level` line (`junior` or `senior` with a one-line reason)
  that Coordinator uses to dispatch the test-writing step.

### Changed
- Rewrote senior `test-writer` role in English with explicit Test Level
  Taxonomy (unit / integration / contract / e2e with speed budgets),
  Mock / Real Policy (5-tier hierarchy with "do not mock the unit under
  test" rules), Negative-case Checklist (boundary, empty, oversize, encoding,
  errors, idempotency, concurrency, partial failure, time), Iteration
  Protocol, Test Quality Bar (10 criteria), Anti-Patterns, and
  Stop / Escalation Conditions. The Response Format now includes an
  AC → Test mapping table with level and mock policy per test.
- Updated Planner role (all three formats) with the rule for selecting the
  Test-writer level and added the matching line to its response template.
  The junior bar is explicitly stricter than for Developer because a bad
  test freezes the wrong contract into the codebase.
- Updated `docs/llm/pipeline.md` flow diagram, context-passing table, and
  model table to reflect the two test-writer levels and their Codex models
  (`gpt-5.4` for senior, `gpt-5.4-mini` + `low` reasoning for junior).
- Updated `docs/llm/boundaries.md` with a separate `Test-writer-Junior` row
  whose scope excludes any `conftest.py` edit.
- Updated `AGENTS.md` Pipeline Discipline section to describe Test-writer
  level selection and the auto re-route on junior escalation.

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
