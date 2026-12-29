# LLM Files Map

This file itself is Enki-managed: `enki update` overwrites it. Other files have
different update modes — see the Update modes section below; do not assume every
row is overwritten.

It is the canonical map of files under `docs/llm/**`: what each file is for,
its update mode, and where to find the authoritative rules for each concern.

This file is **not** the authority for:

- agent write permissions — see `docs/llm/boundaries.md`;
- audit evidence routing (which evidence type goes in which audit file) — see
  `docs/llm/audit/README.md`;
- operational rule details and read order — see `docs/llm/ops/README.md`.

When those authorities and this map disagree, the authority wins; treat the
mismatch as drift to fix.

## Update modes

The word "seed" below names two distinct mechanisms — do not conflate them. A
**seed file** (`SEED_TEMPLATE_FILES` in the updater) is unversioned living state
that is created once and then left alone. A **versioned project-owned template**
(`PROJECT_OWNED_TEMPLATE_DIRS`) carries a `Template-Version` and uses the
`.enki/reference/**` merge flow. The two never overlap.

- **Enki-managed** — overwritten by `enki update`; do not hand-edit, changes
  belong upstream in Enki.
- **Enki-managed seed** (seed file) — created by `enki update` only when the file
  is absent, then never overwritten regardless of content; it becomes
  project-owned living state. No `Template-Version` and no `.enki/reference/**`
  machinery. If you delete it, the next `enki update` re-creates the seed.
- **Project-owned versioned seed** (versioned template) — installed from a
  versioned template, then owned by the project; `enki update` preserves local
  edits and, on a new `Template-Version`, writes the new template to
  `.enki/reference/**` for a merge decision instead of overwriting.

## File map

| Path | Update mode | Purpose | Authority / see also |
|------|-------------|---------|----------------------|
| `docs/llm/files.md` | Enki-managed | Canonical map of LLM documentation files. | This file. |
| `docs/llm/pipeline.md` | Enki-managed | Milestone pipeline and role choreography. | Authoritative for pipeline execution and role sequencing. |
| `docs/llm/boundaries.md` | Enki-managed | Per-agent write/read scopes and enforcement protocol. | Authoritative for write permissions. |
| `docs/llm/agents.md` | Enki-managed | Canonical registry of pipeline roles, their level, and the structured response contracts (`CLARIFICATION REQUIRED`, `ESCALATE TO SENIOR <ROLE>`, `ESCALATE TO ARCHITECT`, `EXTENDED SCOPE`, Architect formats, IaC terminal escalation) each role may emit. | Authoritative for role inventory and response contracts. |
| `docs/llm/reviewer/implementation.md` | Enki-managed | Reviewer procedure, quality bar and verdict for attributed changes. | Coordinator includes in implementation review invocations under pipeline.md. |
| `docs/llm/reviewer/project.md` | Enki-managed | Reviewer procedure, coverage and completeness for standalone development review. | Coordinator includes in standalone development review invocations under pipeline.md. |
| `docs/llm/commands.md` | Enki-managed | Chat command grammar for Enki flows. | Authoritative for `enki <flow>` commands. |
| `docs/llm/tasks.md` | Enki-managed | Task CRUD, records, lifecycle and flow-selected execution. | Authoritative task contract; ADR 0003. |
| `docs/llm/decisions/0007-coordinator.md` | Enki-managed | Local Coordinator actions, verified role assignments, receipts, trusted state and blocking waits. | `AGENTS.md`, `docs/llm/pipeline.md` and `docs/llm/reporting.md`. |
| `docs/llm/decisions/0003-task-records.md` | Enki-managed | ADR for persistent tasks and Coordinator-owned lifecycle. | `docs/llm/tasks.md`. |
| `docs/llm/model-selection.md` | Enki-managed | Compute mode parsing, profile resolution, native application and evidence rules. | Coordinator reads before dispatch. |
| `docs/llm/model-profiles.toml` | Enki-managed | Per-role/per-runtime model and effort profiles; no role grants. | `model-selection.md`. |
| `docs/llm/modes.toml` | Enki-managed | Enabled modes and complete role-profile mappings. | `model-selection.md`. |
| `docs/llm/pipeline-profiles.toml` | Enki-managed | Pipeline defaults and optional pipeline/mode role overrides. | `model-selection.md`. |
| `docs/llm/STATE.md` | Enki-managed seed | Local Coordinator handoff state. | In external mode, handoffs use `memory records state` and `memory put state`. |
| `docs/llm/tech-debt.md` | Enki-managed seed | Long-lived known limitations and deferred work. | Updated when debt is added or closed. |
| `docs/llm/ownership.toml` | Enki-managed seed | Project-owned semantic category/domain rules; no mandatory source/test layout. | Classification schema and role ceilings: `docs/llm/boundaries.md`. |
| `docs/llm/milestones/00-template.md` | Enki-managed | Milestone spec template. | Shape for drafting milestone specs. |
| `docs/llm/milestones/01-iac-roles.md` | Enki-managed | 0.1.9 milestone spec: add `iac-test-writer` + `iac-developer` roles and the `iac` pipeline chain. | Closed when 0.1.9 ships. |
| `docs/llm/decisions/0000-template.md` | Enki-managed | ADR template. | Shape for durable architecture decisions. |
| `docs/llm/decisions/0001-semantic-agent-boundaries.md` | Enki-managed | ADR for semantic ownership, attributed guard checks and adapter containment limits. | `docs/llm/boundaries.md`. |
| `docs/llm/audit/README.md` | Project-owned versioned seed | Audit overview, read order, and evidence routing. | Authoritative for audit evidence routing. |
| `docs/llm/audit/product.md` | Project-owned versioned seed | Product purpose, users, domain concepts, workflows. | Routed by `audit/README.md`. |
| `docs/llm/audit/codebase.md` | Project-owned versioned seed | Repository layout, languages, frameworks, build systems. | Routed by `audit/README.md`. |
| `docs/llm/audit/architecture.md` | Project-owned versioned seed | Architecture, module boundaries, APIs, data flows. | Routed by `audit/README.md`. |
| `docs/llm/audit/code-health.md` | Project-owned versioned seed | Complexity, duplication, coupling, dead paths, testability. | Routed by `audit/README.md`. |
| `docs/llm/audit/quality.md` | Project-owned versioned seed | Tests, validation, lint/typecheck, coverage and flake evidence. | Routed by `audit/README.md`. |
| `docs/llm/audit/dependencies.md` | Project-owned versioned seed | Dependencies, lockfiles, package managers, supply-chain facts. | Routed by `audit/README.md`. |
| `docs/llm/audit/security.md` | Project-owned versioned seed | Security/privacy surfaces and verified risks. | Routed by `audit/README.md`. |
| `docs/llm/audit/operations.md` | Project-owned versioned seed | Operational evidence summary and drift. | Normative ops rules live in `ops/**`. |
| `docs/llm/audit/iac.md` | Project-owned versioned seed | Infrastructure-as-code stack, modules/roles/charts, providers, state backends, disposable-target setup, IaC test infrastructure. | Normative IaC rules live in `ops/iac.md`. |
| `docs/llm/audit/documentation.md` | Project-owned versioned seed | Documentation/state drift and relevant decisions/milestones. | Routed by `audit/README.md`. |
| `docs/llm/audit/risks.md` | Project-owned versioned seed | Architecture/code/ops/security/docs risks and follow-ups. | Sync real debt to `tech-debt.md` when applicable. |
| `docs/llm/audit/questions.md` | Project-owned versioned seed | Missing context and user answers. | Routed by `audit/README.md`. |
| `docs/llm/ops/README.md` | Project-owned versioned seed | Ops rules index, read order, and project-specific docs table. | Authoritative entry point for ops rules. |
| `docs/llm/ops/environments.md` | Project-owned versioned seed | Environment inventory and constraints. | Read via `ops/README.md`. |
| `docs/llm/ops/builds.md` | Project-owned versioned seed | Build commands, artifacts, and constraints. | Read via `ops/README.md`. |
| `docs/llm/ops/deployment.md` | Project-owned versioned seed | Deployment process and release constraints. | Read via `ops/README.md`. |
| `docs/llm/ops/runtime.md` | Project-owned versioned seed | Runtime process, services, ports, health checks. | Read via `ops/README.md`. |
| `docs/llm/ops/secrets.md` | Project-owned versioned seed | Secret-handling rules without raw secret values. | Read via `ops/README.md`. |
| `docs/llm/ops/rollback.md` | Project-owned versioned seed | Rollback rules and recovery steps. | Read via `ops/README.md`. |
| `docs/llm/ops/verification.md` | Project-owned versioned seed | Post-change verification commands and checks. | Read via `ops/README.md`. |
| `docs/llm/ops/iac.md` | Project-owned versioned seed | Normative IaC rules: tool, source paths, disposable target, allowed `iac-test-writer`/`iac-developer`/DevOps commands, state backend, secret resolution, pinning policy, apply procedure, rollback path. | Authoritative for the `iac` pipeline chain and IaC apply. |

| `docs/llm/reporting.md` | Enki-managed | Shared command reporting lifecycle, telemetry boundary and automatic display. | Authoritative reporting protocol; ADR 0002. |
| `docs/llm/decisions/0002-command-run-reporting.md` | Enki-managed | ADR for command-scoped local reporting, privacy and immutable measurement epochs. | `docs/llm/reporting.md`. |
| `docs/llm/milestones/03-command-run-reports.md` | Enki-managed | 0.1.13 command reporting acceptance contract and implementation plan. | ADR 0002 and `docs/llm/reporting.md`. |

| `docs/llm/level-selection.md` | Enki-managed | Junior/senior assignment criteria and separation of routing from execution checks. | Authoritative level selection policy; boundaries.md owns permissions. |

When a new file is added under `docs/llm/**`, add its row here in the same
change so this map stays the single source of truth for what exists.

## Dynamic task data

`docs/llm/tasks/T-*.json` are project-owned living records created by task CRUD,
not distributed templates or versioned seeds. They are preserved by updates and
are not individually enumerated in the managed template map above. Their schema
and maintenance authority are tasks.md; updater/reference machinery does not
manage task state. Existing local docs/llm Git exclusion behavior is unchanged.
