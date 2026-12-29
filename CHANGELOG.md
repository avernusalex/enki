# Changelog

## 0.1.26

### Coordinator and role assignments

- Select workflow instructions and model profiles from the installed project
  rules for all nine chat commands. Existing commands and modes stay the same.
- Track verified steps locally and pair role invocations with boundary checks.
  Hosts can group short commands up to the next decision and wait on the
  original operation when they support blocking callbacks.
- Prepare private assignment files for all 14 roles. The Coordinator sends
  a path and SHA-256 digest. Reviewers receive the relevant protocol and
  attributed changes. Hosts without shared file access keep manual handoffs.

### Reliability

- Keep review retries tied to the tested candidate and recover interrupted
  initialization. Handle Unicode in journals, literal Git paths, file and
  directory replacements, and fenced examples in workflow rules.
- Share installer logic between the CLI and standalone updater. Preserve
  distinct backups and validate worktree repairs and cached source archives.
- Preserve shared task history, aliases and export conflicts. Recover managed
  launches and let operators release claims after verifying non-submission.
- Reduce repeated checkout hashing and memory use when reading session logs.
  Add [synthetic workflow checks](evals/coordinator/README.md) and
  [role handoff measurements](evals/coordinator/role-handoffs-0.1.26.md).
  Observed cost and elapsed time vary by workflow and host.

### Upgrading from 0.1.25

Upgrade the CLI before updating the primary checkout or preparing linked
worktrees. Older readers cannot open archives that include the new helpers.
If the 0.1.25 standalone updater replaced itself, follow the
[second-pass instructions](README.md#upgrading-from-0125) to install both
helpers. Finish existing runs with their original helper copies.

## 0.1.25

- Add `enki telemetry export <project> --output <file.jsonl>` for offline
  analysis of existing runs. Export the latest sealed measurements per run,
  including role order, active time, tokens, cost estimates and coverage.
  Exclude free text, paths and raw identifiers. Keep missing values null
  and refuse to overwrite existing files.
- Generate the installed model catalog and native role defaults for Codex,
  Claude Code and OpenCode from `flows/agent-pipeline/model-matrix.toml`.
  Preserve the model assignments and reasoning levels from 0.1.24.
- Build all 14 role prompts from shared Markdown blocks and role sources.
  Check for stale generated files and verify parity across all three hosts.
- Require review of deployment changes before rollout and re-review after
  corrections. Have Planner select levels and escalation paths for the
  active workflow and route test findings to an authorized role.
- Require explicit IaC selection and verify the approved artifact, including
  its pinned version in stores such as Vault, before applying it. Offer IaC
  operations template v4 without overwriting project-owned instructions.
- Make Validator report failed checks even when other required checks were
  skipped or unavailable.

## 0.1.24 - included in 0.1.25

- Update the Codex Astra profiles to GPT-6.3 Astra and Claude Code and
  OpenCode profiles to Claude Sonnet 5.6 and Opus 5.6. Add GPT-6.3 Astra
  Standard rates to usage reports.

## 0.1.23

- Add goal-scoped technical delegation to the multi-repository project
  coordinator. Register writable and read-only components, confirm a goal and
  publish related tasks to Beads for Orca workers.
- Record scope decisions, resume component work and build dependent changes
  from verified Git candidates. Combine candidate revisions for project
  acceptance and retain the evidence in the goal record.
- Upgrade existing coordinator workspaces while preserving their knowledge
  and locally edited instructions.

## 0.1.22

- Add an opt-in local Beads queue for Orca Automations. Route `agent-ready`
  cards by component to Enki `code` tasks in isolated worktrees and write the
  verified result or blocking reason back to Beads.

## 0.1.21

- Automatically prepare linked Git worktrees with Orca or plain Git and restore
  ignored Enki files from a local snapshot.
- Share tasks, milestones, handoffs, and repository knowledge through external
  memory, with local import and offline write replay.
- Set a default memory server and discover projects with working, integration,
  and reference profiles.
- Wait for agents through native completion signals and retain full logs from
  long-running checks.

## 0.1.20 - unreleased

### Changed
- Use medium reasoning for the Codex Reviewer in balanced and default runs.
- Supply Reviewer with the protocol for the assigned scope: implementation
  verdict or standalone project coverage and completeness.
- Include small implementation diffs and their verification evidence directly
  in Reviewer handoffs. Use exact references for larger changes.
- Return concise implementation verdicts with actionable findings, material
  evidence gaps and prior finding statuses.
- Give Developer and Test-writer roles the resolved contract and approved
  inputs, with task and workflow routing owned by Coordinator.

## 0.1.19 - unreleased

### Changed
- Updated Astra assignments to GPT-6.2 Astra and its verified Standard report
  rates; retained GPT-6 Luna and GPT-6.1 Terra.
- Replaced GPT-6.1 Sol with GPT-6.2 Sol across Codex role profiles, native
  defaults, documentation and report estimates. Historical evaluation evidence
  and release notes retain the model actually used.

## 0.1.18 - unreleased

### Changed
- Split application verification into red, targeted and final checks. Group
  related tests during implementation and reuse successful final checks only
  when the command, source state and relevant execution inputs match.

## 0.1.17 - unreleased

### Added
- Initialize a shared Codex and Claude Code coordinator directory with
  `enki project init` and store evidence-backed claims in local SQLite.
  Knowledge listing detects changed revisions, modified source content and
  unavailable evidence.

## 0.1.16 - unreleased

### Changed
- Added standalone enki review code/sec/full chat flow: whole-project development
  review, deep security analysis, or both plus all tests and coverage/gap analysis;
  explicit completeness reporting, readonly orchestration and balanced profiles.
- Added the single-tier read-only Security Reviewer role in all three adapters,
  explicit optional dispatch, complete compute profiles and guard recognition
  without checkout grants.
- Applied role-specific efficient/balanced/quality/max matrices for Claude Code
  and OpenCode/Anthropic; synchronized native defaults with balanced while
  preserving every Codex profile and all role prompts/permissions.
- Replaced universal Codex Astra max assignments with the approved role-specific
  max matrix: Astra for architecture/review and broad planning/audit, Sol for
  execution and orchestration at role-appropriate reasoning levels.
- Calibrated Codex quality profiles by role instead of universal max reasoning;
  retained Luna high for Validator and balanced/default Test-writer-Junior. Efficient profiles remain unchanged.
- Refined Codex efficient profiles: Sol low for Planner, Developer and Auditor,
  Sol medium for Architect and Luna high for senior Test-writer; retained Luna
  medium for junior authors, Fixer and Validator. Other modes remain unchanged.
- Set Codex senior and IaC Test-writer balanced/default assignments to Sol medium,
  with Luna high for Test-writer-Junior and matching native defaults.
- Set omitted/default mode to balanced for every pipeline, preserving native
  assignments and applying the same balanced overrides as an explicit mode.
- Added versioned TOML compute-profile, enabled-mode and pipeline-default
  catalogs with Coordinator mode resolution and explicit native-host preflight.
  Enabled efficient/balanced/quality/max, renamed cost-efficient, and retained
  disabled fast; default assignments and role permissions remain unchanged.
- Made full-workflow recommendations advisory for saved application code tasks:
  warn and offer Continue code / Switch to full, honor the informed choice, and
  preserve role boundaries, task/report identities and verification gates.
- Allowed finding-scoped implementation logic in Fixer within the existing
  contract and approved files; replaced subjective size-based escalation with
  explicit requirement, contract, architecture, dependency and ownership limits.
- Required review after the second correction pass, with escalation on any
  changes required by review 3; aligned counters across roles and workflows.
- Added bounded test-dependency preparation before correct-red verification,
  preserving author ownership and prohibiting early behavior implementation.
- Unified IaC version selection: required release or verified compatible newer
  release, with a concrete selected identity and matching test expectations.
- Aligned Validator expected-result assertions and factual IaC failure reports;
  assigned candidate artifact preparation to Coordinator/approved DevOps and
  allowed documented isolated disposable-target checks without real apply rights.
  Evolved the project-owned IaC command template to version 3.
- Consolidated repeated instructions in Architect, Auditor, Reviewer, Fixer,
  DevOps and Validator while preserving role boundaries, risk gates and reporting.
- Deduplicated Developer and Test-writer instructions, including junior and IaC
  variants, while preserving scope, attempt limits, red-test evidence and approvals.
- Consolidated Planner scope checks and removed repeated acceptance-criteria,
  level-selection and architecture-routing instructions across all three adapters.
- Unified the seven outer sections across all 13 agent roles and three adapters,
  preserving substantive instructions, model settings and fenced report examples.
- Strengthened the agent checker with registry-driven symmetric role inventories,
  safe YAML/TOML metadata validation, duplicate-key rejection and cross-adapter
  name/description checks. Added regression coverage and documented dev setup.
- Added development-only PyYAML 6.0.3; installer runtime dependencies remain empty.
- Clarified whole-task IaC test prerequisites and completion, replaced the stale
  Ops-auditor role name and removed the obsolete Test-writer EXTENDED SCOPE grant.
- Bumped package metadata, the exported version, local lockfile and current
  documentation to 0.1.16. Historical version records retain their original values.

## 0.1.15 - unreleased

### Added
- `enki code T-001` for bounded saved application tasks: Coordinator short plan,
  necessary tests, Developer, independent Reviewer and Coordinator checks. Task
  history and reports accept code with existing schemas and boundary grants.
- Persistent project-owned tasks with chat create/list/soft-delete management,
  optional milestone membership, lifecycle/history/verification records and a
  standalone helper shipped by both installers. Execute task IDs through the
  selected existing flow; bounded feature tasks may use the shortened flow.
- `enki fix` for bounded local corrections: Coordinator short plan, optional
  regression-test author, implementation, independent review and Coordinator
  checks, with existing boundary enforcement and automatic reports.
- Ordinary actionable fix requests use the same suitability rules and never
  automatically promote to `full`; larger scope requires the user's decision.

### Changed
- Bumped the current development version to 0.1.15 in package metadata, the
  exported version, lockfile and current documentation.

## 0.1.14 - unreleased

### Changed
- Redesigned automatic command reports around the run overview: human-readable
  timing, interval unions, uncached/cached/output token breakdown, safe agent
  details, filtering/sorting and explicit coverage. Added dated public Standard
  Codex-credit estimates and an API Standard/Short comparison scenario, with
  sources and assumptions. Sealed measurements and the command lifecycle stay
  unchanged.
- Bumped the current development version in package metadata, the exported
  version, lockfile and current documentation to 0.1.14. Historical releases,
  milestone versions and evaluation records retain their original versions.
- Applied approved editorial replacements across all three agent adapter
  formats and installed mirrors. Architecture guidance now explicitly compares
  risk and lifecycle cost; Developer guidance covers new projects.
- Centralized junior eligibility criteria in `docs/llm/level-selection.md`.
  Planner selects levels and Coordinator validates before dispatch; Junior
  executors check actual contracts and authorized scope without repeating
  complexity classification. Existing thresholds, models and grants remain.

## 0.1.13 - unreleased

### Added
- Automatic local run reports for all five registered chat commands, with a
  persistent event journal, paused/resumed epochs and failed/interrupted outcomes.
- Standalone stdlib reporting helper installed by both updater entry points;
  offline interactive HTML, embeddable fragment and sealed JSON measurements.
- Codex metadata correlation by registered root turns and invocation lineage,
  response deduplication, explicit missing coverage and immutable source cutoffs.

### Changed
- Coordinator seals measured work before report generation/publication and
  automatically includes the report in the final flow response.
- Current package metadata, exported version, lockfile and documentation are
  0.1.13. Historical changelog/eval versions and fixed role models are preserved.
- Enki source checkouts bootstrap from local sources to preserve unreleased work.

## 0.1.12 - unreleased

### Added
- Project-owned `docs/llm/ownership.toml` seed declaring semantic file categories
  and application/IaC/deployment domains, with fail-closed classification and
  exact invocation plans. Existing src/tests layouts remain a compatibility
  example; colocated tests and ordinary-language test helpers need no relocation.
- One standalone boundary guard for access checks and attributed index/worktree
  audits, installed by both updater entry points. Baselines cover tracked,
  untracked and ignored files, both rename endpoints, dirty preexisting files
  and policy/plan integrity.

### Changed
- Replaced mandatory source/test directory scopes in roles, descriptions and
  pipeline rules with semantic responsibility ceilings. Removed obsolete Codex
  directory permission profiles and documented host containment versus the
  mandatory Coordinator acceptance gate; no per-role OS sandbox claim.
- Bumped package metadata, exported version, lockfile and current documentation
  to 0.1.12.

## 0.1.11

### Changed
- Aligned package metadata and the exported `enki.__version__` at 0.1.11.
- Refreshed the current version in README and Coordinator state. Historical
  changelog entries, milestone versions and eval results retain their original
  versions.
- Refreshed fixed role assignments for Codex: GPT-6.1 Sol for demanding roles,
  GPT-6 Astra for Architect, GPT-6 Luna for Junior roles, Fixer and Validator;
  reasoning effort is explicit for every role.
- Pinned Claude Code and OpenCode to Claude Opus/Sonnet/Haiku 5.5 with explicit
  effort. OpenCode enables adaptive thinking and drops legacy temperature
  overrides. Updated the pipeline model table, including Auditor; dynamic
  model/reasoning selection is deferred to the next release.

### Fixed
- Quoted the Test-writer description in Claude Code and OpenCode frontmatter
  so its embedded colon is valid YAML.

## 0.1.10

### Added
- **Reserved `mode <preset>` argument** in the Enki chat-command grammar.
  Whitelist: `{default, cost-efficient, quality, fast}`. Only `default` is
  implemented (and is equivalent to omitting `mode`). The other three
  preset names parse but produce a hard error
  `preset '<name>' reserved, not yet implemented` — Coordinator must not
  fall back to `default`. `mode` is rejected for `enki sync` with
  `mode not allowed for sync`. Reserved syntax is documented in
  `docs/llm/commands.md` and tracked in `docs/llm/tech-debt.md` (TD-001).
  Semantics for the non-default presets are deliberately deferred — a
  future release will introduce a five-tier model mapping
  (`top / xhigh / high / mid / cheap`) and calibrate each preset.

### Changed
- **Command grammar simplified to flat top-level verbs.** The nested
  `enki <flow>:<mode>` form is removed. New grammar is
  `enki <command> [mode <preset>] <prompt>` with `<command>` drawn from
  `{full, plan, iac, audit, sync}`. Rename map (hard cutover, no
  deprecation period):
  - `enki pipeline <prompt>` → `enki full <prompt>`
  - `enki pipeline:plan <prompt>` → `enki plan <prompt>`
  - `enki pipeline:iac <prompt>` → `enki iac <prompt>`
  - `enki audit` and `enki sync` unchanged.
  Old `enki pipeline …` invocations now return
  `unknown flow. Available: full, plan, iac, audit, sync`. Runtime
  behavior of every flow is unchanged from 0.1.9 — only the command
  surface and grammar change.
- **Handoff contracts, round accounting, and chain routing hardened**
  (Milestone 02) across every role prompt and the pipeline docs. No chain
  *structure* changes beyond making already-implied steps explicit.
  - **New `docs/llm/agents.md` registry** (Enki-managed): canonical role
    inventory (Coordinator + 13 subagents) with level and chains, the
    response-contract catalogue (`CLARIFICATION REQUIRED`,
    `ESCALATE TO SENIOR DEVELOPER/TEST-WRITER`, `ESCALATE TO ARCHITECT`,
    `EXTENDED SCOPE`, Architect's four verdicts, `IAC VALIDATOR FAIL`), and a
    round-accounting table. Registered in `docs/llm/files.md`; the `AGENTS.md`
    bootstrap sequence now reads it. (H13)
  - **Architect verdicts** pinned to exactly four formats — `APPROVE`,
    `APPROVE WITH AMENDMENTS`, `CLARIFICATION REQUIRED`,
    `BLOCKING CONFLICT: <reason>`. (H1)
  - **Planner → Architect escalation** is now an explicit
    `ESCALATE TO ARCHITECT: <reason>` block with `Decision needed:` and
    `Context:` subsections; the plan still proceeds in parallel. (H8)
  - **Senior Developer `EXTENDED SCOPE: <files> — <reason>`** for in-module
    additions; cross-module needs become `CLARIFICATION REQUIRED`; the
    write-scope boundary stays hard; junior never extends scope. Planner plans
    the allowed-list at module granularity. (H3)
  - **Junior roles are single-attempt**: one pass, no retries, no scope
    expansion, then `ESCALATE TO SENIOR <ROLE>`. (H2)
  - **Reviewer** now takes a chain marker and carries a verdict-routing table
    for `code-only` / `deploy-only` / `iac`; junior escalations and
    clarifications do not consume a `dev→review→fix` round. (C4, C5)
  - **`deploy-only` chain** gains explicit Reviewer + optional Fixer steps, and
    Reviewer's read scope is extended to deploy artifacts in
    `docs/llm/boundaries.md`. (H9)
  - **Validator is a reporter**: emits each command's exit code + a short
    stderr/output tail and sets no policy. An **IaC Validator FAIL is terminal**
    — it emits an `IAC VALIDATOR FAIL` block, Coordinator escalates to the user,
    and there is no auto-revert to iac-developer/iac-test-writer. (H5, H10)
  - **IaC roles require a `## Disposable Target` section** in
    `docs/llm/ops/iac.md`; a missing file (wide divergence) or a missing section
    (narrow divergence) yields `CLARIFICATION REQUIRED` before any converge or
    state-verification run. (H12)
  - **Reviewer-loop glossary** in `docs/llm/pipeline.md` defines Attempt /
    Round / Escalation, cross-referenced by the `agents.md` round-accounting
    table. (C6, H6)
  - **DevOps context source** unbound from `kubectl`: reads
    `docs/llm/audit/**` + `docs/llm/ops/**` as its runtime-fact source.
  - **Fixer** never edits tests or policies in any chain; test/policy fixes
    re-route to Test-writer (`tests/**`) or iac-test-writer (`tests/iac/**`,
    `policies/**`).

### Fixed

## 0.1.9 - 2026-06-29

### Added
- **`iac` pipeline chain** for infrastructure-as-code milestones (terraform,
  opentofu, ansible, puppet, chef, helm, kustomize, kubectl, pulumi,
  cloudformation, crossplane). The chain runs Planner → optional Architect →
  `iac-test-writer` → `iac-developer` → Reviewer → optional Fixer → Validator,
  with an optional DevOps apply step only when the milestone explicitly requests
  apply against real infrastructure at a confirmed risk level. The chain has no
  junior tier — every IaC change works against real blast radius even when the
  source diff is small. Invoked via `enki pipeline:iac <prompt>`; never selected
  automatically from `code-only` to prevent accidental real-infra runs.
- **`iac-test-writer` role** (all three formats: `.claude/agents/`,
  `.opencode/agents/`, `.codex/agents/`) — writes failing IaC tests against a
  disposable target before any IaC code exists. Test Level Taxonomy:
  plan-as-contract, policy-as-code, converge-idempotence, state-verification.
  Test Double Policy ordered hierarchy (disposable real > emulator > recorded
  plan > fake inventory > stub). Negative-case Checklist covering drift,
  idempotence, no-op apply, blast radius, partial apply, secret handling,
  policy compliance, pinning, state backend, boundary, multi-env, time. Strictly
  limited to `tests/iac/**` and `policies/**`; never runs `apply`, `destroy`, or
  `import` against real infrastructure.
- **`iac-developer` role** (all three formats) — implements IaC source to make
  failing IaC tests pass against a disposable target. Code Quality Bar:
  correctness, fit, minimality, idempotence, blast radius, pinning, state
  backend, secret handling, policy compliance, observability, readability.
  Strictly limited to `terraform/**`, `ansible/**`, `puppet/**`, `chef/**`,
  `helm/**`, `k8s/**`, `infra/**`, `pulumi/**`, `cloudformation/**`,
  `crossplane/**`, and the matching IaC lockfiles; never touches
  `tests/iac/**`/`policies/**`; never runs apply/destroy against real
  infrastructure.
- **DevOps "IaC Handoff" section** (all three formats) — DevOps now accepts the
  approved IaC artifact handed off by the `iac` chain (terraform `plan -out`,
  ansible-playbook artifact, helm template, kubectl diff, pulumi preview, or
  CloudFormation change-set) and runs a 5-step pre-apply gate: artifact
  identity → target-env match → blast-radius re-check → R3/R4 risk approval →
  rollback path available. Post-apply verification re-runs idempotence,
  state-verification, and policy probes from `tests/iac/**`. DevOps must not
  re-plan-and-apply a fresh plan instead of the approved artifact, must not
  mutate IaC source during apply, and must not destroy without explicit R4.
- **`docs/llm/ops/iac.md`** — versioned project-owned seed (Template-Version 1)
  with the normative IaC rules: tool selection, source paths,
  `iac-developer` vs `iac-test-writer` write scopes, disposable target, allowed
  commands per role, allowed DevOps IaC apply commands, state backend, secret
  resolution policy, pinning policy, full apply procedure, rollback path,
  preflight requirements, and audit questions. `iac-test-writer` and
  `iac-developer` are read-only on this file; only Auditor and the user
  maintain it.
- **`docs/llm/audit/iac.md`** — versioned project-owned seed (Template-Version
  1) with read-only IaC evidence: IaC stack inventory, modules/roles/charts,
  providers, state backends, secret references, IaC test infrastructure, CI
  integration, drift evidence, and audit questions. Summary only; normative
  rules belong in `ops/iac.md`.
- **Two new Codex sandboxes** in `.codex/config.toml`:
  - `agent-iac-tests-only` — write `tests/iac/**` and `policies/**`; read all
    IaC source dirs and language sources; consumed by `iac-test-writer`.
  - `agent-iac-only` — write all IaC source dirs and `*.lock`; read
    `tests/iac/**` and `policies/**`; consumed by `iac-developer`.
- **Three new tests** in `tests/test_sync_file.py` locking the classification of
  `audit/iac.md` and `ops/iac.md` as versioned project-owned templates (not
  seed files), so a future installer refactor cannot accidentally start
  overwriting user-edited IaC ops rules or audit evidence on `enki update`.
- **Milestone spec `docs/llm/milestones/01-iac-roles.md`** documenting AC-1..
  AC-17, scope (in/out), constraints, and validation steps for the IaC chain
  rollout. Incident/SLO flows postponed to 0.1.10+.

### Changed
- **`AGENTS.md`** (root + template, kept identical): Pipeline Discipline section
  now lists the `iac` chain alongside `code-only`/`deploy-only`/`mixed`, plus
  six new key constraints covering the test-writer/developer split for IaC,
  the no-apply-against-real-infra rule, and the absence of a junior tier.
- **`docs/llm/pipeline.md`**: added the full `iac` chain diagram, the
  `enki pipeline:iac` mode description, two new context-passing rows
  (`iac-test-writer`, `iac-developer`), and two new model-table rows. IaC
  developer routes through `gpt-5.3-codex medium` (same CLI-niche discount
  rationale as DevOps); IaC test-writer routes through `gpt-5.4 medium`.
- **`docs/llm/boundaries.md`**: added two scope rows (`iac-test-writer` →
  `tests/iac/**`,`policies/**`; `iac-developer` → IaC source dirs + lockfiles)
  and extended the global mutation-command prohibition list to enumerate
  `terraform apply/destroy/import/state mv/state rm`, `opentofu apply/destroy`,
  `pulumi up/destroy/refresh`, `ansible-playbook` without `--check`,
  `puppet apply` against non-disposable, `chef-client` against non-disposable,
  `aws cloudformation create/update/delete-stack`, `helm install/upgrade/
  uninstall/rollback`, and `aws cloudformation execute-change-set`. Apply
  rights remain DevOps-only under `docs/llm/ops/iac.md`.
- **`docs/llm/audit/README.md`** (Template-Version 3 → 4): added an `iac` row to
  the evidence-routing table, added `iac.md` to the Read order, and added an
  Infrastructure-as-code bucket to the unset-summary skeleton.
- **`docs/llm/ops/README.md`**: added `iac.md` to the Read order with a guard
  ("only when the project ships IaC") so non-IaC projects do not get false
  positives from the file's presence.
- **`docs/llm/files.md`**: two new rows for `audit/iac.md` (project-owned
  versioned seed, normative rules in `ops/iac.md`) and `ops/iac.md`
  (project-owned versioned seed, authoritative for the `iac` chain and IaC
  apply).
- **`docs/llm/commands.md`**: documented `pipeline:iac` in the Registry and the
  Examples section, including the prerequisite that `docs/llm/ops/iac.md` must
  be filled before the chain runs.
- **Version bump**: `pyproject.toml` 0.1.8 → 0.1.9.

### Operational
- 13 roles (was 11) — `check_agent_parity.py` auto-detects the new pair from
  `.codex/agents/*.toml`.
- `PROJECT_OWNED_TEMPLATE_DIRS` already covers `docs/llm/audit/` and
  `docs/llm/ops/`, so no installer code change was required for the two new
  seed files — they classify automatically.

## 0.1.8 - 2026-06-22

### Added
- **`docs/llm/files.md`** — a canonical, Enki-managed map of every `docs/llm/**`
  file: path, update mode (Enki-managed / Enki-managed seed / project-owned
  versioned seed), one-line purpose, and the authority for each concern. It is a
  *map*, not a new authority: it links to `docs/llm/boundaries.md` for write
  permissions and to `docs/llm/audit/README.md` for evidence routing rather than
  duplicating them. Not project-owned and carries no `Template-Version`, so
  `enki update` overwrites it like `pipeline.md` / `boundaries.md`.
- **Single file-map reference in every role** (all three formats for all 11
  agents): one identical sentence pointing each agent at `docs/llm/files.md` as
  the canonical file map. Adding a new `docs/llm/**` file now means editing one
  table row instead of hunting scattered per-agent path lists.
- **Seed-file class in the installer** (`src/enki/cli.py` and
  `scripts/sync_agent_flow.py`, kept identical): `docs/llm/STATE.md` and
  `docs/llm/tech-debt.md` are now `SEED_TEMPLATE_FILES` — created by
  `enki update` when absent, then never overwritten regardless of content (no
  `Template-Version`, no `.enki/reference/**` machinery). The third update class
  sits in `sync_file` after the create/same checks and before the project-owned
  branch, with a `RuntimeError` guard against a path being both seed and
  project-owned. `docs/llm/files.md` records both files as `Enki-managed seed`.
- **First test suite in the repo** — `tests/test_sync_file.py` (pytest, run via
  `uv run pytest`) locks the five `sync_file` update classes: create-when-absent,
  same, seed-preserved, enki-managed-overwrite, project-owned-skip, plus the
  seed/project-owned mutual-exclusion guard. This is a regression net for the
  data-loss fix below. Added a `dev` dependency group (`pytest>=8`) and a
  `tool.pytest.ini_options` block to `pyproject.toml`, and a `.gitignore` for
  Python/test artifacts.
- **`scripts/check_files_map.py`** — a drift guard (sibling to
  `check_agent_parity.py`) that fails when `docs/llm/files.md` and the actual
  `docs/llm/**` file set disagree, so the map cannot silently rot the way the
  flow README's inventory previously did.

### Fixed
- **`enki update` destroyed Coordinator state.** `docs/llm/STATE.md` (the
  per-session handoff log) and `docs/llm/tech-debt.md` (the debt ledger) were
  neither project-owned nor protected, so `sync_file` overwrote a user's living
  state once it differed from the template. They are now seed files (see above)
  and survive every update; deleting one re-seeds it on the next update.

### Changed
- **`flows/agent-pipeline/README.md`**: replaced the hand-maintained `docs/llm/**`
  contents list with a pointer to `templates/docs/llm/files.md`, removing the
  duplicate inventory that drifted from the actual file set.
- **Auditor** (all three formats): brought the last old-generation role up to the
  same rigor as the Jun-22 cohort, completing the role-rigor migration.
  - Replaced the hard-coded, partial `Audit docs updated` example list (which
    omitted real files like `risks.md` / `questions.md` and read as exhaustive)
    with two illustrative rows plus an explicit "destinations come from the
    routing table in `docs/llm/audit/README.md`, not from this list" disclaimer.
  - Added an **Audit Quality Bar** (10 criteria — evidence grounding,
    fact/assumption separation, routing fidelity, staleness handling, permission
    conservatism, secret hygiene, question economy, template integrity, debt
    capture, minimal duplication), mirrored as a self-check block in the report
    format so the role evaluates itself before returning, like Planner /
    Developer / Reviewer.
  - Added **Confidence labeling**: every fact and finding carries one evidence
    level on a single source axis — `[verified]` / `[user]` / `[assumption]` —
    placed in an audit file's evidence/source column and in brackets after each
    report finding. A fact that affects security, permissions, data safety, or
    operational authority may never be an `[assumption]`; it is verified,
    user-sourced, or an open question. Freshness is explicitly a separate axis,
    handled by the refresh flow (re-verify, then update or remove), not by an
    evidence-level tag.
  - Added an **Anti-Patterns** section (record-belief-as-fact, authorize-from-
    example, fill-unset-from-convention, ask-already-answered, copy-instead-of-
    link, ignore-routing-table, miss-adjacent-impact-on-focused-audit, let-stale-
    fact-survive-refresh).
  - Added two **Stop Conditions**: a focused audit that surfaces a contradiction
    with an out-of-scope audit file, and a missing/malformed routing table that
    leaves the destination undeterminable.
  - Rewrote the **description** to encode the contract (read-only; evidence-backed
    and confidence-tagged; unknowns stay unset; no permission inference from
    convention/examples; no secret values; CLARIFICATION over guessing).
  - Aligned the report format to the project style (em-dash list separators).
  - Added a `What You Do` step to update the Audit overview block in
    `docs/llm/audit/README.md` (last audit date, audited-by, repository purpose,
    confidence) — the routing table assigns that block to the auditor, but no
    step previously told the role to maintain it.
  - Made the stale-fact rule deterministic: update the fact when the thing it
    describes still exists, remove it when the thing no longer exists.
  - Corrected the Stop Conditions header — `instead of recording evidence or
    writing rules` — since several conditions concern audit facts, not just ops
    rules.
  - Removed the duplicate "authorize-from-example" anti-pattern (the same rule
    already lives in Evidence Rules as a hard rule).
- **`docs/llm/files.md`** header: clarified that only `files.md` itself is
  overwritten on update; other rows have their own update mode (do not assume
  every row is overwritten). Rewrote the `Enki-managed seed` definition to match
  the new installer behavior (created when absent, preserved thereafter,
  re-seeded if deleted).
- **`docs/llm/boundaries.md`** (root + template): added `docs/llm/files.md` to
  the hard-prohibition list, so agents may not edit the Enki-managed file map
  without an explicit user request (it sat unprotected next to `pipeline.md` /
  `boundaries.md`).
- **`AGENTS.md`** (root + template): New Session Bootstrap now reads
  `docs/llm/files.md` so the Coordinator learns the file map at session start.
- **`AGENTS.md` (Hard Rule #7) and `flows/agent-pipeline/README.md`** now
  document the seed-file class alongside versioned project-owned templates, so
  the update contract is complete: seed files are unversioned living state
  (created once, never overwritten, no `.enki/reference/**` merge), distinct from
  versioned project-owned templates.
- **`docs/llm/files.md` Update modes**: disambiguated the word "seed" — a
  *seed file* (`SEED_TEMPLATE_FILES`, unversioned living state) versus a
  *versioned project-owned template* (`PROJECT_OWNED_TEMPLATE_DIRS`,
  `Template-Version` + reference merge) — since both modes previously read as
  "seed".
- **Stopped tracking build artifacts**: removed five committed `__pycache__/*.pyc`
  files from version control (now covered by the new `.gitignore`).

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
