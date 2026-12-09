# Persistent tasks

This Enki-managed file defines task management and flow selection. The exact
schema, helper CLI, validation and lifecycle table are normative in
[ADR 0003](decisions/0003-task-records.md). User task records are project-owned
living data, preserved by updates; they are never bundled templates or reference
updates. Do not place example task records in the installed store.

## Chat commands

```text
enki task [mode <name>] create <description>
enki task [mode <name>] create milestone <selector> <description>
enki task [mode <name>] list [all] [milestone <selector>]
enki task [mode <name>] delete T-001
```

Coordinator extracts the stated title, description and observable acceptance
criteria from user intent and repository evidence. If these are unclear, ask
before persisting; never manufacture requirements. Create returns a stable ID
and todo status, without running implementation. No Planner or author is needed
for management. List displays ID, title, status and optional parent, sorted by
numeric ID; all includes deleted. Delete retains the full record/history and
is idempotent. It does not undo implementation. Deleting an active in_progress
task is rejected; first resolve the active attempt through its existing workflow.
Task management accepts the common mode syntax before the subcommand. Only the
Coordinator session profile applies; do not invent subagent invocations or claim
that a parsed mode changed the main chat model. See model-selection.md.

## Storage and identity

In external mode the same task helper uses PostgreSQL. It loads the shared
record and history, resolves milestones from shared memory, and sends changes
with the observed version. PostgreSQL assigns the visible `T-NNN` number.
An offline-created task has a provisional numeric ID accepted as an alias
after synchronization. Writes marked `queued` are durably saved but pending on
the server. A queued claim is provisional. External completion requires a
published commit from the active run's branch (`--remote origin` by default).

In local mode the following file storage contract applies.

Records live at docs/llm/tasks/T-001.json, one JSON object per task. They contain
schema_version, id, title, description, acceptance_criteria, optional milestone,
status, UTC timestamps, verification summaries and replayable history. IDs are
canonical T- plus a positive integer padded to at least three digits. Allocate
one above the existing maximum, including deleted records; never reuse IDs.

Milestone association is optional and stores a canonical relative Markdown path.
Creation/filtering requires an existing unique parent; number, exact name or exact
relative path is accepted under ADR 0003. Missing/ambiguous parents fail without
writes. Tasks remain inspectable/deletable if a parent is later removed; execution
must first recover the parent's current applicable constraints.

Do not edit task JSON manually as part of implementation. Coordinator invokes
the installed helper outside every delegated snapshot/audit window. The helper
validates all records, rejects corrupt stores and unsafe paths, and writes one
record atomically. It does not run shell commands or interpret task text as code.
Git-backed local task mutations use a lock in the common Git directory to
serialize task ID allocation and lifecycle changes. A worktree initialized by
`enki worktree prepare` uses the primary checkout's local task store. Pass the
current worktree as `--root`. Local milestone selectors for shared tasks resolve
in the primary checkout. Keep the primary and worktrees on the current helper
when working in parallel. Use separate prepared worktrees for parallel
execution. A shared task write can appear in a primary checkout's concurrent
boundary audit. Each checkout owns its handoff and reports.

## Selected flow and lifecycle

```text
enki fix T-001
enki code T-001
enki full T-001
enki plan T-001
enki iac T-001
```

There is no task run or bare task-ID execution subcommand. A T- selector is
resolved before milestone/generation rules. Invalid/missing/deleted tasks never
become generated milestone goals. Read the saved task contract and current parent
scope/constraints; execute only the task, not the parent's whole scope. Use task
criteria in place of a milestone spec without a new milestone file or routine
acceptance confirmation. Plans stay in chat/run context with a handoff reference;
do not replace the parent's plan.

Full/plan/iac retain Planner; fix/code use Coordinator's short plan. A bounded small
feature in a saved task may use fix, with tests first where needed and independent
review. Ordinary free-text fix remains correction-only. Existing suitability
rules for other flows remain unchanged. Architectural/public-contract/migration-source
application work in code follows
pipeline.md's warning and explicit Continue code / Switch to full choice; the
user's informed choice to retain code takes precedence over that recommendation.
Unbounded criteria still need a bounded contract; actual IaC/deployment/runtime
work requires the appropriate role/domain and approvals. Never promote automatically
or broaden grants.

Plan leaves execution status unchanged, including done tasks; deleted tasks cannot
be planned. Done/deleted tasks cannot execute again or reopen in this version.
For execution, validate selection and parent first, then transition todo/blocked
to in_progress with the selected flow and run ID before execution-role work.
The corresponding done/blocked event must match that active attempt. Required
clarification, failed checks or interruption become blocked with a factual reason;
success becomes done only after review and required checks, with verification
summaries. Resume a blocked task by an explicit flow selection. Recover an
interrupted active attempt to blocked before starting another. Invalid selection
or missing parent before an attempt starts leaves task state unchanged.

Finishing all children does not automatically finish a milestone. Verify its
shared integration result and all overall acceptance criteria separately.

## Installed helper

Coordinator uses these deterministic internal operations, not extra chat commands:

```text
python3 -B .enki/tasks.py create --root . --title 'Title' --description 'Goal' --acceptance 'Observable result' --milestone 01
python3 -B .enki/tasks.py list --root . --milestone 01
python3 -B .enki/tasks.py list --root . --include-deleted
python3 -B .enki/tasks.py get --root . --id T-001
python3 -B .enki/tasks.py delete --root . --id T-001
python3 -B .enki/tasks.py transition --root . --id T-001 --status in_progress --flow fix --run-id RUN_ID
python3 -B .enki/tasks.py transition --root . --id T-001 --status blocked --flow fix --run-id RUN_ID --reason 'Required clarification'
python3 -B .enki/tasks.py transition --root . --id T-001 --status done --flow fix --run-id RUN_ID --verification 'Regression and module checks passed; review approved'
```

Milestone flag is optional. Acceptance/verification flags may repeat. The blocked
and done examples are alternative outcomes of an active attempt. Helper returns
JSON and exit 0 on success, or JSON error and exit 2 on invalid input/state/I/O;
see ADR 0003 for exact output shapes and validation. Evidence is a safe factual
summary, never raw logs/secrets or a fabricated successful check.

## Reporting and preservation

CRUD starts reporting command task before work; include operation/ID in the
final Coordinator outcome alongside report links. Use existing event summaries
only when those events occur; do not invent journal note events or role calls. Selected execution/planning reports keep their chosen flow
command. Link active execution to run_id/flow in task history. Record task/state
outcomes before sealing and publish the existing report. No new report schema
or fabricated role invocation is required. CRUD/status/history/report control
writes are outside delegated guard intervals. Reporting failure does not change
the actual task outcome; recover using actual task/report state.

Both installers ship the same standalone helper and preserve records/history.
Current local docs/llm Git exclusion policy stays unchanged. There is no concurrent
writer coordination, task/report transaction or measured large-store guarantee;
see TD-014 in project technical debt.

## Code-only task implementation

Choose enki code T-001 for a bounded feature, behavior change, refactor or fix
with saved criteria. Code accepts only a saved task ID; no free-text goal or
milestone selector is converted into a new task/spec. The shared lifecycle uses
flow code with the actual run ID. Reports keep command code. Existing schema 1,
attempt binding, evidence requirements, immutable history and parent validation
remain unchanged. Done/deleted tasks cannot execute or reopen.

The workflow is Coordinator short plan, optional missing/changed-coverage tests,
Developer, independent Reviewer and Coordinator checks. It does not dispatch
Planner/Architect/separate Fixer/Validator. Architectural/public-contract or
migration-source application concerns trigger pipeline.md's Code workflow choice:
warn, offer Continue code / Switch to full, then honor the informed selection.
Keep that choice in the short plan and STATE/run context without inventing task
schema fields or history events. Actual forbidden domains, runtime approvals and
unknown/unbounded requirements remain separate constraints. There is no automatic
promotion. See pipeline.md for the full gate.
