# Milestone 01 — Rename Commands and Reserve `mode` Syntax

## Type

`code-only`

## Version

`0.1.10`

## Goal

Simplify the Enki chat-command grammar so users invoke flows with flat
top-level verbs (`enki full`, `enki plan`, `enki iac`, `enki audit`, `enki
sync`) instead of the nested `enki pipeline:<mode>` form, and reserve a
forward-compatible `mode <preset>` argument that will later select model
tiers and chain-tuning policies. This milestone changes **only syntax and
documentation** — runtime behavior of every flow stays identical to 0.1.9.

## Acceptance Criteria

- [ ] AC-1. The five recognized commands are `full`, `plan`, `iac`, `audit`,
  `sync`. `enki pipeline …` (with or without `:plan` / `:iac`) is no longer
  recognized and produces `unknown flow. Available: full, plan, iac, audit,
  sync` (hard cutover, no deprecation warning).
- [ ] AC-2. `enki full <prompt>` runs the same chain selection as
  `enki pipeline <prompt>` did in 0.1.9; `enki plan <prompt>` runs the same
  chain as `enki pipeline:plan <prompt>` did; `enki iac <prompt>` runs the
  same chain as `enki pipeline:iac <prompt>` did. No role prompts, chain
  rules, or model selections change.
- [ ] AC-3. The grammar in `docs/llm/commands.md` (template + installed) is
  `enki <command> [mode <preset>] <prompt>` with `<command>` drawn from
  `{full, plan, iac, audit, sync}`.
- [ ] AC-4. The `mode <preset>` argument accepts presets from the whitelist
  `{default, cost-efficient, quality, fast}`. `mode default` is valid and
  behaves identically to omitting `mode`. The other three preset names are
  reserved and produce a hard error of the form
  `preset '<name>' reserved, not yet implemented` — they do **not** fall
  back to `default` and do **not** change any role configuration.
- [ ] AC-5. `mode` is rejected for `enki sync` with a hard error
  `mode not allowed for sync` (sync has no per-preset variation to apply).
- [ ] AC-6. `docs/llm/commands.md` (template + installed) describes only
  preset **names** in the whitelist plus the literal phrase
  `reserved, semantics TBD` next to each non-default preset. The file does
  **not** describe what cost-efficient / quality / fast will do — semantics
  are intentionally deferred.
- [ ] AC-7. No file in the repository contains the strings `enki pipeline`,
  `enki pipeline:plan`, or `enki pipeline:iac` outside (a) `CHANGELOG.md`
  (historical entries for 0.1.6–0.1.9 must remain verbatim) and (b) this
  milestone spec itself (`docs/llm/milestones/01-rename-commands-reserve-mode.md`),
  which is the normative document describing this rename. This includes
  `flows/agent-pipeline/templates/**`, installed `docs/llm/**`, installed
  `AGENTS.md`, `tests/**`, scripts, and the 39 agent definition files in
  `.claude/agents/`, `.opencode/agents/`, `.codex/agents/`.
- [ ] AC-8. The body of every role prompt is unchanged across all three
  tool formats. `python3 scripts/check_agent_parity.py` reports
  `13/13 OK`. Any text edit to an agent file is limited to a comment or
  example line that previously referenced the old command names.
- [ ] AC-9. `CHANGELOG.md` has the `## 0.1.10 - unreleased` section
  populated with:
  - `Changed`: three rename lines (`enki pipeline` → `enki full`,
    `enki pipeline:plan` → `enki plan`, `enki pipeline:iac` → `enki iac`)
    plus a removal note for the `<flow>:<mode>` grammar.
  - `Added`: one line announcing the reserved `mode <preset>` argument
    with the four-name whitelist.
- [ ] AC-10. All six release gates are green after the changes: `pytest`
  (currently 10/10), `check_agent_parity.py` (13/13),
  `check_files_map.py` (31/31), `py_compile` on every script,
  `python3 -c "import tomllib; [tomllib.loads(open(p).read()) for p in …]"`
  on all 14 TOMLs, and `AGENTS.md` root identical to
  `flows/agent-pipeline/templates/AGENTS.md`.

## Scope

### In

- `flows/agent-pipeline/templates/docs/llm/commands.md` (registry, grammar,
  mode-preset whitelist, examples).
- `flows/agent-pipeline/templates/docs/llm/pipeline.md` (only example
  command strings — chain logic untouched).
- `flows/agent-pipeline/templates/AGENTS.md` (Command Convention section,
  command table).
- Installed mirrors: `AGENTS.md`, `docs/llm/pipeline.md`. Note: this repo
  currently has no `docs/llm/commands.md` at the installed path — the
  installer is responsible for materializing it from the template at next
  `enki update`; this milestone does not pre-create it.
- `CHANGELOG.md` (0.1.10 section).
- Any file surfaced by `rg "enki pipeline" -n` outside `CHANGELOG.md`:
  string-level rewrite to the new names.
- Milestone-spec template seed for IaC
  (`flows/agent-pipeline/templates/docs/llm/milestones/01-iac-roles.md`
  AC-13 mentions `enki pipeline:iac`): rewrite to `enki iac`.

### Out

- Model selection logic. No `docs/llm/models.md`, no tier abstraction
  (`top / xhigh / high / mid / cheap`), no preset → model mapping.
- Semantic definition of `cost-efficient` / `quality` / `fast`. Reserved
  names only.
- Changes to chain structure in `docs/llm/pipeline.md` (the diagram and
  rules for `code-only` / `deploy-only` / `iac` / `mixed`).
- Changes to role body prompts, role levels (junior/senior), Reviewer-loop
  bounds, or Architect invocation rules.
- Renaming `flows/agent-pipeline/` or `docs/llm/pipeline.md`.
- Any Python parser/validator for the command grammar (markdown-only rules
  for the Coordinator suffice in 0.1.10).
- Backward-compatibility shim for `enki pipeline …`. Hard cutover.

## Constraints

- Hard Rule #1 (no inventing facts): preset semantics are deliberately
  left as `reserved, semantics TBD`. Do not paraphrase, infer, or describe
  what each preset will do.
- Hard Rule #5 (docs are normative): `AGENTS.md`, `commands.md`, and
  `pipeline.md` must all use the new command names consistently; any
  example that survives in any of them must use the new form.
- Hard Rule #6 (tech debt): add an entry to `docs/llm/tech-debt.md`
  recording that `mode <preset>` is reserved syntax with three non-default
  presets pending semantic definition and implementation.
- Parity invariant: the three tool formats (`.claude/agents/*.md`,
  `.opencode/agents/*.md`, `.codex/agents/*.toml`) must keep identical
  role-prompt bodies. Verified by `scripts/check_agent_parity.py`.
- VCS: this milestone is git-tracked (this is the `enki` repo itself, not
  `~/cloudia`). Use `git status` / `git diff --name-only` between agents.

## Validation

- Tests: `python3 -m pytest` — expect 10/10 (or higher if new tests are
  added by Test-writer). New tests, if any, must assert at least one of:
  (a) installed `AGENTS.md` command table uses the new names; (b) template
  `commands.md` has the four-preset whitelist and the
  `reserved, semantics TBD` phrase; (c) `rg "enki pipeline"` returns no
  matches outside `CHANGELOG.md`.
- Lint: not configured at repo level; n/a.
- Typecheck: not configured at repo level; n/a.
- Runtime/deploy checks: parity (`scripts/check_agent_parity.py`
  → 13/13), files-map (`scripts/check_files_map.py` → 31/31), `py_compile`
  on every `*.py` under `scripts/` and any tests, `tomllib.loads` on all
  14 TOMLs under `flows/agent-pipeline/templates/.codex/agents/` and
  `flows/agent-pipeline/templates/.codex/config.toml`, byte-equal
  comparison `diff AGENTS.md flows/agent-pipeline/templates/AGENTS.md`.

## Notes

- This is the first half of a two-step rework. The second step (not in
  this milestone) will introduce `docs/llm/models.md` with the five-tier
  abstraction (`top / xhigh / high / mid / cheap`), refactor the 39 agent
  files to reference tiers instead of literal model identifiers, extend
  the parity/sync tooling to resolve tiers, and assign real semantics to
  each non-default preset. Doing it then — after observing several runs
  on the current default behavior — lets us calibrate the preset matrix
  on evidence rather than guess.
- The Coordinator parses the grammar from the rules in `commands.md`; no
  Python validator is added. If preset parsing later becomes
  state-dependent or test-sensitive, a `scripts/parse_command.py` can be
  introduced without affecting any of the AC above.
- The reserved-presets hard error must be precise so a future
  implementation can flip behavior in one place. Required exact phrasing
  for AC-4: `preset '<name>' reserved, not yet implemented`. For AC-5:
  `mode not allowed for sync`. For AC-1 unknown flow:
  `unknown flow. Available: full, plan, iac, audit, sync`.
- The IaC chain remains opt-in only via the explicit `enki iac` command
  (previously `enki pipeline:iac`). Coordinator must never select the
  `iac` chain from a `full` invocation. This is unchanged from 0.1.9
  except for the command name.
