# ADR 0001 — Project-owned semantic agent boundaries

## Date

2026-10-19

## Context

The requested upstream change must support colocated tests and project-specific
source layouts while preserving TDD and independent ownership of the test
contract. Current role templates, boundaries documentation and Codex permission
profiles instead couple responsibility to `src/**` and `tests/**`.

The project already owns a narrative repository map in `audit/codebase.md`, but
that map cannot deterministically authorize an exact path. Enki has a suitable
create-once seed-file lifecycle and supports Python 3.11 without runtime
dependencies. This decision adds executable checking, not an agent runtime.

## Alternatives

1. **More fixed directories and language extensions.** Small change, but ordinary
   source-looking test helpers and ambiguous ownership remain unsafe. Rejected.
2. **Narrative ownership plus human review only.** Fits existing audit files but
   cannot test deterministic access decisions or reliably enumerate agent deltas.
3. **One project-owned classification file plus a common checker.** Chosen. Reuses
   TOML, JSON, Git and Python standard-library primitives. Makes uncertainty a
   denial and keeps vendor sandbox claims separate from workflow verification.
4. **Compile equivalent native sandboxes for every adapter.** Deferred: current
   adapter inheritance, tool scope and pattern semantics do not provide a verified
   common enforcement contract. Expanding both roles to all of `internal/**` is
   explicitly rejected.

## Evidence

| Claim | Evidence level | Source / verification |
|-------|----------------|-----------------------|
| Existing scopes hard-code source and test directories. | Repository evidence | `docs/llm/boundaries.md`; canonical role templates under `flows/agent-pipeline/templates/`; `.codex/config.toml` template. |
| Existing audit map is narrative, not a machine-readable classifier. | Repository evidence | `docs/llm/audit/codebase.md`, `docs/llm/files.md`. |
| Seed files are created once and preserved on update. | Repository evidence | `SEED_TEMPLATE_FILES` and `is_seed_template` in `src/enki/cli.py` and `scripts/sync_agent_flow.py`; `docs/llm/files.md`. |
| Python 3.11 and no runtime dependencies are the project baseline. | Repository evidence | `pyproject.toml`. |
| Codex subagents inherit parent sandbox and approvals; custom agent configuration cannot override that boundary. | Primary external source | [Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents), checked 2026-10-19. |
| OpenCode permission rules use ordered matching, with the last matching rule winning. | Primary external source | [OpenCode permissions](https://opencode.ai/docs/permissions/), checked 2026-10-19. |
| Claude tool permissions use deny/ask/allow precedence; editing permissions alone do not constrain every shell write. | Primary external source | [Claude Code permissions](https://code.claude.com/docs/en/permissions), checked 2026-10-19. |
| Before/after state can attribute a delta to one agent only while no other actor writes the checkout. | Design constraint | Coordinator must serialize mutation from snapshot through audit; concurrent edits invalidate attribution. |
| Full ignored-file inventory may be expensive in large generated trees. | Assumption | Measure representative repositories before optimizing; no silent correctness-reducing exclusions. |

## Decision Quality Bar

| Criterion | Evaluation |
|-----------|------------|
| Correctness | Allow requires unambiguous classification, role/category/domain authorization, and an exact approved plan entry. Unknown, conflicting, unsafe and unauthorized paths deny. Check both rename endpoints. |
| Existing system fit | Preserve role separation, junior escalation, application/IaC sequencing, dependency ownership, adapter instruction parity and existing seed update behavior. |
| Blast radius | All roles and installed projects are affected; default seed retains traditional layouts, with explicit exclusions for recognizable tests/support. Missing customization fails closed. |
| Reversibility | Source changes are reversible; project ownership settings remain untouched by upgrades. No file migration or infrastructure mutation. |
| Migration path | Update installs the checker and seeds ownership only if absent. Coordinator reviews project evidence and adjusts ownership before enabling new layouts. |
| Operational risk | Audit Git index and filesystem independently, including ignored/untracked files. No concurrent actors, automatic reset or destructive repair. Fail closed on malformed state or inspection failure. |
| Observability | JSON decisions carry reasons and exact paths; snapshot digest binds audit to the reviewed baseline. Record denial and attribution failures in Coordinator output. |
| Security/privacy | This is a cooperative workflow verifier, not a hostile-process sandbox. Reject symlinks, traversal and policy tampering; run verification using trusted checker bytes. Preserve host sandbox and approval controls. |
| Performance/cost | Standard-library implementation adds no runtime dependency. Full content hashing is linear in inventoried data; redirect generated caches outside the checkout. Benchmark before adding exclusions. |
| Maintainability | One classifier and grant table; standalone installed copy is generated from the same module. Versioned schema, explicit domains, no vendor-matcher emulation. |
| Testing strategy | Behavioral access tests for Go, legacy and another ecosystem; real temporary Git repositories for deltas, staging, renames, dirty baselines and tampering; install/update preservation; adapter parity and configuration validation. |

## Decision

### Ownership schema and matching

Add `docs/llm/ownership.toml` to both updaters' existing `SEED_TEMPLATE_FILES`.
It is project-owned living configuration, with no `Template-Version` or
reference-manifest lifecycle. `schema_version` versions its parser contract,
not the upstream template. Keep explanatory evidence in `audit/codebase.md`.

```toml
schema_version = 1

[[rules]]
category = "application_source"
domain = "application"
include = ["cmd/**/*.go", "internal/**/*.go", "*.go"]
exclude = ["**/*_test.go", "internal/testutil/**"]

[[rules]]
category = "tests"
include = ["**/*_test.go", "integration/**", "e2e/**"]
exclude = ["internal/testutil/**"]

[[rules]]
category = "test_support"
include = ["internal/testutil/**"]
```

The seven category identifiers are `application_source`, `tests`, `test_support`,
`manifests_build`, `deployment_iac`, `documentation`, `agent_configuration`.
These are responsibilities, not required directories. A domain is `application`
(default), `iac`, or `deployment`; it distinguishes application and IaC tests,
helpers and dependency manifests. `application_source` only permits
`application`; `deployment_iac` requires explicit `iac` or `deployment`.
`tests` and `test_support` permit application or iac domains only. Documentation
and agent configuration use application (domain is immaterial to their grants).
Manifests/build configuration permit all three domains.

A rule matches an included pattern unless one of its own exclusions matches.
Collect every matching `(category, domain)` pair. Exactly one distinct pair is
classified; none is unknown; more than one is ambiguous. Duplicate rules for the
same pair are harmless. Rule order has no priority. An exclusion does not grant
another category: the other category needs its own positive rule. Shared setup,
fixtures and testdata must be excluded from broad tests/source rules and assigned
to test_support. A file that combines incompatible responsibilities requires
clarification or a separately authorized refactor, never guessed ownership.

Patterns are case-sensitive, repository-root anchored POSIX paths. `*`, `?` and
bracket expressions use `fnmatch.fnmatchcase` within one path component; `**`
as a whole component matches zero or more components. Thus `**/*_test.go`
includes a root-level test. Reject absolute paths, backslashes, empty/`.`/`..`
components, malformed schema fields and `**` embedded inside another component.
Do not use `fnmatch` over the entire path (its slash behavior is unsuitable), or
copy a vendor permission matcher. The small component-composition function is
necessary glue around existing standard-library matching, not a new parser.

No fallback says that a file outside tests is application source, or that every
file inside source directories is application source. The default seed supports
existing `src/**`, `services/**/src/**`, `tests/**` layouts through explicit rules
and exclusions; it is an editable compatibility example, not universal truth.
Project-specific helpers require evidence and explicit configuration. Go and
another colocated-test ecosystem must have executable fixtures.

### Authority and role grants

The project owner/Coordinator owns classification based on repository evidence
and the user's accepted scope. Other roles may propose corrections but may not
reclassify files to expand their own write access. Freeze policy and plan before
a role starts. Any mid-run change invalidates verification.

| Role | Maximum category/domain grants, additionally narrowed by exact plan |
|------|------------------------------------------------------------------|
| Developer | application_source/application; manifests_build/application |
| Developer-Junior | application_source/application only; existing triviality rules remain |
| Test-writer | tests/application and test_support/application |
| Test-writer-Junior | tests/application only; no support, fixtures, mocks, integration, async or new dependencies |
| iac-test-writer | tests/iac and test_support/iac, including policy-as-code test contracts |
| iac-developer | deployment_iac/iac and manifests_build/iac; operational restrictions unchanged |
| DevOps | deployment_iac in iac/deployment domains, manifests_build/deployment, and explicitly ops-authorized documentation outside docs/llm |
| Architect | documentation only within docs/llm/decisions/** |
| Auditor | documentation only within docs/llm/audit/**, docs/llm/ops/** and docs/llm/tech-debt.md |
| Planner, Reviewer, Validator | no project writes |
| Fixer | corresponding implementation grants for the active code-only, iac or deploy-only phase; never tests, test_support or policy-as-code test contracts |

Senior Developer owns changes to application dependency manifests and lockfiles,
including dependencies needed by tests; Test-writer requests such changes.
IaC dependencies remain IaC Developer-owned. Junior roles gain no manifest or
shared-support rights. Runtime actions retain their independent ops/risk rules.
A mixed pipeline records each invocation's active phase as code-only or
deploy-only; a plan cannot combine phases to widen a role's grant.

`agent_configuration` is Coordinator-only under explicit authorization. The
ownership file, checker/control artifacts, role adapters, and normative flow
rules are protected independently of user classification. Git metadata is never
a delegated write target. Auditor and Architect retain their exact documentary
subtree limits. No plan can bypass these ceilings.

### Exact invocation plan and public checker interface

Implement one standard-library module `src/enki/boundaries.py`, installed by both
updaters as `.enki/boundary_guard.py`. Installed bytes must derive from that source
and have a parity test. Do not separately maintain a second implementation.

Each invocation receives a Coordinator-reviewed JSON file:

```json
{"schema_version":1,"role":"developer","chain":"code-only","allowed":[
  {"path":"internal/httpapi/handler.go","category":"application_source","domain":"application"}
]}
```

Every entry is an exact normalized path, including intended new/deleted paths.
No globs in the plan. Both old and new paths are required for renames. Duplicate
paths with inconsistent labels, unsupported roles/chains, and category mismatches
invalidate the plan. Validate the entire plan before running, including entries
that have not changed. A forbidden category cannot be authorized by listing it.
Fixer's list is the concrete Reviewer finding list approved by Coordinator;
DevOps' list must additionally be justified by existing ops rules.

The public Python entry point is `main(argv=None) -> int`; tests may invoke it
or the standalone script rather than coupling to internal helper signatures.

```text
python3 .enki/boundary_guard.py check --root ROOT --plan PLAN --path PATH
python3 .enki/boundary_guard.py snapshot --root ROOT --plan PLAN --output SNAPSHOT
python3 .enki/boundary_guard.py audit --root ROOT --plan PLAN --snapshot SNAPSHOT --snapshot-sha256 SHA
```

Policy location is fixed at `docs/llm/ownership.toml` beneath ROOT. All commands
emit JSON. Exit 0 means allowed/success, 1 means boundary denial, 2 means invalid
input or inspection failure (both nonzero outcomes stop the pipeline).
`check` returns `allowed`, `path`, nullable `category`/`domain`, and `reason`.
`snapshot` reports `snapshot_sha256`; `audit` returns `allowed`, `changes` and
`violations`. Each change records `path`, `worktree_changed`, `index_changed`,
`allowed`, and `reason`. Diagnostic text can evolve; these fields are stable.
PLAN and SNAPSHOT reside outside the checked repository. Coordinator records the
snapshot digest outside the delegated agent's editable task data.

### Attribution and filesystem safety

Before launch, snapshot repository identity, HEAD identity (including unborn
state), policy bytes/digest, plan bytes/digest, index entries (path, stage, object
ID and mode), and filesystem state (existence, type, mode and content digest).
Enumerate tracked plus all untracked paths using NUL-safe Git output, without
`--exclude-standard`: ignored files also matter, since installed agent rules may
be ignored. Include fixed control files even when Git inventory would omit them.
Do not follow symlinks. Use the Git repository root rather than a guessed cwd;
support `.git` files used by worktrees. Reject unresolved index conflicts and
unsupported submodule/nested-repository mutations rather than declaring success.

After return, compare the union of before/after paths. Check every path whose
worktree or index state changed. This catches deletes, new/untracked files,
staged-only operations, modes, edits to already-dirty files and reversion of old
dirty content. Preexisting unchanged dirt is not assigned to the agent. A rename
is at least a delete/add pair; both endpoints are authorized even if Git's rename
heuristic does not recognize it. A source path may never acquire write permission
merely because its target is allowed. Reject changed symlinks or a symlink in any
allowed path's ancestors, and path traversal outside the root.

Verify policy and plan digests, the caller-supplied snapshot digest, repository
identity and HEAD before accepting. Coordinator executes a trusted checker copy
or verifies its bytes against the pre-launch trusted digest; running an unchecked
agent-modified guard is not verification. Protect these control artifacts in
normative rules. Hashes provide change detection, not an adversarial integrity
boundary when an actor controls the verifier and all expected digests.

One writer may mutate the checkout during the entire snapshot/agent/audit
interval. If another actor writes, attribution is indeterminate: stop and
reconcile, do not blame or revert the agent. Use isolated worktrees for parallel
writers. Audit findings stop progression; preserve user changes and inspect the
agent delta. Never automatically `git checkout`, reset, or delete a path on the
basis of its presence in a cumulative diff.

Test/build cache output is a write too. Redirect disposable outputs outside the
repository, or predeclare legitimate generated artifacts with an appropriate
classification and role scope. For Enki checks, suppress Python bytecode and
pytest's cache when necessary. No silent exemption for unknown ignored paths.

The verifier observes persisted before/after state, not transient writes restored
before audit or arbitrary external effects. `.git` object databases, reflogs and
external filesystem activity are not a complete write journal. Host sandbox and
approval controls remain necessary for those boundaries.

### Adapter behavior and migration

Remove obsolete directory-specific Codex permission profiles and references;
do not replace them with both roles writable across a mixed package directory.
Preserve supported inherited host sandbox/network/approval controls. All three
adapters carry the same semantic ownership contract and mandatory Coordinator
preflight/audit protocol. Claude and OpenCode tool restrictions remain additional
controls only where actually supported. Do not advertise semantic OS sandbox
isolation or translate common globs into vendor rules without verified tests.

For this release, the common checker is the executable decision authority and
Coordinator acceptance gate. Native host containment is separate and does not
constitute per-category write isolation. Documentation must say this plainly.
If a project requires prevention before every write, a verified mediating hook or
separately enforced invocation sandbox is a prerequisite; this release does not
claim to supply one.

Update installs the checker and preserves existing project-owned ownership
configuration byte-for-byte. Existing projects enable colocated tests by reviewing
source patterns, test patterns and helper exclusions, validating representative
ALLOW/DENY cases, and using exact invocation plans. No application files move.
Register ownership in the canonical file map, document fallback script use, and
update the three role adapters/descriptions, pipeline and updater checks in the
same change. Any unimplemented limitation requires a tech-debt entry.

## Consequences

- Projects can use idiomatic layouts without mixing test-contract ownership.
- Classification is reviewable and access decisions can be tested independently
  of agent prose or provider configuration.
- Coordinator must maintain exact invocation plans, trusted baseline artifacts and
  serial mutation intervals. This is deliberate operational responsibility.
- A project must resolve unknown/ambiguous ownership before agents write it.
- Native adapter containment is weaker than semantic prevention; the common audit
  rejects invalid results after execution and cannot undo external side effects.

## Revisit Trigger

Revisit if supported adapters provide verified per-invocation filesystem mediation,
if full inventory hashing becomes a measured bottleneck, if real projects require
safe submodule mutations, or if the product requires protection against malicious
agents rather than cooperative workflow enforcement. Do not weaken default denial
or silently broaden directories to handle any of these cases.
