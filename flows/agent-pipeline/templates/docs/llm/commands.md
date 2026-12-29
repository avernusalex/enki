# Enki Command Convention

This file is the single source of truth for how a user invokes Enki flows from
chat. It is **Enki-managed**: it is overwritten by `enki update` and must stay
consistent with upstream. Do not add project-local commands here. To add or
change a command, open a pull request against the upstream Enki repository.

## Execution environments

`enki` means two different things in two different environments. This is not a
collision — the environment disambiguates:

- **Terminal:** `enki` manages installation, references, project coordinators,
  and repository memory. `enki memory server` configures the user's default
  server. `enki memory use` selects local or external memory for this Git clone
  across chat sessions.
- **Chat:** a message to the agent that starts with `enki ` (note the trailing
  space) is a **flow command** interpreted by the Coordinator.

## Grammar

```
enki <command> [mode <name>] <prompt>
```

- `enki` — reserved activation prefix. A chat message that starts with `enki `
  is a flow command. Any other message is ordinary conversation.
- `<command>` — which flow to run. One of `full`, `fix`, `code`, `plan`, `iac`, `audit`,
  `sync`, `task`, `review`. There is no nested `<flow>:<mode>` form. `task` has the explicit
  management subcommands below; optional mode precedes the subcommand.
- `mode <name>` — **optional**. Selects an enabled compute mode from
  `docs/llm/modes.toml`; omitted/default uses pipeline defaults. See
  `docs/llm/model-selection.md` for resolution, native application and reporting.
- `<prompt>` — free text: either a goal to turn into a spec, or a selector for
  an existing artifact (e.g. a milestone number/name). For `review`, the argument
  is exactly one subtype `code`, `sec` or `full`, not free text or a task ID.
  `audit` accepts a focus
  area or empty. `sync` accepts an optional note or empty. `fix` requires a
  problem description or an unambiguous reference to a problem already in chat;
  its prompt is not a milestone selector. All five execution/planning flows
  also accept an explicit saved task ID such as T-001.

## Coordinator dispatch

Use the installed process context and local actions in AGENTS.md. Keep the
chat command as the report identity even when its pipeline name differs.
Validate grammar and mode before report start. Start the report before
resolving a selected task or spec. Initialize the route once the prerequisites
and any user choices are known. Refer to [ADR 0007](decisions/0007-coordinator.md)
for the receipt fields. Terminal installation and memory tools stay independent.

1. The message does not start with `enki ` → ordinary conversation; explicit
   command grammar is not active. For an actionable request to correct a local
   defect, use the `fix` suitability rules below. Questions and discussions do
   not start a flow. Do not automatically select `full`.
2. Parse `<command>`. If it is not in the registry → reply
   `unknown flow. Available: full, fix, code, plan, iac, audit, sync, task, review` and STOP. Do not
   guess.
3. Parse optional `mode <name>` immediately after the command, before task
   subcommand or other arguments. Load and validate the three catalogs under
   model-selection.md; mode names and enablement come from modes.toml, not a
   hardcoded list. default is implicit and resolves to balanced. cost-efficient returns
   `mode 'cost-efficient' was renamed to 'efficient'`. Unknown names list available
   modes; disabled names return `mode '<name>' disabled`. Stop without fallback
   or starting a run on invalid mode. No --mode alias is provided.
   Then, for task, dispatch create/list/delete under the task grammar below;
   missing/unknown subcommands return `Available task subcommands: create, list,
   delete`. Task management does not execute implementation. All nine commands,
   including sync/task, accept the common optional mode syntax. A valid mode is
   not evidence that the running Coordinator's model changed.
4. For `review`, require exactly one subtype `code`, `sec` or `full` after the
   common optional mode. Missing/unknown subtype or extra arguments return
   `review requires exactly one subtype: code, sec, full` without starting a run.
   No default subtype, security alias, task resolution or generated spec is used.
   Dispatch the independent Standalone project review in pipeline.md, with report
   command review. `full` as a subtype does not dispatch the full implementation
   flow. Otherwise, `code` requires exactly one canonical saved task ID such as `T-001`.
   Missing IDs, free text, milestone selectors or extra prompt text fail with
   `code requires a saved task ID (e.g. T-001)`; never generate a spec or task.
   For `fix`, `code`, `full`, `plan` and `iac`, first recognize a `T-...` task
   selector under tasks.md. Resolve it without generating a milestone or
   asking for routine acceptance confirmation. Missing/deleted/invalid task
   selectors fail explicitly. The task contract is the selected executable unit,
   not its parent. Otherwise, for `full`, `plan`, and `iac`, resolve `<prompt>`:
   - It looks like the number or name of an existing artifact (e.g. `01`,
     `01-jwt`) → **selector**: read that artifact directly.
   - Otherwise → **generation**: build a draft spec from the prompt text.
5. For those three commands, if generation: show the draft (Goal + Acceptance Criteria) and wait for the
   user to confirm the acceptance criteria. Do not run the flow on invented
   acceptance criteria — they define the whole downstream contract
   (`AGENTS.md` hard rule #1).
6. `fix` uses the stated problem and known expected behavior directly, without
   generating a milestone spec or requiring routine acceptance confirmation.
   If the problem or expected behavior is unclear, return `CLARIFICATION REQUIRED`
   before editing. Run the shortened workflow in pipeline.md.
7. `audit` uses its prompt as a focus and `sync` as a note; neither generates
   a milestone spec. After confirmation where required (or a selector hit),
   run the command's flow per
   `docs/llm/pipeline.md`.

## Registry

| Command | Effect | `<prompt>` is |
|---------|--------|---------------|
| `task` | Manage persistent tasks with `create`, `list`, `delete`; never execute implementation. | an optional mode followed by a task management subcommand |
| `full` | Run the full milestone chain (Planner → … → Validator) per `docs/llm/pipeline.md`. Coordinator selects `code-only` / `deploy-only` / `mixed` from the spec; never selects `iac` automatically. | a task ID, milestone selector, or goal to generate a milestone spec from |
| `code` | Implement a bounded saved application task: Coordinator short plan → optional Test-writer → Developer → Reviewer → Coordinator checks. No Planner, milestone file or Validator. | exactly one saved task ID, e.g. T-001 |
| `fix` | Correct a local defect or implement a selected bounded feature task: Coordinator short plan → optional Test-writer → Developer → Reviewer → Coordinator checks. No Planner, milestone file or Validator. | a task ID, required problem description or clear reference to a problem in chat |
| `plan` | Run planning only (Planner, plus Architect if escalated). Produce a plan, no tests or implementation. | same as `full` |
| `iac` | Run the `iac` chain per `docs/llm/pipeline.md` (Planner → [Architect] → `iac-test-writer` → `iac-developer` → Reviewer → [Fixer] → Validator → [DevOps apply, only if the milestone explicitly requests apply against real infrastructure with a confirmed risk level]). Requires `docs/llm/ops/iac.md` filled (disposable target, allowed commands, state backend, rollback). | a task ID, milestone selector, or goal to generate an IaC milestone spec from |
| `audit` | Run Auditor over the repository; write `docs/llm/audit/**` and `docs/llm/ops/**` from evidence and user answers. | the focus area, or empty for a full audit |
| `review` | Independent whole-project analysis: code = Reviewer; sec = Security Reviewer; full = both + all test suites + measured coverage analysis. No automatic fixes. | exactly code, sec or full after optional mode |
| `sync` | Refresh the current handoff in the selected memory backend; Coordinator profile follows model-selection.md. | empty, or a note about what changed |

## Compute modes

The authoritative mode registry is `docs/llm/modes.toml`. Role compute profiles
are in model-profiles.toml; omitted/default assignments and mode overrides are
in pipeline-profiles.toml. See model-selection.md for the exact schema and native
application protocol. Modes change model/effort only: they never change roles,
junior eligibility, Architect triggers, permissions, tests or review-loop limits.

| Mode | Initial status |
|------|----------------|
| default / omitted | Resolve to balanced in every pipeline; same as explicit mode balanced, including overrides. |
| efficient | Enabled; renamed from cost-efficient, without an alias. |
| balanced | Enabled; current working balance. |
| quality | Enabled; stronger analysis profiles. |
| max | Enabled; strongest configured role profiles. |
| fast | Disabled until a complete latency-oriented policy is configured. |

To enable/disable a catalog mode, set enabled = true/false; enabled mappings must
be complete and reference existing profiles for every role/runtime. Apply native
model/effort settings before dispatch or request a supported alternative; do not
pretend a prompt or parsed mode switched the host model. Coordinator's main-chat
settings require the explicit session/deviation handling in model-selection.md.

## Examples

```
enki full add JWT auth to the login endpoint
  → generation: draft milestone → confirm acceptance criteria → full chain

enki full 01
  → selector: resolve the milestone from the selected memory backend

enki full mode default 01
  → identical to `enki full 01`

enki full mode quality 01
  → full chain using quality profiles from the catalogs

enki code T-001
  → saved task → short plan → necessary tests → implementation → review → checks

enki code mode default T-001
  → identical to enki code T-001

enki code mode fast T-001
  → mode 'fast' disabled

enki code 01
  → code requires a saved task ID (e.g. T-001)

enki fix исправь падение при пустом списке
  → short plan → missing regression test, if needed → implementation → review → checks

enki fix mode fast исправь падение
  → mode 'fast' disabled

enki plan design the payments migration, do not implement
  → planning only: Planner (+Architect), no Test-writer/Developer

enki iac pin terraform aws provider to 5.x and add a regression policy
  → iac chain: Planner → iac-test-writer → iac-developer → Reviewer → Validator
    (no DevOps apply unless the milestone explicitly asks for it)

enki audit security surface of the payments module
  → Auditor writes docs/llm/audit/**

enki sync
  → refresh the handoff in the selected memory backend

enki sync mode default
  → refresh state using pipeline defaults; no implied main-chat model switch

enki code mode efficient T-001
  → saved task with efficient role profiles and unchanged verification gates

enki full mode max T-001
  → full chain with max profiles for the roles actually invoked

enki task mode balanced list
  → task management using the Coordinator session protocol

enki code mode cost-efficient T-001
  → mode 'cost-efficient' was renamed to 'efficient'

enki review code
  → whole-project development/language-pattern review, no implementation

enki review sec
  → deep Security Reviewer project analysis

enki review full
  → both analyses + all discovered suites + measured coverage/gap analysis

enki review mode quality full
  → same full review scope using quality compute profiles

enki review security
  → review requires exactly one subtype: code, sec, full

enki frobnicate foo
  → unknown flow. Available: full, fix, code, plan, iac, audit, sync, task, review
```

## Shared command reporting lifecycle

After command/mode validation (and review subtype validation), start a run with the installed
`.enki/run_report.py` **before** spec resolution, planning, audit or sync work.
All nine commands use `docs/llm/reporting.md`; preserve requested mode/profile
in plan/handoff and invocation summaries under model-selection.md. Reporting is not a `full`-only
pipeline stage and adds no chat command or preset. An invalid command or preset
still returns its specified error without running a flow.

Record role calls, follow-ups, outcomes and safe findings. On generated-spec
confirmation or any clarification, seal a paused report and retain the run ID.
The answer resumes the same run in a new immutable epoch. Successful, failed and
interrupted flows also seal and publish a report. Complete all operational work
before sealing; the final response publishes the outcome and report paths.
Reporting errors are separate diagnostics and never replace the flow outcome.

## Local fix routing

Explicit `enki fix` and ordinary actionable requests such as "исправь вот это"
use the same suitability assessment. `fix` is for a bounded local defect with
known expected behavior: a bug, typo or small non-deployment configuration or
documentation correction. Ordinary conversation remains outside the reserved
command grammar; when its fix route is selected, record the run as command `fix`
and use the same guard, review and reporting lifecycle.

Without a selected persisted task, new functionality does not qualify.
A selected task may use `fix` for a bounded small feature. In every `fix`, public
contract changes, migrations, IaC, deployment or unbounded work do not qualify. Explain the
scope mismatch and propose the appropriate workflow (`plan`, `full`, `iac` or
`audit`); wait for the user's choice instead of promoting automatically. An
unclear intended result requires clarification, not a guessed contract. A
missing explicit `fix` prompt requires a problem description unless chat context
already identifies it unambiguously. Mode validation precedes fix work under model-selection.md, exactly as for
other commands; mode never broadens fix suitability.

Start reporting as `fix` before investigation/short planning, including inferred
fix work; seal a paused report if clarification or workflow selection is needed.
An invalid command or preset never starts a report. Flow selection does not
relax milestone requirements for tasks outside the local-fix scope.

## Task management grammar

```text
enki task [mode <name>] create <description>
enki task [mode <name>] create milestone <milestone-selector> <description>
enki task [mode <name>] list [all] [milestone <milestone-selector>]
enki task [mode <name>] delete <task-id>
```

`all` includes soft-deleted tasks. Management operations are Coordinator-only
and use reporting command `task`. Include the operation and task ID in the
final outcome alongside report links; use existing event summaries only when
those events actually occur. Do not invent journal note events or role calls.
No Planner or implementation roles are invoked by CRUD. Clarify missing intended
behavior or acceptance requirements before persisting a task; do not invent them.
Create records the user's contract and returns the ID without starting work.
Delete preserves the record/history and hides it from default lists; it does
not revert source changes or remove report artifacts. See tasks.md for helper
commands, schema, transitions and error behavior.

```text
enki task create milestone 01 добавить фильтр по статусу
  → create task T-001 linked to the existing milestone, no implementation
enki task list milestone 01
  → IDs, titles and statuses of associated visible tasks
enki task delete T-001
  → soft-delete, retain record/history
enki fix T-002
  → selected task contract, shortened workflow for a bounded correction or feature
enki code T-002
  → selected task contract, shortened application implementation workflow
enki full T-002
  → selected task contract, full workflow
enki plan T-002
  → plan only, execution status unchanged
enki iac T-003
  → selected IaC task; existing ops gates and explicit apply rules still apply
```

No `enki task T-001`/`enki task run` execution entrypoint is provided. Selecting
an unsuitable flow requires clarification or a proposed change and the user's
decision. A task ID is not permission to broaden the chosen flow or role grants.

## Code task routing

Select code explicitly with `enki code T-001`; it is for bounded application
features, behavior changes, refactoring or fixes with saved acceptance criteria.
Only a valid existing task is accepted; missing/malformed/deleted tasks stop
without creation, milestone generation or implementation. Done tasks do not reopen.
Invalid selection leaves task state unchanged and is reported as failed; a scope
or contract clarification uses the shared paused lifecycle. Modes are validated before task work through modes.toml; unknown/disabled modes
stop without silently selecting default. No inferred switch to code is introduced for ordinary chat requests.

For application architecture, substantial application scope, public-contract or
migration-source changes, warn and offer Continue enki code / Switch to enki full
using the host's native choice UI when available (numbered text otherwise).
Follow pipeline.md's Code workflow choice protocol. An informed choice to stay
in code overrides the workflow recommendation; do not refuse solely because an
Architect would normally be recommended or ask again for the accepted concern.
Coordinator records design decisions and continues the code chain with existing
coverage, review and verification requirements. Missing contract facts still
require targeted clarification. Unbounded criteria must be bounded, and actual
IaC/deploy/runtime operations retain separate role and approval limits; the choice
never grants those powers. No automatic full/iac transition is permitted.
Code is a chat command; it adds no installer terminal subcommand or guard chain.

## Security-review dispatch

`enki review sec` and `enki review full` explicitly require Security Reviewer in
project scope under pipeline.md. Existing eligible implementation/audit flows
may still dispatch it as an explicitly requested optional check. Audit keeps its
evidence/documentation ownership; code/fix keep their authors and review gates.
Compute mode selects a profile only after a role was actually authorized; mode
max alone never launches security review. Review code does not launch the
security role. The accepted subtype is sec, not security.
