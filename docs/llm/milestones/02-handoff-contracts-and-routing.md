# Milestone 02 — Handoff Contracts and Routing

## Type

`code-only`

## Version

`0.1.10`

## Goal

Harden the agent-pipeline's **handoff contracts**, **round accounting**, and
**chain routing** so that every cross-role signal has one canonical, observable
shape and one documented destination. Before this milestone, escalation and
verdict blocks were described prose-style and inconsistently across role
prompts; round accounting was ambiguous about junior escalations; the deploy
and IaC chains under-specified review/validation routing; and there was no
single registry of roles and their response contracts. This milestone pins all
of that down. It changes **only prompt text and documentation** — no runtime
code, no chain structure beyond what the prompts already implied, and it
preserves the per-file language convention (agent prompts and `agents.md` in
English; `pipeline.md` / `boundaries.md` in Russian).

## Acceptance Criteria

- [ ] AC-1 (C4). A `ESCALATE TO SENIOR DEVELOPER` block emitted by
  Developer-Junior re-routes the task to senior Developer **without consuming a
  `dev→review→fix` round**. This is stated in `pipeline.md` (Reviewer-loop →
  "Что НЕ тратит раунд") and in the `agents.md` round-accounting table.
- [ ] AC-2 (C5). A `ESCALATE TO SENIOR TEST-WRITER` block emitted by
  Test-writer-Junior re-routes the milestone to senior Test-writer **without
  consuming a round**, stated in the same two places. Reviewer's round-counting
  text confirms round counting starts from the first review of the diff, not
  from a junior escalation.
- [ ] AC-3 (C6). The Reviewer-loop glossary in `pipeline.md` defines the three
  terms **Attempt**, **Round**, and **Escalation** explicitly, and these are
  the terms used consistently across the role prompts and `agents.md`.
- [ ] AC-4 (H1). `architect.{md,md,toml}` (all three formats, identical body)
  define exactly four verdict formats — `APPROVE`, `APPROVE WITH AMENDMENTS`,
  `CLARIFICATION REQUIRED`, and `BLOCKING CONFLICT: <reason>` — and the
  Response Format leads with a `Verdict:` line drawn from that set. `agents.md`
  lists the same four under "Architect response formats".
- [ ] AC-5 (H2). Both junior roles pin a **one-attempt** rule: a single pass at
  the task, no retries, and never a scope expansion; if the first attempt does
  not land cleanly the role emits `ESCALATE TO SENIOR <ROLE>`. Stated as a Hard
  Rule and in the Escalation section of both `developer-junior` and
  `test-writer-junior`.
- [ ] AC-6 (H3). Senior `developer` defines an `EXTENDED SCOPE: <files> —
  <reason>` block usable only for files **within the same module/scope** as the
  Planner's allowed-list; a cross-module need becomes `CLARIFICATION REQUIRED`;
  the write-scope boundary (`tests/**`, `deploy/**`, …) remains hard. Junior
  Developer never emits `EXTENDED SCOPE`. `agents.md` records the contract and
  Planner plans the allowed-list at module granularity.
- [ ] AC-7 (H5). `validator.{md,md,toml}` state that Validator **reports raw
  signals** (each command's exit code + a short stderr/output tail) and **sets
  no policy** — the mechanical PASS/FAIL is only a restatement of exit codes,
  and what a FAIL *means* (retry / route to Fixer / escalate) is owned by
  Coordinator and Reviewer.
- [ ] AC-8 (H6). The Reviewer-loop glossary lives in `pipeline.md`, and the
  `agents.md` round-accounting table cross-references it; the two agree on which
  events do and do not consume a round (junior escalations, `ESCALATE TO
  ARCHITECT`, `CLARIFICATION REQUIRED`, and in-module `EXTENDED SCOPE` do not;
  a Reviewer→Fixer→re-Reviewer cycle does).
- [ ] AC-9 (H8). `planner.{md,md,toml}` emit an explicit
  `ESCALATE TO ARCHITECT: <reason>` block with `Decision needed:` and
  `Context:` subsections in the plan's `### Escalations` section; the rest of
  the plan still proceeds in parallel, and the block does not consume a round.
- [ ] AC-10 (H9). The `deploy-only` chain in `pipeline.md` includes a Reviewer
  step and an optional Fixer step (same 2-round bound); the Reviewer routing
  table covers `deploy-only`; and `boundaries.md` extends Reviewer's read scope
  to deploy artifacts across all chains.
- [ ] AC-11 (H10). An IaC Validator FAIL is **terminal**: `validator` emits a
  structured `IAC VALIDATOR FAIL` block (Stage / Expected / Observed / Artifact
  / Recommended next step), Coordinator forwards it to the user verbatim, and
  there is **no auto-revert** to iac-developer or iac-test-writer. Stated in
  `pipeline.md` (iac chain), the Reviewer routing table, `validator`, and
  `agents.md`.
- [ ] AC-12 (H11). `planner` **references** the junior Triviality Checklists by
  role file (`developer-junior`, `test-writer-junior`) for level selection and
  does **not** duplicate them.
- [ ] AC-13 (H12). `iac-test-writer` and `iac-developer` return
  `CLARIFICATION REQUIRED` when `docs/llm/ops/iac.md` is missing entirely (wide
  divergence) **or** present but lacks a `## Disposable Target` section (narrow
  divergence), before any converge-idempotence or state-verification run.
- [ ] AC-14 (H13). `docs/llm/agents.md` exists as a new **Enki-managed**
  registry: the role inventory (Coordinator + 13 subagents) with level and
  chains, the response-contract catalogue, and the round-accounting table.
  `docs/llm/files.md` registers it as an Enki-managed authority, and the
  `AGENTS.md` bootstrap sequence reads it.
- [ ] AC-15. Parity holds: the role-prompt body is byte-identical across the
  three tool formats for all 13 roles — `python3 scripts/check_agent_parity.py`
  reports parity. The installed root mirrors (`AGENTS.md`,
  `docs/llm/pipeline.md`, `docs/llm/boundaries.md`) stay byte-identical to
  their templates where the installed file exists.

## Scope

### In

- All 13 template role prompts × 3 formats
  (`flows/agent-pipeline/templates/{.claude,.opencode,.codex}/agents/*`):
  planner (H8/H11/H13/H3-awareness), architect (H1), reviewer
  (chain marker + routing + C4/C5), validator (H5/H10), developer (H3),
  developer-junior (H2), test-writer (spec-vs-plan CLARIFICATION example),
  test-writer-junior (H2), iac-test-writer (H12), iac-developer (H12),
  devops (audit+ops context source, no `kubectl` assumption), fixer
  (chain-aware test/policy routing).
- `flows/agent-pipeline/templates/docs/llm/pipeline.md`: Reviewer-loop glossary
  (C6/H6), C4/C5 round wording, H3 EXTENDED SCOPE note, H9 deploy-only
  Reviewer+Fixer, H10 iac terminal block, DevOps context unbound from kubectl.
- `flows/agent-pipeline/templates/docs/llm/boundaries.md`: Reviewer scope
  extended to deploy artifacts (H9).
- `flows/agent-pipeline/templates/docs/llm/agents.md`: **new** registry (H13).
- `flows/agent-pipeline/templates/docs/llm/files.md`: register `agents.md`.
- `flows/agent-pipeline/templates/AGENTS.md` + installed `AGENTS.md`: C4/C5
  wording, bootstrap step to read `agents.md` (kept byte-identical via `cp`).
- Installed root mirrors `docs/llm/pipeline.md`, `docs/llm/boundaries.md`
  (the subset of the template that exists installed).
- `CHANGELOG.md` (0.1.10 `Changed` section).

### Out

- C1–C3 (installed↔template drift sync), H7 (Fixer test-bug escalation — moved
  to a separate PR), M1–M10, L1–L8, R1–R3, O6–O7.
- Any change to chain *structure* beyond making the already-implied Reviewer/
  Fixer steps explicit in `deploy-only`.
- Installed agent files (`/.claude`, `/.opencode`, `/.codex`) — an old
  snapshot the user re-syncs via `enki update .`; not touched here.
- New runtime code, parser, or validator script.
- Defining preset semantics or model tiers (deferred, per Milestone 01 Notes).

## Constraints

- Hard Rule #1 (no inventing facts): every contract block uses the exact shape
  catalogued in `agents.md`; H4/Q3 supporting edits stay within what the
  pipeline already implies.
- Hard Rule #5 (docs are normative): `pipeline.md`, `boundaries.md`,
  `agents.md`, `files.md`, and the role prompts must agree on contract shapes
  and routing; the `agents.md` registry yields to its named authorities on
  conflict.
- Language convention preserved per file: agent prompts + `agents.md` in
  English; `pipeline.md` / `boundaries.md` / `tech-debt.md` in Russian.
- Parity invariant: identical role-prompt bodies across `.claude/agents/*.md`,
  `.opencode/agents/*.md`, `.codex/agents/*.toml`. The `.codex` body lives
  inside `developer_instructions = """…"""` and must contain no `"""` or
  backslash.
- VCS: git (this is the `enki` repo). Milestone 02 lands as a single commit on
  `release/0.1.10`; gates run only at the end.

## Validation

- Tests: `.venv/bin/python -m pytest` — expect 10/10.
- Parity: `python3 scripts/check_agent_parity.py` — expect 13/13 OK.
- Files-map: every Enki-managed file in `docs/llm/files.md` exists.
- `py_compile` on every modified script.
- TOML parse: `tomllib.load` on all 13 `.codex/agents/*.toml`.
- Byte identity: `diff AGENTS.md flows/agent-pipeline/templates/AGENTS.md`
  empty.

## Notes

- Two related hardening edits ride along without their own AC number because
  they are not in the numbered finding list but are required for prompt
  consistency: the Test-writer spec-vs-plan `CLARIFICATION REQUIRED` example
  (a spec/plan contract disagreement is clarified, never reconciled), and the
  DevOps context source (Q3 — reads `docs/llm/audit/**` + `docs/llm/ops/**`,
  with no hard-wired `kubectl` assumption and no new `## Health & State`
  section; `ops/deployment.md` untouched).
- H7 (whether Fixer may escalate a test bug back through the chain) is
  deliberately deferred to a separate PR; this milestone only generalizes
  Fixer's existing "never edit tests" rule to the IaC chain
  (`tests/iac/**`, `policies/**`).
