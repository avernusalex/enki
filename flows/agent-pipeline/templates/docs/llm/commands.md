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
enki <flow>[:<mode>] <prompt>
```

- `enki` — reserved activation prefix. A chat message that starts with `enki `
  is a flow command. Any other message is ordinary conversation.
- `<flow>` — which flow to run (see the registry below).
- `:<mode>` — optional entry point inside the flow (e.g. `pipeline:plan`).
- `<prompt>` — free text: either a goal to turn into a spec, or a selector for
  an existing artifact (e.g. a milestone number/name).

## Coordinator dispatch

1. The message does not start with `enki ` → ordinary conversation. The
   convention is not active.
2. Parse `<flow>`. If it is not in the registry → reply
   `unknown flow. Available: <list from this file>` and STOP. Do not guess.
3. Parse the optional `:<mode>`.
4. Resolve `<prompt>`:
   - It looks like the number or name of an existing artifact (e.g. `01`,
     `01-jwt`) → **selector**: read that artifact directly.
   - Otherwise → **generation**: build a draft spec from the prompt text.
5. If generation: show the draft (Goal + Acceptance Criteria) and wait for the
   user to confirm the acceptance criteria. Do not run the flow on invented
   acceptance criteria — they define the whole downstream contract
   (`AGENTS.md` hard rule #1).
6. After confirmation (or a selector hit) → run the flow's chain per
   `docs/llm/pipeline.md`.

## Registry

| Flow | Mode | Effect | `<prompt>` is |
|------|------|--------|---------------|
| `pipeline` | (full) | Run the full milestone chain (Planner → … → Validator) per `docs/llm/pipeline.md`. | a milestone selector, or a goal to generate a milestone spec from |
| `pipeline` | `:plan` | Run planning only (Planner, plus Architect if escalated). Produce a plan, no tests or implementation. | same as `pipeline` |
| `pipeline` | `:iac` | Run the `iac` chain per `docs/llm/pipeline.md` (Planner → [Architect] → `iac-test-writer` → `iac-developer` → Reviewer → [Fixer] → Validator → [DevOps apply, only if the milestone explicitly requests apply against real infrastructure with a confirmed risk level]). Requires `docs/llm/ops/iac.md` filled (disposable target, allowed commands, state backend, rollback). | a milestone selector, or a goal to generate an IaC milestone spec from |
| `audit` | (full) | Run Auditor over the repository; write `docs/llm/audit/**` and `docs/llm/ops/**` from evidence and user answers. | the focus area, or empty for a full audit |
| `sync` | (full) | Refresh `docs/llm/STATE.md` from current facts. | empty, or a note about what changed |

## Examples

```
enki pipeline add JWT auth to the login endpoint
  → generation: draft milestone → confirm acceptance criteria → full chain

enki pipeline 01
  → selector: run the existing docs/llm/milestones/01-*.md

enki pipeline:plan design the payments migration, do not implement
  → planning only: Planner (+Architect), no Test-writer/Developer

enki pipeline:iac pin terraform aws provider to 5.x and add a regression policy
  → iac chain: Planner → iac-test-writer → iac-developer → Reviewer → Validator
    (no DevOps apply unless the milestone explicitly asks for it)

enki audit security surface of the payments module
  → Auditor writes docs/llm/audit/**

enki sync
  → refresh docs/llm/STATE.md

enki frobnicate foo
  → unknown flow. Available: pipeline, audit, sync
```
