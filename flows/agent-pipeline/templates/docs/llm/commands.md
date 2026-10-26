# Enki Command Convention

This file is the single source of truth for how a user invokes Enki flows from
chat. It is **Enki-managed**: it is overwritten by `enki update` and must stay
consistent with upstream. Do not add project-local commands here. To add or
change a command, open a pull request against the upstream Enki repository.

## Execution environments

`enki` means two different things in two different environments. This is not a
collision — the environment disambiguates:

- **Terminal:** `enki` is the installer CLI (`enki install`, `enki update`,
  `enki references`). It copies files; it does not talk to an LLM.
- **Chat:** a message to the agent that starts with `enki ` (note the trailing
  space) is a **flow command** interpreted by the Coordinator.

## Grammar

```
enki <command> [mode <preset>] <prompt>
```

- `enki` — reserved activation prefix. A chat message that starts with `enki `
  is a flow command. Any other message is ordinary conversation.
- `<command>` — which flow to run. One of `full`, `plan`, `iac`, `audit`,
  `sync`. The grammar is flat: there is no nested `<flow>:<mode>` form.
- `mode <preset>` — **optional**. Selects a preset from the whitelist below.
  Reserved for future use; only `default` has implemented semantics in this
  release.
- `<prompt>` — free text: either a goal to turn into a spec, or a selector for
  an existing artifact (e.g. a milestone number/name). `audit` accepts a focus
  area or empty. `sync` accepts an optional note or empty.

## Coordinator dispatch

1. The message does not start with `enki ` → ordinary conversation. The
   convention is not active.
2. Parse `<command>`. If it is not in the registry → reply
   `unknown flow. Available: full, plan, iac, audit, sync` and STOP. Do not
   guess.
3. Parse the optional `mode <preset>` argument:
   - If the second token is the literal word `mode`, the third token is the
     preset name; the rest is `<prompt>`.
   - Otherwise there is no preset argument; the second token onward is
     `<prompt>` and the preset defaults to `default`.
   - If `<command>` is `sync` and `mode` is present → reply
     `mode not allowed for sync` and STOP.
   - If `<preset>` is not in the whitelist `{default, cost-efficient, quality,
     fast}` → reply `unknown preset '<name>'. Available: default,
     cost-efficient, quality, fast` and STOP.
   - If `<preset>` is in the whitelist but not `default` → reply
     `preset '<name>' reserved, not yet implemented` and STOP. Do not fall
     back to `default`; do not run the flow.
4. For `full`, `plan`, and `iac`, resolve `<prompt>`:
   - It looks like the number or name of an existing artifact (e.g. `01`,
     `01-jwt`) → **selector**: read that artifact directly.
   - Otherwise → **generation**: build a draft spec from the prompt text.
5. For those three commands, if generation: show the draft (Goal + Acceptance Criteria) and wait for the
   user to confirm the acceptance criteria. Do not run the flow on invented
   acceptance criteria — they define the whole downstream contract
   (`AGENTS.md` hard rule #1).
6. `audit` uses its prompt as a focus and `sync` as a note; neither generates
   a milestone spec. After confirmation where required (or a selector hit),
   run the command's flow per
   `docs/llm/pipeline.md`.

## Registry

| Command | Effect | `<prompt>` is |
|---------|--------|---------------|
| `full` | Run the full milestone chain (Planner → … → Validator) per `docs/llm/pipeline.md`. Coordinator selects `code-only` / `deploy-only` / `mixed` from the spec; never selects `iac` automatically. | a milestone selector, or a goal to generate a milestone spec from |
| `plan` | Run planning only (Planner, plus Architect if escalated). Produce a plan, no tests or implementation. | same as `full` |
| `iac` | Run the `iac` chain per `docs/llm/pipeline.md` (Planner → [Architect] → `iac-test-writer` → `iac-developer` → Reviewer → [Fixer] → Validator → [DevOps apply, only if the milestone explicitly requests apply against real infrastructure with a confirmed risk level]). Requires `docs/llm/ops/iac.md` filled (disposable target, allowed commands, state backend, rollback). | a milestone selector, or a goal to generate an IaC milestone spec from |
| `audit` | Run Auditor over the repository; write `docs/llm/audit/**` and `docs/llm/ops/**` from evidence and user answers. | the focus area, or empty for a full audit |
| `sync` | Refresh `docs/llm/STATE.md` from current facts. `mode` is not accepted. | empty, or a note about what changed |

## Mode presets

The `mode <preset>` argument selects a preset profile that controls model
tiers, role-level policy, Reviewer-loop bounds, and Architect invocation
across the chain. The grammar is reserved so future calibration can be added
in one place without changing the command surface.

| Preset | Status |
|--------|--------|
| `default` | active; equivalent to omitting `mode`. Behavior is the current per-role configuration. |
| `cost-efficient` | reserved, semantics TBD |
| `quality` | reserved, semantics TBD |
| `fast` | reserved, semantics TBD |

`mode <reserved-preset>` produces a hard error
`preset '<name>' reserved, not yet implemented`. The Coordinator must not
silently fall back to `default`.

## Examples

```
enki full add JWT auth to the login endpoint
  → generation: draft milestone → confirm acceptance criteria → full chain

enki full 01
  → selector: run the existing docs/llm/milestones/01-*.md

enki full mode default 01
  → identical to `enki full 01`

enki full mode quality 01
  → preset 'quality' reserved, not yet implemented

enki plan design the payments migration, do not implement
  → planning only: Planner (+Architect), no Test-writer/Developer

enki iac pin terraform aws provider to 5.x and add a regression policy
  → iac chain: Planner → iac-test-writer → iac-developer → Reviewer → Validator
    (no DevOps apply unless the milestone explicitly asks for it)

enki audit security surface of the payments module
  → Auditor writes docs/llm/audit/**

enki sync
  → refresh docs/llm/STATE.md

enki sync mode default
  → mode not allowed for sync

enki frobnicate foo
  → unknown flow. Available: full, plan, iac, audit, sync
```

## Shared command reporting lifecycle

After steps 1–3 accept a registered command/preset, start a run with the installed
`.enki/run_report.py` **before** spec resolution, planning, audit or sync work.
All five commands use `docs/llm/reporting.md`; reporting is not a `full`-only
pipeline stage and adds no chat command or preset. An invalid command or preset
still returns its specified error without running a flow.

Record role calls, follow-ups, outcomes and safe findings. On generated-spec
confirmation or any clarification, seal a paused report and retain the run ID.
The answer resumes the same run in a new immutable epoch. Successful, failed and
interrupted flows also seal and publish a report. Complete all operational work
before sealing; the final response publishes the outcome and report paths.
Reporting errors are separate diagnostics and never replace the flow outcome.
