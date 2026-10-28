# ADR 0002 — Local command run reports

## Date

2026-10-26

## Context

Every accepted `enki full`, `fix`, `code`, `plan`, `iac`, `audit`, `sync`, and `task` chat flow needs a
durable interactive report, including pauses and unsuccessful outcomes. Reports
must preserve semantic boundary attribution, avoid importing unrelated chats or
private message content, and distinguish command outcome from telemetry coverage.

## Alternatives

1. **Coordinator journal plus local runtime metadata collector (chosen):** explicit
   command membership, offline operation, no new dependencies; runtime formats need
   tested adapters and incomplete sources need explicit coverage labels.
2. **Reconstruct everything from whole chat logs:** fewer Coordinator events, but
   ambiguous command boundaries and unnecessary exposure of message content.
3. **Hosted telemetry service or visualization-skill dependency:** richer shared
   dashboards, but new permission, network, installation and operational coupling
   without a current requirement for centralized collection.

## Evidence

| Claim | Evidence level | Source / verification |
|-------|----------------|-----------------------|
| A standalone stdlib executable fits existing installation | Repository evidence | `pyproject.toml` has no runtime dependencies; `install_boundary_guard` in `src/enki/cli.py` and `scripts/sync_agent_flow.py` copies one canonical source |
| Report writes cannot occur during delegated snapshot/audit windows | Repository evidence | `AGENTS.md`, `docs/llm/boundaries.md`, ADR 0001 require one writer including ignored/generated files |
| Living run data must survive updates | Repository evidence | `docs/llm/files.md` and both updater template classifications distinguish managed templates from project state |
| Codex supplies lineage, turn context and response usage metadata | Measured evidence supplied by Coordinator | Local pilot inspected `session_meta.source.subagent.thread_spawn`, `turn_context`, `event_msg` task boundaries, and `token_usage_record`; latest cumulative turn usage matched deduplicated response usage in that pilot |
| All runtime installations retain the pilot format | Assumption, explicitly unsupported as a guarantee | Fixture-based adapter tests plus missing/unsupported coverage; do not infer tokens when records cannot be correlated |

## Decision Quality Bar

| Criterion | Evaluation |
|-----------|------------|
| Correctness | Explicit invocation journal, correlated turns, response deduplication and immutable measurement epochs prevent cross-command sums and moving totals |
| Existing system fit | Coordinator owns control writes; one stdlib module is installed by both updaters; role contracts stay unchanged |
| Blast radius | Local run artifacts and Coordinator workflow; reporting errors never replace the command's actual outcome |
| Reversibility | Additive versioned JSON and HTML; remove automatic reporting without migrating application data |
| Migration path | Both installers add the executable; existing run artifacts and project-owned templates remain intact |
| Operational risk | Truncated/missing telemetry is reported, repeated operations are defined, writes are serialized; no daemon or network dependency |
| Observability | Schema version, events, per-row provenance/coverage, immutable source offsets and diagnostics explain every displayed total |
| Security/privacy | Read allowlisted metadata only; no prompts, reasoning, logs or secrets in artifacts; escape HTML/JSON; reject unsafe paths and symlinks |
| Performance/cost | No external API cost; scan cost depends on local session inventory, with no unverified performance promise |
| Maintainability | Small public CLI, one source, fixtures for observed runtime records; other runtimes use the functional generic journal |
| Testing strategy | CLI lifecycle, correlation isolation, deduplication, mid-turn baseline, paused epochs, tampering/symlinks, hostile display text, offline rendering and both-updater parity |

## Decision

### Public interface and persistence

Implement `src/enki/run_report.py`, installed byte-for-byte as
`.enki/run_report.py`. Public Python entry point: `main(argv=None) -> int`.
Tests use that entry point or the standalone script, not private helper names.

```text
start --root ROOT --command {full,fix,code,plan,iac,audit,sync,task} --runtime {codex,claude,opencode} [--thread-id ID] [--turn-id ID] [--run-dir DIR] [--sessions-dir DIR]
event --run-dir DIR (--event-json JSON | --event-file FILE)
finish --run-dir DIR --status {completed,failed,paused,interrupted}
report --run-dir DIR
```

Every command emits one JSON object. Success exits 0 and includes `schema_version:1`,
`run_id`, `run_dir`, `status`, and `epoch`. Errors exit 2 with `error` and do not
silently reset existing data. `finish` and `report` also return absolute
`report_path`, `fragment_path`, and `snapshot_path`.

Default storage is `ROOT/.enki/runs/<generated-run-id>/`; explicit `--run-dir`
supports external storage. `run.json` stores identity, baseline and lifecycle;
`events.jsonl` stores validated events. `epoch-0001.json` and subsequent numbered
files are immutable sealed snapshots. `report.html` and `report.fragment.html`
render the latest sealed snapshot. Sealing another epoch never rewrites earlier
snapshots. Run data is not an updater template and must never be overwritten or
removed by an update.

`start` creates a fresh run and rejects an existing initialized run directory.
For Codex, omitted thread ID resolves from `CODEX_THREAD_ID`; omitted turn ID
resolves from the latest matching `task_started`. Ambiguous/unavailable identity
produces explicit unavailable telemetry coverage, never another chat's identity.
Other runtimes support the journal and nullable telemetry without pretending to
have a native log adapter. The collector's default Codex sessions root derives
from `CODEX_HOME` or the user's `.codex` directory; `--sessions-dir` overrides it.

### Event contract

Every input event contains `event_id`, `type`, optional UTC RFC3339 `timestamp`
(default receipt time), and optional safe `summary`. IDs are opaque strings, not
filesystem components. Types and fields are:

- `invoke`: required `invocation_id`, `role`; optional `parent_id` (default
  `coordinator`), `agent_path`, `thread_id`, `turn_id`, `model`, `effort`.
- `complete`: required `invocation_id`, `status` (`completed`, `failed`, or
  `interrupted`); optional `findings` array of safe summary strings.
- `pause`: optional safe `summary`; records the reason before `finish paused`.
- `resume`: optional `thread_id`, `turn_id`; reopens only a paused sealed run,
  captures a fresh baseline and starts its next epoch.

Reject unknown types/fields, invalid references, duplicate invocation IDs,
completion before invocation, and overlapping attempts for one `agent_path`.
Byte-equivalent normalized duplicate `event_id` is an idempotent no-op; reuse
with different data is an error. Each follow-up attempt has a new invocation ID.
Validate finite nonnegative telemetry numbers, timestamps, schema and lifecycle
when reading persisted data as well as on ingestion. Serialized Coordinator
calls are required; concurrent journal writers are unsupported and must not be
used. Only `resume` may append after a paused seal; terminal seals reject events.
Repeated `finish` with the same status returns/re-renders the existing snapshot;
changing a sealed status is an error.

### Measurement contract

The journal identifies command membership. Collect only registered root turns
and invocation attempts. When spawn exposes only a canonical task name,
`agent_path` resolves through verified session metadata parent lineage and the
registered root turn; optional native thread/turn IDs tighten that selection.
Use task start/complete bounds to distinguish follow-ups on the same path.
Ambiguous attempts remain unmeasured. Never include all descendants or all turns
of a thread merely because the thread once participated in this run.

At start/resume record source offsets and already-observed response identities
for the active root turn. At finish first capture source byte boundaries, then
read only complete records within those boundaries, excluding baseline responses.
Deduplicate usage by `(thread_id, turn_id, response_id)`; conflicting duplicates
produce a diagnostic instead of an arbitrary sum. Sum per-response `usage`, not
repeated cumulative `turn_token_usage` or `thread_token_usage`. Cached input and
reasoning output are subsets, never additional tokens. Preserve input, cached
input, output, reasoning output and total as distinct counters.

Every sealed snapshot contains `schema_version`, `run_id`, `epoch`, `command`,
`runtime`, `status`, `sealed_at`, `events`, `invocations`, `totals`, and
`source_boundary`. Rows include a `coordinator` row and invocation rows with
`id`, `parent_id`, `role`, `status`, nullable `model`, `effort`, `duration_ms`,
`tokens`, `coverage`, and safe `summary`/`findings`. Tokens use
`input_tokens`, `cached_input_tokens`, `output_tokens`,
`reasoning_output_tokens`, `total_tokens`. Missing values are null, not zero.
Coverage includes `state` (`measured`, `unavailable`, `partial`) and `reason`;
totals carry coverage too and must not disguise missing rows as a full sum.
`source_boundary` records capture time and each selected source's identity,
start/end byte offsets and diagnostic status. Store only normalized allowlisted
metadata, never raw session records. A resumed snapshot includes cumulative run
events/results and all disjoint measurement windows without double-counting.

The Coordinator's measured work ends at the seal boundary even if its hosting
chat turn is still active. Show that measured window as completed when the
command completes, with an explicit “measured through seal; later reporting and
publication excluded” label. Do not claim coverage of future records. Missing
or malformed records still require honest unavailable/partial coverage. Report
generation, publication and late records are outside the measurement window.
`report` reads only the sealed snapshot; rerendering is deterministic and never
rescans sessions. Wall duration and summed invocation durations are distinct:
parallel work must not be presented as elapsed command time.

### Presentation and orchestration

Produce offline HTML with timeline, call relations, sortable/filterable agent
table, model/effort/tokens/durations, coverage, and expandable safe details.
The fragment provides the same interaction without a document wrapper or host
dependency. No remote assets, network requests, raw reasoning, full prompts or
log bodies. Encode data safely for script contexts as well as visible text.
Reject symlinked run destinations, artifact files and source files; validate
paths before writing, and never use event IDs as paths. This is cooperative local
validation, not a security boundary against a concurrent malicious filesystem
actor. Use atomic replacement for mutable metadata and derived reports.

Coordinator automatically starts all eight flows, records calls/results/findings
and pauses/resumes, then seals and publishes local report links. Journal/report
writes occur outside delegated snapshot-to-audit intervals. Native visualization
capable hosts may emit the fragment content reference
`visualize{"path":"<absolute fragment path>"}` plus durable full HTML/JSON
links; other hosts provide local links. No visualize skill installation is
required. Reporting failure must be disclosed separately from the command
outcome, with preserved journal and a `report` retry path after a successful seal.

## Consequences

- Reports are portable, reproducible and command-scoped without a new service.
- Coordinator owns event completeness and serial writes; reporters do not grant
  agents additional filesystem permissions.
- Native runtime format drift and absent Claude/OpenCode telemetry remain
  explicit coverage limitations. Coordinator records these in technical debt.
- Coordinator updates command/pipeline rules, file map and installation docs;
  Developer changes only implementation/manifests; Test-writer owns fixtures and
  tests. Both updaters must preserve existing run data and project-owned files.

## Revisit Trigger

Revisit when additional runtime telemetry is verified, measured scan cost is a
problem, concurrent writers or centralized reports are required, or an incident
shows that correlation or metadata filtering admits unrelated/private content.
