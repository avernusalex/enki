# ADR 0003 — Persistent task records

## Date

2026-10-28

## Context

The user approved `enki task create/list/delete`, optional milestone membership,
soft deletion and execution through a selected existing flow and task ID. Larger
milestones need independently executable task contracts. Task creation must not
execute implementation, and task completion must not close a parent milestone.
Coordinator requested a concrete storage and lifecycle contract before tests.

## Alternatives

1. **Individual stdlib JSON records (chosen):** follows existing local helper
   patterns, gives each task one inspectable persistence unit and requires no
   new dependency. Listing and ID allocation scan the store.
2. **Markdown with structured frontmatter:** familiar for specs, but adds parsing
   and synchronization rules for machine-owned lifecycle/history fields.
3. **SQLite or an external tracker:** useful for concurrent writers and indexed
   queries, but introduces a database or service lifecycle without a current
   concurrency, queue or integration requirement.

## Evidence

| Claim | Evidence level | Source / verification |
|-------|----------------|-----------------------|
| Existing helpers use stdlib JSON, atomic replacement, JSON output and error exit 2 | Repository evidence | `src/enki/run_report.py`: `safe_path`, `atomic`, `main` |
| Both updater entry points install standalone helper source byte-for-byte | Repository evidence | `src/enki/cli.py` and `scripts/sync_agent_flow.py`: `install_run_report` |
| Task control writes belong to Coordinator | Repository evidence | `docs/llm/boundaries.md`; `src/enki/boundaries.py:protected` already protects `docs/llm/tasks/**` |
| Current operations use one writer during an attributed invocation | Repository evidence | `docs/llm/boundaries.md`, single-writer snapshot/audit contract |
| Installed `docs/llm/**` is excluded from Git by default | Repository evidence | Both updaters' `local_exclude_patterns` |
| JSON files have lower maintenance cost for this scope than a parser or database | Assumption | No benchmark or effort estimate; justified by existing stdlib helper patterns and absence of concurrent-query requirements |

## Decision Quality Bar

| Criterion | Evaluation |
|-----------|------------|
| Correctness | Explicit record schema, task selectors and lifecycle preserve user intent and distinguish task completion from milestone acceptance |
| Existing system fit | Stdlib standalone helper, Coordinator control writes and existing report lifecycle; role grants unchanged |
| Blast radius | Local task records, updater delivery and chat routing; no infrastructure operation |
| Reversibility | Stop using helper without removing records; versioned JSON can be exported or migrated later |
| Migration path | Additive schema version 1; existing repositories have no task-store migration; unknown versions reject without rewriting |
| Operational risk | Single writer, validate before mutation, atomic single-record replacement; no cross-file transaction required |
| Observability | Current status, append-only history within each record, run IDs and verification summaries; JSON errors identify failures |
| Security/privacy | Reject unsafe identifiers, paths and symlinks; no shell execution from record content; preserve existing host controls |
| Performance/cost | Linear store scan, no network/API cost; scale and performance remain unmeasured |
| Maintainability | One schema and helper source; documentation and tests pin public behavior rather than private function names |
| Change and support cost | Enki maintainers own helper/schema and duplicated installer hooks; Coordinator owns records. Expected lower initial/support effort is an assumption, with migration costs deferred until a concrete need |
| Testing strategy | Public CLI CRUD/lifecycle, malformed data and path safety, immutable identity/history, both installer variants and reporting; independent review covers prompt routing |

## Decision

### Storage and ownership

Implement `src/enki/tasks.py`, installed byte-for-byte as `.enki/tasks.py`.
It is standalone Python with stdlib only and public `main(argv=None) -> int`.
Records live at `ROOT/docs/llm/tasks/T-001.json`. They are project-owned living
data, not seed templates or versioned reference templates. Both updaters must
preserve this entire record directory: never copy bundled task records into it,
replace/delete existing records or create reference updates for them. Managed
instructions live separately in `docs/llm/tasks.md`. Retain current Git exclusion
policy; this feature does not automatically commit or change tracking settings.

Coordinator is the only workflow author of records and invokes the helper outside
all delegated snapshot/audit windows. Application authors and reviewers receive
read-only task context and do not gain record-writing permissions. The helper
is cooperative validation, not a new authorization boundary.

### Helper interface

All commands require `--root ROOT`, an existing directory; a Git repository is
not required by this helper. These are internal terminal operations used by
Coordinator, not additional chat subcommands:

```text
create --root ROOT --title TEXT --description TEXT --acceptance TEXT [--acceptance TEXT ...] [--milestone SELECTOR]
list --root ROOT [--milestone SELECTOR] [--include-deleted]
get --root ROOT --id T-001
delete --root ROOT --id T-001
transition --root ROOT --id T-001 --status {in_progress,blocked,done} --flow {fix,code,full,iac} --run-id ID [--reason TEXT] [--verification TEXT ...]
```

`create` requires nonblank title, description and at least one nonblank acceptance
criterion; preserve their supplied Unicode content. It creates `todo` only and
never invokes agents, reports, commands or implementation. List sorts by numeric
ID ascending; it includes done/blocked tasks but excludes deleted unless requested.
`get` returns any existing record, including deleted, for inspection.

Every normal operation emits one JSON object to stdout and returns 0. Single-task
operations return exactly `schema_version: 1`, `task` (the complete record),
`path` (absolute record path), and `changed` (boolean). `get` always has false;
create/valid transition true; delete true on its first change and false on repeat.
List returns exactly `schema_version: 1` and `tasks` (complete records).
Rejected CLI/input/state/I/O operations return 2 with an `error` string JSON object;
no traceback or partial success. `--help` may use ordinary argparse help output.

### Schema version 1

A record has exactly these fields; unknown/missing fields or wrong types reject:

| Field | Contract |
|-------|----------|
| `schema_version` | integer 1, not boolean |
| `id` | canonical `T-` plus positive integer padded to at least three digits, e.g. T-001 or T-1000 |
| `title` | nonblank string |
| `description` | nonblank string |
| `acceptance_criteria` | nonempty list of nonblank strings |
| `milestone` | null or canonical repository-relative `docs/llm/milestones/<name>.md` |
| `status` | `todo`, `in_progress`, `blocked`, `done`, or `deleted` |
| `created_at` | UTC RFC3339 timestamp |
| `updated_at` | UTC RFC3339 timestamp |
| `verification` | list of nonblank strings; empty initially |
| `history` | nonempty chronological list of events below |

Each history event has exactly `timestamp`, `from`, `to`, `flow`, `run_id`,
`reason`, and `verification`. `from` is null only for the first creation event;
otherwise it is the previous event's `to`. `to` is a supported status. `flow`
and `run_id` are both null for creation/deletion; execution events use an allowed
flow and nonblank opaque run-ID string. `reason` is a string, empty when omitted;
`verification` follows the record-field type. Timestamps accept UTC `Z` or
`+00:00`; generated values use `Z`. Reject timezone-free/non-UTC timestamps.

First event is null -> todo with null flow/run ID, empty reason/verification.
`created_at` equals its timestamp. `updated_at` equals the last event timestamp;
status and verification equal the last event's values. Event timestamps are
nondecreasing. Replay must obey the lifecycle below. Record ID equals its filename
stem. Immutable content/identity/milestone/creation fields are not rewritten by
get, delete or transition; only lifecycle fields change.

On create, scan existing records including tombstones and allocate max numeric ID
plus one (empty store starts at T-001). Never reuse deleted IDs or fill gaps.
Noncanonical spellings such as T-1, T-0001, T-000, traversal and absolute IDs reject.
No shared counter or index file is needed.

### Milestone references

Valid parents are direct regular `.md` files in `docs/llm/milestones`, excluding
`00-template.md`. Resolve selectors as follows:

- Numeric selector: compare its integer value with the leading numeric component
  before the first hyphen in each filename stem; exactly one match is required.
- Name selector: exact filename stem or exact filename, never fuzzy matching.
- Path selector: exact normalized repository-relative path within that directory.

Reject absolute/traversal/backslash paths, nested paths, missing or ambiguous
matches and symlinks. Create and filtered list resolve the selector and require
an existing unique parent. Store only its canonical relative path. Unfiltered
list/get/delete remain usable if a parent is subsequently removed: persisted
validation checks reference syntax, not current existence. Coordinator must read
the current parent constraints before execution and block execution if unavailable.
No helper operation creates, modifies or marks a milestone complete.

### Lifecycle and evidence

| Operation | Permitted current status | Result |
|-----------|--------------------------|--------|
| transition in_progress | todo, blocked | Start/resume execution; clear current verification, retain old evidence in history |
| transition blocked | in_progress | Record a nonblank reason and optional verification evidence |
| transition done | in_progress | Require at least one nonblank verification result |
| delete | todo, blocked, done | Append deleted event; retain all existing content/history and current verification |
| delete | deleted | Return unchanged record without timestamp/history mutation |

All other transitions reject without writing. In particular, no deletion while
in_progress, no reopen from done/deleted, no transition to todo/deleted through
`transition`, and no same-status execution transition. To recover an interrupted
in_progress task, Coordinator records blocked with the active attempt's flow/run
ID and a factual reason, then starts a new or resumed attempt after checking its
scope. `blocked` can resume under another explicitly selected flow.

The blocked/done event must use the same flow/run ID as the immediately preceding
in_progress event. Each in_progress event uses nonblank run ID and allowed flow;
it may have an optional reason but must not carry verification flags. A blocked
event records supplied verification (possibly empty), and done records its required
verification. A delete event uses empty reason, null flow/run ID and copies the
current verification. This makes current fields derivable from history.

Verification strings contain safe factual summaries of checks and results, not
raw logs, secrets or inferred success. The helper validates their presence and
shape, not the truth of tool results. Coordinator sets done only after the chosen
flow's independent review and required checks succeed. Failed checks or required
clarification become blocked with evidence/reason. Reporting success or failure
alone does not determine task status. Parent milestone AC validation remains separate.

### Validation and writes

All operations first validate existing store records before returning results or
mutating. An absent store is empty; list returns [] without creating directories.
Get/delete/transition of a missing ID reject without creating anything. Validate
input, referenced milestone and existing records before creating directories.

Treat every direct `.json` entry as a task record: noncanonical filenames,
non-regular files, malformed JSON, duplicate JSON keys, unknown schema versions,
ID mismatch or invalid history reject the operation. Other file extensions may
exist but are not records. Reject symlinks in root/store/record/parent-reference
paths and existing non-directory ancestors. Do not follow them or silently omit
unsafe records. Use the existing safe-path/atomic-write pattern; errors preserve
previous record bytes. Write one complete record atomically, with cleanup of
helper-owned temporary files. No write should truncate a valid record on failure.

For Git repositories, the task helper serializes local task mutations with a
lock in the common Git directory. Prepared worktrees share the primary checkout's
task records. Coordinator still owns lifecycle operations, and each checkout
retains its own attribution windows and reports. Task history links execution to
a run ID. After an interrupted operation, inspect the task and its report before
deciding the next transition. Joint task/report recovery and local scan cost are
tracked in technical debt.

### Chat and flow integration

The user-facing management grammar is `enki task create <description>`,
`enki task create milestone <selector> <description>`, `enki task list`,
`enki task list milestone <selector>` and `enki task delete <ID>`.
`enki task list all` exposes tombstones. `mode` is not accepted for management.
Unknown subcommands reject with the available create/list/delete list; bare
`enki task T-001` and `enki task run ...` do not execute anything.

`enki fix/code/full/plan/iac T-001` resolves the explicit task before milestone/generation
logic. A malformed/missing T- selector never becomes a generated milestone goal.
Read the task contract and current parent constraints; execute only the task.
Deleted tasks cannot execute or plan. Done tasks may be inspected/planned but are
not reopened or executed. `plan` leaves lifecycle state unchanged. Planner's output
for task selectors stays in chat/run context with a STATE reference; do not append
it to the parent milestone. Other execution flows, including code, transition the task before role
work and record outcome afterward, outside boundary windows.

Selected `fix` may implement a bounded small new feature stated in a persisted task,
while ordinary free-text `fix` remains a local correction. Large/public-contract,
architectural, migration, IaC or deployment scope requires an appropriate explicitly
selected flow or splitting; never automatically promote to full or iac. Existing
role categories/domains, junior restrictions, test-first rules and review remain.

Management uses report command `task`; operation and task ID belong in safe
Coordinator summaries. Selected execution keeps its chosen report command and
stores the run ID in task history. Reuse existing report schema/lifecycle; do not
add fake role invocations or infer a task's completion from report success.

## Consequences

- Tasks survive updates, soft deletion and chat handoffs as inspectable local data.
- Workflow selection is separate from task identity and parent milestone scope.
- Coordinator maintains lifecycle truth and verifies outcomes; the helper enforces
  storage shape and transitions without running implementation.
- Linear scans and serialized writes fit the current local model. Coordinator must
  track the known concurrency/scale limitation and revisit it if requirements change.
- Unknown schemas fail safely; a future schema change needs an explicit migration.

## Revisit Trigger

Revisit when simultaneous task writers, large-store measurements, task editing or
reopening, automatic dependency scheduling, or external tracker synchronization
becomes an approved requirement. Benchmark before replacing the local store for
scale; add a migration contract before changing schema version.

## Code workflow amendment — 2026-10-28

The user approved enki code T-001 for bounded saved application tasks. Add code
to the allowed execution-flow enum, without changing schema 1 field shapes or
lifecycle rules. Code uses Coordinator's short plan and final checks with optional
coverage author, Developer and independent Reviewer; no Planner, Architect,
separate Fixer or Validator. Only saved task IDs are accepted. Existing fix/full/
plan/iac behavior, guard phase code-only and role grants remain. Architectural,
large/public-contract/migration/infra/deploy scope requires the user's workflow
choice or splitting, never automatic promotion. Updated helpers read both existing
flow records and code records; task/report histories retain their matching run IDs.

## Code workflow choice amendment — 2026-10-31

For saved application tasks, full is recommended for architectural, substantial,
public-contract or migration-source concerns. This recommendation is advisory:
Coordinator warns and offers Continue code / Switch to full, using a native choice
UI when available. An explicit informed choice to stay in code is honored without
mandatory Architect dispatch or repeated refusal for that concern. Coordinator
records design decisions in the short plan and retains tests, independent review
and final verification. See pipeline.md's Code workflow choice for the normative
pause/resume and flow-switch lifecycle. No task/report schema or role grants change;
unbounded/unknown requirements and real infrastructure/runtime approvals remain
separate constraints. This amendment supersedes the earlier code workflow advice
where it required selecting another flow solely for these application concerns.
