# ADR 0007 — Local Coordinator decisions and guarded invocations

## Date

2026-12-28

## Context

Milestone 07 asks for fewer repeated decisions, instruction reads and wait
turns across every process. A role result can influence routing. Only the
Coordinator may accept evidence, approve the next plan and submit a receipt.
The host controls dispatch and the lifetime of the operation.

## Alternatives

1. Keep manual orchestration. Flow maintainers have no new code to support,
   but each host must reconstruct order and bind each audit to its invocation.
2. Use small standard-library helpers and the existing guard and reporter.
   Enki maintainers own transition tests, source selection and crash handling.
   Host adapters still supply verified facts and waits.
3. Add a launcher or workflow service. Runtime maintainers would also own
   credentials, availability, cancellation, upgrades and host integration.
   This exceeds the approved authority and adds a deployment dependency.

## Evidence

| Claim | Evidence level | Source / verification |
|---|---|---|
| Process scope, portability and host authority | Repository | `docs/llm/milestones/07-coordinator.md`, `docs/architecture/development.md` |
| Sequencing, counts, checks and approvals | Repository | `commands.md`, `pipeline.md` including Reviewer-loop, `agents.md`, `tasks.md`, `model-selection.md` under docs/llm |
| Guard binds checkout, plan and snapshot, journal validates event identities | Repository | ADRs 0001–0002, `src/enki/boundaries.py:main`, `src/enki/run_report.py:normalize_event`, `reconcile` |
| Both updaters and cached worktrees need the helpers | Repository | `src/enki/cli.py`, `scripts/sync_agent_flow.py`, `src/enki/worktree_source.py:RUNTIME_SOURCE_FILES` |
| Local grouping reduces model turns on capable hosts | Assumption | Compare baseline and candidate per AC-4. Record capability gaps and unavailable counters separately. |

## Decision Quality Bar

| Criterion | Evaluation |
|---|---|
| Correctness | Replay only legal actions. Guard acceptance and Coordinator review of actual evidence remain separate gates. |
| Existing system fit | Reuse installed helpers, existing catalogs, report events, roles, phases and command grammar. |
| Blast radius | A routing defect affects every adopting host. Reject unknown inputs and preserve independent checks. |
| Reversibility | Finish or reconcile open operations before reverting to documented manual choreography. |
| Migration path | Install both helpers together. Preserve older source archives as their own versions. No report or task migration. |
| Operational risk | One active invocation per checkout. Interrupted or contradictory receipts block dispatch until reconciled. |
| Observability | Return next action, counters, invocation ID and guard result. Keep the existing run journal authoritative for measurement. |
| Security/privacy | Trusted external state and helper bytes, no expanded grants. Pass safe summaries and references only. |
| Performance/cost | Replay a command's short history and read applicable rules locally. Git inventory is still required. Savings need measurement. |
| Maintainability | One transition function for preview and execution, one selector for all adapters. |
| Change and support cost | Option 2 adds local failure paths but reuses both maintained protocols. Option 1 retains repeated work and option 3 adds service operations. |
| Testing strategy | Table-driven routes and invalid orders, disposable Git and real journals, interrupted writes, callback traces, context inclusion, update and archive parity, paired synthetic evaluation. |

## Decision

Choose option 2. Use `python3 -B .enki/runtime.py` from the checkout root.
Keep the current command parser, report start, pause/resume, seal and publish
protocol. Initialize after resolving the pipeline and prerequisites. Unresolved
task, scope, profile, ops, generated acceptance or approval facts require the
existing clarification/choice procedure before dependent work. Never infer
authorization from a command, model setting or successful audit.

### Decisions and receipts

`evaluate(pipeline, events, *, subtype=None, security=False)` returns at least
`{action, role, chain, reviews, corrections}`. A delegated action uses its
canonical role name for both action and role. Coordinator and terminal actions
have null role. Chain is the active guard phase, including both phases of mixed.
Use catalog pipeline names. Only review requires a subtype (code, sec or full).
Explicit security is optional only where pipeline.md allows it.

Replay ordered objects with `action` equal to the expected action, `outcome`
and applicable details. Reject malformed, skipped, duplicate, contradictory or
post-terminal receipts. These are Coordinator attestations of checked evidence.
Commands, expected results, source state, identity and approval evidence remain
in the approved plan and handoff. No command execution or check runner here.

| Process | Normal transitions (default outcome `ok`, terminal action `done`) |
|---|---|
| task, sync | Same-named Coordinator action after validated CRUD selection or memory selection. No role. |
| audit | auditor, optional security-reviewer. |
| review | inventory, reviewer for code/full, security-reviewer for sec/full, validator then coverage for full. Each `ok` means stage complete. Findings and executed test failures are independent of completeness. |
| plan | planner, architect only on escalation, then stop. |
| fix, code | Coordinator plan, test-writer, red:pass, developer, targeted:pass, reviewer:approve, optional security-reviewer, final:pass. |
| code-only | planner, same application sequence after planning through security, validator:pass instead of Coordinator final. |
| deploy-only | planner, devops preparation, reviewer:approve, optional security-reviewer, requested authorized rollout, validator:pass. |
| mixed | code-only through Validator then deployment phase without another Planner. Only `devops:unchanged` on an unchanged approved candidate can skip repeated review. Keep counters across phases. |
| iac | planner, iac-test-writer, red:pass, iac-developer, targeted:pass, reviewer:approve, optional security-reviewer, artifact, validator:pass, requested authorized apply. Validator failure is terminal. |

- `planner:escalate` inserts `architect:approve` including accepted amendments.
  Include mandatory IaC escalation on R3+, multiple providers or backend change.
  A conflict stops. Plan details `test_level` and `developer_level` default to
  senior. Junior selects the corresponding application role with `-junior`.
  `senior` from junior retries as senior. Senior developer `scope` requires
  Coordinator `scope:ok` and a newly approved plan before retry.
- Local `plan` with `reuse` (nonblank reason) substitutes `baseline:pass` for
  test author and red. A documentation-only fix with `direct` reason uses
  `documentation` then independent review and final direct checks. Route
  project-owned audit/ops corrections to Auditor. A `dependencies` request
  before red/baseline inserts senior developer or iac-developer restricted to
  manifests, then `readiness:pass` before returning. Wrong red requires test
  revision. Setup failure cannot satisfy red.
- `reviewer:changes` routes `owner` (default implementation, or tests or
  documentation) to the authorized author. Use Fixer for milestone implementation
  findings. Repeat applicable targeted checks and review. Count only verdicts,
  at most three reviews and two correction passes. Exhaustion yields `escalate`.
  Changed inputs invalidate affected approvals and checks. Failed checks never
  advance. Resume recoverable corrections with the owner and fresh review.
- Planner booleans `rollout` or `apply` express explicit requests only.
  For every IaC plan and any requested rollout supply `risk` (R0–R4) and
  `target`. Include `providers` (positive count) and `backend_change`
  (boolean) for IaC. Use `provider_effects` for preparation that requires
  a prior DevOps gate. That operation is `artifact-preparation`.
  Include the reviewed `source` on approval, including the code review
  when a mixed rollout may reuse it. Artifact preparation and successful
  IaC validation both require the same `source`, `target` and `artifact`
  even without apply. Use an evidence reference binding the actual path,
  hash, Git ref and immutable version when applicable. Check the original
  evidence before submitting the reference. Authorization and the associated
  DevOps result must agree on `operation`, `source`, `target`, `risk`,
  `approval` and, for apply, `artifact`.
  Require `authorization:ok` with approval evidence before a separate DevOps
  invocation. Use an empty checkout write list for authorized rollout,
  provider-side artifact preparation and apply. Only the earlier deployment
  preparation may request checkout changes. Bind to the reviewed source,
  operation, target and applicable verified artifact identity. Provider-side preparation with effects requires
  its own prior DevOps gate. The helper issues no runtime permissions.
- `clarify` or incomplete required work suspends the current action. Coordinator
  may also submit `pause:ok` while idle. `resume:ok` after the report resumes
  restores the pending step and counters. `failed` and `interrupted` stop
  progression. Keep interruptions distinct from an elapsed wait interval.

### Invocation boundary

All commands take `--state DIR` and return JSON with the current decision.

- `init --run-dir DIR --pipeline P [--subtype S] [--security] [--mode MODE]`
  binds fresh private external state to the running report, command, host,
  checkout, catalogs and selected route. Default mode is `default`.
  Retain the returned `runtime_path` outside the checkout for all later
  calls. A report resumed after a pre-route clarification can initialize
  here if no role invocation has occurred.
- `step [--event-json JSON]` reads or records a Coordinator action. Reject
  delegated receipts through this path.
- Check each actionable role's `next_profile` with the host before
  preparing its invocation. A mismatch requires resolution before proceeding.
  `prepare --plan FILE --agent-path NAME` validates the expected role, chain,
  profile and exact plan. Reserve the checkout, freeze the external plan,
  record invoke and then snapshot. Return `action=wait`, `invocation_id`,
  `profile` and `snapshot_sha256` only after successful preflight. The host
  launches once after confirming native settings. Each follow-up has a new ID.
  Supply known `--thread-id`, `--turn-id`, `--model` and `--effort` at
  preparation. Only host-confirmed values belong in these fields.
- `complete --invocation-id ID --status completed|failed|interrupted`
  takes `--outcome VALUE` for completed work, optional `--details-json OBJECT`
  (cannot replace identity, action or outcome), `--summary TEXT` and repeated
  `--finding TEXT`. After the host confirms termination, audit the frozen
  baseline even on cancellation or failure. Persist audit before writing report
  completion. Return `audit` and next decision. Denial blocks advancement.
  Exit 0 for a recorded decision, 1 for denial, 2 for invalid input or inspection
  error. A recorded failure is never workflow success.
- For a confirmed late rejection before the role started, submit
  `complete --invocation-id ID --status not-launched` with a safe reason.
  Audit the prepared interval and record an interrupted invocation. Pause
  and seal the report. Resolve the settings before resuming the same role
  with a new invocation ID. Any file change during a confirmed nonlaunch
  blocks the route even if the plan permitted writing that path. Preserve
  the change and record the interruption. An unknown launch requires
  reconciliation.
- Keep one source from standalone review inventory through coverage. A
  change invalidates that evidence. RED and baseline checks likewise bind
  the checkout for the implementation handoff. For an escalation or
  approved scope retry carry forward the audited source, including
  permitted partial edits. Reconcile intervening changes before proceeding.

Bind each review attempt to its own round. A clarification, incomplete
result, confirmed nonlaunch or pause retains the expected candidate.
Reconcile any change before another invocation. A changed implementation
needs fresh targeted checks. A route without that gate uses the relevant
author handoff or the initial review snapshot. Preserve the independent
audit after each role.

Initialization publishes its unique report binding after the trusted files
and state are complete. Before publication, retry on the same report using a
fresh private directory. After publication, retry a pristine initialization
with the identical path and options. Resume an active run with `step`.
For an older incomplete binding use the original path and the same report.
Stop if inspection finds another owner, active operation or conflicting files.

Keep plans, snapshots, digests and atomic state outside checkout and Git
metadata, protected from delegates. Reject unsafe paths and competing operations.
Run trusted helper bytes throughout, including the entry point after delegation.
Use stable event IDs and reconcile against the matching journal before replay.
If interrupted, inspect the active ID with step, recover the original handle
or confirm it stopped, then finish the same audit and completion once. Reuse
an already persisted audit after a journal write. Never re-snapshot over an
open interval. Missing trustworthy evidence or a partial preparation blocks
dispatch pending explicit reconciliation and interrupted reporting. Preserve
the delta. No automatic reset, lease stealing or duplicate launch.

The CLI lock adapter requires POSIX file locking and a writable private
user directory under the host temporary root. All invocations for a checkout
must share that location. On hosts without these facilities select the
manual guard and reporting protocol before starting the route. An error
after initialization requires reconciliation of the original run.

### Verified assignments

`prepare --brief TEXT` accepts a nonblank approved assignment summary for
any delegated role. Include the relevant [case inputs](../pipeline.md#agent-handoffs)
once, with safe references and actual checks. The Coordinator evaluates their
meaning. Do not supply secrets or raw transcripts. Use `--include-role` if
the host does not inject the registered system prompt. The helper selects
the pending role and bound host adapter. A task name and model alone do not
establish native prompt delivery. Keep host permissions and profiles mandatory.

Use the absolute `assignment_path` and `assignment_sha256` returned on successful
preparation. Send both with the instruction to verify SHA-256, read those same
bytes and follow the assignment only for the selected role. Stop on mismatch.
Check referenced evidence before use. The digest confirms file contents.
It cannot attest that an agent read them. Host launch, wait, independent
review, evidence checks and approval remain with their designated owners.

The private UTF-8 file identifies the invocation, workflow, checkout, source
and frozen guard plan. Role instructions, when requested, and the selected
Reviewer protocol precede case data. Only Reviewer receives a protocol.
Standalone review uses the project protocol and subtype. Implementation
review uses the active execution marker and milestone round. The first
review in a phase covers that entire phase. Later reviews cover corrections
since the last verdict in the same phase. Supply prior finding IDs and
author responses. The assignment and captured files stay out of reports.

For automatic attribution, use file delivery throughout the author and
review sequence. The runtime captures bounded preimages of planned text
files and checks their bytes against guard observations. Author intervals
include changes to previously dirty files. The baseline is the observed
file when that invocation began. Do not substitute a diff against HEAD.
If evidence is incomplete, for example after an index change, binary file,
oversize input or gap between audited sources, reconcile the entire change.
Supply `--delta FILE` with the implementation Reviewer brief only after
verifying the complete attributed evidence against the plans, audits and
actual candidate. Use a private external UTF-8 file. The runtime freezes
the evidence, inlines up to 6,000 UTF-8 bytes and references larger deltas
by absolute path and SHA-256. A supplied delta cannot waive an audit,
authorization, integrity check or source gate.

Keep the private files through completion, retries and review. Restrict
access to authorized readers. A prepared `step` recovers the same assignment
without authorizing another launch. Always complete the original audit
after termination. Reconcile tampering or partial publication before
proceeding. On hosts without shared private reads, omit the brief and both
optional flags from the outset. Deliver the complete manual assignment under
the same rules, including the selected protocol, evidence and approvals.

### Context and waits

`process_context.compile_context(root, pipeline, runtime, *, mode="default",
role="coordinator", subtype=None, security=False)` returns `text`, `sources`
and `profile`. CLI `process_context.py --root DIR --pipeline P --runtime R`
accepts the corresponding optional flags. Use one
`resolve_profile(root, pipeline, role, runtime, mode="default")`. Select
applicable canonical sections including common gates, conditional branches
and project inputs. Fail visibly on missing required material. Keep host and
project facts explicit, including required readings and missing facts. Profile
is requested only. Update installed mirrors and all adapters together.

`runtime.wait_for(handle, receive, deadline, *, clock=time.monotonic)` lets a
capable adapter call blocking `receive(handle, remaining_seconds)` repeatedly
inside one host call. Only `{"status":"pending"}` continues. Preserve messages,
cancellation, errors and terminal events intact. Propagate callback exceptions.
Use one absolute monotonic deadline. Expiry returns
`{"status":"unknown","handle":handle}`. On hosts without callbacks use
native notifications or long supported waits on the original handle. Disclose
limits. Never poll through a model when blocking is available.

## Consequences

Coordinator retains semantic judgment and report ownership. Tests must detect
drift between canonical rules and transitions. Private state depends on host
isolation and single-writer discipline as in ADR 0001. The manual protocol
remains available to older installations.

## Revisit Trigger

Revisit if hosts expose durable transactional invocation receipts, if a route
cannot be represented without losing an existing gate, or if paired evidence
shows the helper increases repeated work.
