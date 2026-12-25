# Agent Registry

This file is **Enki-managed**: `enki update` overwrites it. It is the canonical
registry of pipeline roles, the level each role exists at, and the structured
response contracts each role may emit when it cannot or will not produce a
normal deliverable.

This file is **not** the authority for:

- pipeline choreography and chain sequencing — see `docs/llm/pipeline.md`;
- per-agent write/read scopes — see `docs/llm/boundaries.md`;
- chat command grammar — see `docs/llm/commands.md`;
- file-map of `docs/llm/**` — see `docs/llm/files.md`.

When those authorities and this registry disagree, the authority wins; treat
the mismatch as drift to fix.

## Role registry

| Role | Level | Chains | System prompt files |
|------|-------|--------|---------------------|
| Coordinator | single-tier (this chat / primary agent / main Codex thread) | all | — (not a subagent) |
| Planner | single-tier | `code-only`, `deploy-only`, `iac`, `mixed` | `.claude/agents/planner.md`, `.opencode/agents/planner.md`, `.codex/agents/planner.toml` |
| Architect | single-tier (optional, on Planner escalation) | `code-only`, `deploy-only`, `iac`, `mixed` | `.claude/agents/architect.md`, `.opencode/agents/architect.md`, `.codex/agents/architect.toml` |
| Test-writer (senior) | senior (default) | `code-only`, `mixed`, `fix`, `code` | `.claude/agents/test-writer.md`, `.opencode/agents/test-writer.md`, `.codex/agents/test-writer.toml` |
| Test-writer-Junior | junior (Planner; Coordinator in `fix`/`code`) | `code-only`, `mixed`, `fix`, `code` | `.claude/agents/test-writer-junior.md`, `.opencode/agents/test-writer-junior.md`, `.codex/agents/test-writer-junior.toml` |
| Developer (senior) | senior (default) | `code-only`, `mixed`, `fix`, `code` | `.claude/agents/developer.md`, `.opencode/agents/developer.md`, `.codex/agents/developer.toml` |
| Developer-Junior | junior (Planner; Coordinator in `fix`/`code`) | `code-only`, `mixed`, `fix`, `code` | `.claude/agents/developer-junior.md`, `.opencode/agents/developer-junior.md`, `.codex/agents/developer-junior.toml` |
| iac-test-writer | single-tier (no junior variant) | `iac` | `.claude/agents/iac-test-writer.md`, `.opencode/agents/iac-test-writer.md`, `.codex/agents/iac-test-writer.toml` |
| iac-developer | single-tier (no junior variant) | `iac` | `.claude/agents/iac-developer.md`, `.opencode/agents/iac-developer.md`, `.codex/agents/iac-developer.toml` |
| Reviewer | single-tier | `code-only`, `deploy-only`, `iac`, `mixed`, `fix`, `code`; `review code/full` project scope | `.claude/agents/reviewer.md`, `.opencode/agents/reviewer.md`, `.codex/agents/reviewer.toml` |
| Security Reviewer | single-tier (explicit security review) | `code-only`, `deploy-only`, `iac`, `mixed`, `fix`, `code`, `audit`; required in `review sec/full`, otherwise optional explicit | `.claude/agents/security-reviewer.md`, `.opencode/agents/security-reviewer.md`, `.codex/agents/security-reviewer.toml` |
| Fixer | single-tier (optional, on Reviewer findings) | `code-only`, `deploy-only`, `iac`, `mixed` | `.claude/agents/fixer.md`, `.opencode/agents/fixer.md`, `.codex/agents/fixer.toml` |
| DevOps | single-tier | `deploy-only`, `mixed`, optional in `iac` for apply | `.claude/agents/devops.md`, `.opencode/agents/devops.md`, `.codex/agents/devops.toml` |
| Auditor | single-tier | invoked via `enki audit` or for authorized audit/ops documentation in `fix` | `.claude/agents/auditor.md`, `.opencode/agents/auditor.md`, `.codex/agents/auditor.toml` |
| Validator | single-tier | milestone chains; `review full` test/coverage execution | `.claude/agents/validator.md`, `.opencode/agents/validator.md`, `.codex/agents/validator.toml` |

The system prompt body must be byte-identical across the three formats for the
same role (`.claude/agents/<name>.md`, `.opencode/agents/<name>.md`,
`.codex/agents/<name>.toml`'s `developer_instructions`). Frontmatter/config
syntax differs by tool. Parity is enforced by
`scripts/check_agent_parity.py`.

## Prompt layout and adapter metadata

Every role body uses these seven outer (`##`) sections, in this order:

1. `Purpose`
2. `Inputs and prerequisites`
3. `Scope and prohibitions`
4. `Workflow`
5. `Quality checks`
6. `Stop and escalation`
7. `Output format`

Role-specific sections live below these as subsections. Headings inside fenced
report examples are literal output examples, not part of the outer layout.
Reordering sections must preserve substantive instructions, role permissions,
model settings and report examples; it does not add completion requirements.

The development checker `scripts/check_agent_parity.py` reads the selected
flow's `Role registry` table above. Each subagent row must have exactly one
path per adapter with the same role stem. Only the explicit Coordinator row is
excluded. Empty or malformed registries, duplicate rows/paths, and missing or
extra roles in any adapter fail validation.

The checker validates Enki's current adapter contract, not the complete vendor
configuration schemas:

| Adapter | Required metadata |
|---------|-------------------|
| Claude | `name` matching the filename; nonempty string `description`, `model`, `effort`, and comma-separated `tools`. |
| OpenCode | Nonempty string `description`, `model`, `effort`; `mode: subagent`; mappings with `thinking.type: adaptive` and `permission.edit: allow` or `deny`. |
| Codex | `name` matching the filename; nonempty string `description`, `model`, `model_reasoning_effort`, `developer_instructions`. |

YAML frontmatter is parsed safely with duplicate keys rejected; TOML uses the
standard parser. Descriptions and prompt bodies must match across the three
adapters. Model names, effort and tool settings remain adapter-specific;
validation does not assert a current vendor model catalog. Optional metadata
fields are not rejected merely because they are outside this contract.

Install the development dependencies with `uv sync --dev`, then run
`uv run --dev python scripts/check_agent_parity.py` (optionally `--flow <name>`
and `--diff`). PyYAML is a development dependency only; the installer runtime
remains dependency-free. Missing PyYAML produces setup guidance. Exit 0 means
the full inventory, metadata and bodies passed; exit 1 reports validation or
setup errors. The prompt-layout regression tests check the outer section order.

## Response contracts

Any agent may return one of the structured blocks below instead of a normal
deliverable. These are the only structured signals the Coordinator interprets.
Anything else is treated as a normal deliverable and judged on content.

### `CLARIFICATION REQUIRED`

Emitted by **any role** when the milestone spec, plan, or upstream artifact is
ambiguous and the agent refuses to guess (`AGENTS.md` hard rule #1).

```
CLARIFICATION REQUIRED
Questions:
1. ...
2. ...
What I will not do until answered:
- ...
```

- Coordinator stops the pipeline, forwards the block to the user **verbatim**,
  waits for an answer, then resumes from the same step with the answer added
  to context.
- Does **not** consume a `dev->review->fix` round.

### `ESCALATE TO SENIOR DEVELOPER`

Emitted by **Developer-Junior** for a concretely required operation outside
its approved scope/role limits, or a failed first permitted attempt. Level
selection belongs to Planner/Coordinator under `docs/llm/level-selection.md`;
the executor does not repeat eligibility classification.

```
ESCALATE TO SENIOR DEVELOPER
Reason: <required out-of-scope operation or failed first-attempt check>
```

- Coordinator re-routes the task to senior `developer` without user
  involvement.
- Does **not** consume a `dev->review->fix` round.

### `ESCALATE TO SENIOR TEST-WRITER`

Emitted by **Test-writer-Junior** for a concretely required operation outside
its approved scope/role limits, or a failed first permitted attempt per AC.
Planner/Coordinator own eligibility selection under `docs/llm/level-selection.md`.

```
ESCALATE TO SENIOR TEST-WRITER
Reason: <required out-of-scope operation or failed first-attempt check>
```

- Coordinator re-routes the milestone to senior `test-writer` without user
  involvement.
- Does **not** consume a `dev->review->fix` round.

### `ESCALATE TO ARCHITECT`

Emitted by **Planner** when a design decision needs Architect-level reasoning
(multi-module contract change, new dependency, security/runtime boundary,
schema decision, blast-radius ≥ R3 for IaC).

```
ESCALATE TO ARCHITECT: <one-line reason>
Decision needed: <the specific question Architect must answer>
Context: <relevant facts: paths, prior decisions, constraints>
```

- Coordinator routes to Architect with this block + the spec. Architect
  responds with one of its four formats (see below).
- Does **not** consume a `dev->review->fix` round.

### `EXTENDED SCOPE`

Emitted by **senior Developer** (only) when the implementation needs files
outside the Planner's explicit allowed-list but within the **same module /
scope**.

```
EXTENDED SCOPE: <comma-separated paths> — <reason>
```

- Coordinator validates the same module/scope, unambiguous ownership and immutable role category/domain ceiling. Only after Coordinator approves an updated exact invocation plan may Developer write the added paths; no agent can self-authorize or reclassify them. If any path crosses a module boundary,
  Developer must instead return `CLARIFICATION REQUIRED`.
- Junior-level Developer never emits `EXTENDED SCOPE`; it must escalate to
  senior instead.
- Does **not** consume a `dev->review->fix` round.

### Architect response formats

Architect returns exactly one of:

- `APPROVE` — the Planner's escalation question is answered, no amendments
  needed. Body explains the decision.
- `APPROVE WITH AMENDMENTS` — decision is yes-with-changes. Body lists the
  amendments the plan must adopt before execution.
- `CLARIFICATION REQUIRED` — Architect cannot decide without more user input.
  Same block format as the generic `CLARIFICATION REQUIRED` above.
- `BLOCKING CONFLICT: <one-line reason>` — the request conflicts with a
  durable architectural decision (existing ADR, security boundary, contract).
  Body cites the conflict and proposes the path forward (revise milestone,
  open new ADR, etc.). Coordinator routes this block to the user verbatim.

### IaC-mode terminal escalation (Validator)

A required assertion failure takes precedence over skipped checks. Report
all blockers alongside FAIL. Without a failure, any skip or missing evidence
requires clarification. Only a complete successful validation permits PASS.

Validator in the `iac` chain returns a terminal-escalation block on FAIL
(plan-as-contract divergence, drift, policy violation, artifact identity
mismatch). The IaC pipeline does **not** auto-revert to iac-developer or
iac-test-writer on Validator failure; Coordinator forwards the execution facts
unchanged and adds a separately attributed recommended next step. Validator does
not diagnose the failure or propose fixes; Coordinator supplies the stage and
expected-result assertion contract before invocation.

```
IAC VALIDATOR FAIL
Stage: <plan-as-contract | drift | policy | artifact-identity>
Expected: <what the test/policy/artifact required>
Observed: <what the run produced>
Artifact: <path + hash + git ref + target + pinned version for a versioned store>
```

## Round accounting

The Reviewer-loop glossary lives in `docs/llm/pipeline.md`. Quick reference:

| Event | Consumes a round? |
|-------|-------------------|
| Each completed Reviewer verdict (APPROVE or NEEDS_FIXES), including a re-review after Fixer or test-bug correction | yes (one review) |
| Authorized correction pass after review 1 or 2 | no; the next review is mandatory |
| `ESCALATE TO SENIOR DEVELOPER` from Developer-Junior | no |
| `ESCALATE TO SENIOR TEST-WRITER` from Test-writer-Junior | no |
| `ESCALATE TO ARCHITECT` from Planner | no |
| `CLARIFICATION REQUIRED` from any role | no |
| `EXTENDED SCOPE` from senior Developer (in-module) | no |
| `IAC VALIDATOR FAIL` (terminal — pipeline stops) | n/a |

The hard limit is three reviews and two correction passes per task in `fix`/`code`,
and per milestone in `code-only`, `deploy-only`, `iac` and `mixed`. After fixes
requested by review 2, review 3 is mandatory. Any changes required by review 3
escalate to the user through Coordinator; no automatic third correction or
fourth review is allowed. Clarification pauses and author changes do not reset
the count. In `iac`, these bounds apply only up to Validator; Validator FAIL is
terminal and is not a review.

## Compute profiles

The registry above identifies logical roles and their permissions. Native adapter
model/effort metadata is the default baseline, not the only compute profile.
Coordinator resolves profiles from model-profiles.toml, modes.toml and
pipeline-profiles.toml under model-selection.md before invocation. Junior/senior
selection stays independent; a stronger model never broadens a junior role.
Do not add physical agent variants to the registry merely to represent compute
profiles. Native host support and actual parameters must be verified separately.

## Fix dispatch

Coordinator authors the short plan and expected-behavior contract for `fix` and
selects Developer/optional Test-writer levels under level-selection.md. These
replace Planner/milestone inputs only in this workflow. Reviewer receives the
execution marker `fix`, and approval routes to Coordinator for final checks,
without a separate Validator. Guard plans still use active phase `code-only`.
No role gains new categories or domains. Planner, Architect, Fixer and Validator
are not invoked in `fix`; corrections return to their category's allowed author.

## Task inputs

For a selected `T-...` task, pass its saved acceptance contract plus applicable
parent milestone constraints instead of a milestone spec. Planner still plans
`full`/`plan`/`iac`; Coordinator plans `fix`/`code`. Implementation/test/review roles
receive only the selected task's scope and exact classified paths. Task state
is maintained solely by Coordinator, outside delegated snapshots. No new role,
model tier, guard chain or category grant is introduced.

## Code dispatch

For enki code T-001, Coordinator supplies the saved task contract and its own
short exact-path plan. Select levels under level-selection.md; dispatch
necessary Test-writer, Developer and independent Reviewer, plus Security Reviewer
only when explicitly requested under pipeline.md. Reviewer marker code
routes approval to Coordinator for final checks. No Planner, Architect, separate
Fixer or Validator is invoked. Guard phase remains code-only and all write grants
remain unchanged. Corrections route to the permitted author, not a new role.
For application architectural/public-contract or migration-source concerns,
Coordinator follows pipeline.md's Code workflow choice: warning and explicit
Continue code / Switch to full. An informed choice to retain code is binding;
agents must not require Architect or refuse solely for the accepted workflow
concern. Concrete missing facts, role boundaries and approvals still apply.

## Security Reviewer dispatch and output

security-reviewer is dispatched only for an explicitly authorized security-review
scope: required by review sec/full, optional in eligible implementation/audit flows. It does not replace Reviewer, Validator or Auditor.
Use the active code-only/deploy-only/iac guard phase with allowed = []; standalone
project/audit/review invocation uses code-only. No new guard chain is introduced. In code/fix it is an optional additional check, not Planner/Architect.

The role owns the evidence/coverage criteria for FINDINGS, NO_CONFIRMED_FINDINGS
and INCOMPLETE in its shared prompt; these are not Reviewer APPROVE/NEEDS_FIXES
verdicts. INCOMPLETE does not finish a required security check. Coordinator owns
clarification, remediation routing, documentation persistence and risk decisions.
The new role never changes checkout files or starts its own fix loop. See
pipeline.md's Optional security review for integration and review-loop handling.

## Standalone review dispatch

review is an analysis execution marker, not an implementation-review chain.
Coordinator supplies the selected Reviewer protocol with each invocation under
pipeline.md's Agent handoffs. Reviewer uses project scope for code/full and returns evidence/coverage with
COMPLETE or INCOMPLETE, without APPROVE/NEEDS_FIXES or correction-round routing.
Security Reviewer uses its existing project scope for sec/full and preserves its
own findings/evidence statuses. Validator executes supplied tests/coverage only
for full; Coordinator analyzes coverage and consolidates the results. No task
state transitions or automatic author calls occur. All invocations use the
existing code-only guard phase with allowed = []. See pipeline.md.
