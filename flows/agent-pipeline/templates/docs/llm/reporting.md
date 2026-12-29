# Command run reporting

Reporting is a shared Coordinator lifecycle for **all registered chat flows**:
`full`, `fix`, `code`, `plan`, `iac`, `audit`, `sync`, `task`, and `review`. Terminal installer commands are not
chat flows. The command registry remains `commands.md`; this file defines the
reporting protocol. Architectural contract: ADR 0002.

## Start and persistence

After recognizing a supported command and preset, before resolving its spec or
doing flow work, run:

```bash
python3 -B .enki/run_report.py start --root . --command full --runtime codex
```

Replace `full` and `codex` with the actual flow and host. Capture the JSON output
and retain `run_id` and absolute `run_dir` throughout the flow and handoffs.
Codex identities resolve from `CODEX_THREAD_ID` and the local active turn when
available. Explicit `--thread-id`, `--turn-id`, `--sessions-dir` support hosts
that supply those values. No API key or network service is required.

Default artifacts are `.enki/runs/<run-id>/`. `--run-dir` selects an external
directory if needed. This is Coordinator-owned living run state, never an
updater template. Do not overwrite it, delete it automatically, commit it, or
delegate writes there. Missing native telemetry does not prohibit recording
events and producing a report.

## Record every invocation

For runs initialized by `.enki/runtime.py`, use the trusted `runtime_path`
returned by init. Its `prepare` records invoke before snapshot and `complete`
audits before recording completion. Each replaces the matching manual
operations below. Pass known `--thread-id`, `--turn-id`, `--model` and
`--effort` to prepare. Leave unavailable fields absent. Requested settings
belong in the invoke summary. Never submit the events twice. Bind the native operation to
the returned invocation ID, retain it on interruption and check the audit
before advancing. Report start, pause, resume, finish and publication remain
Coordinator actions. See [ADR 0007](decisions/0007-coordinator.md).

Use an event file or a structured JSON argument. The following values are
examples; use the actual invocation IDs and canonical task names:

```bash
python3 -B .enki/run_report.py event --run-dir <run-dir> --event-json '{"event_id":"call-1","type":"invoke","invocation_id":"planner-1","role":"planner","agent_path":"/root/plan-task","summary":"Plan the selected milestone"}'
```

Register calls before invoking a role, outside its boundary window. After the
role returns and its boundary audit completes, record the outcome:

```bash
python3 -B .enki/run_report.py event --run-dir <run-dir> --event-json '{"event_id":"done-1","type":"complete","invocation_id":"planner-1","status":"completed","summary":"Plan returned"}'
```

Record every follow-up with a **new invocation ID**, even when reusing an agent
thread. `parent_id` defaults to `coordinator`; set it for a nested call. Supply
native `thread_id`/`turn_id` when exposed by the client; canonical `agent_path`
supports clients that return only a task name. Record findings as safe summary
strings in `complete.findings`. Use real model/effort metadata when available.
Never copy raw reasoning, full prompts, secrets or full tool logs into events.

Journal and report writes MUST happen outside snapshot → role → audit intervals.
They are Coordinator control actions, not permissions granted to role agents.

Journal records use physical line boundaries. Unicode text separators
inside a JSON string are part of the recorded text. In a sealed snapshot
each child row must match the role and parent of its invocation. Row order
alone does not establish a relationship.

## Pause, resume and interrupted work

Before asking for user clarification or acceptance of a generated spec, record
a `pause` event with its reason, then seal with `--status paused` and show the
report. Retain the run directory in the handoff/state so the user's answer
continues this run rather than starting a replacement.

```bash
python3 -B .enki/run_report.py event --run-dir <run-dir> --event-json '{"event_id":"resume-1","type":"resume"}'
```

Resume is allowed only for a paused sealed run and captures a fresh measurement
baseline. Each pause/completion seals a new immutable epoch; earlier epochs are
preserved. If a process was interrupted while running, recover its recorded
events and seal with `--status interrupted`; do not claim a completed milestone.
Abrupt client shutdown cannot emit a final chat message: recover on the next
session. Concurrent writers are unsupported.

## Final action and measurement boundary

After the final verification and boundary audit, finish all work including
state/documentation updates and prepare the user-facing outcome. Then make
report finalization the last operational action:

```bash
python3 -B .enki/run_report.py finish --run-dir <run-dir> --status completed
```

Use `failed`, `paused` or `interrupted` for the actual outcome. `finish` freezes
the selected source boundaries and normalized measurements before rendering.
Measured Coordinator work is completed through this seal; later generation and
publication are excluded. Do not resume engineering/tool work after the seal
under the same completed measurement. Missing or unflushed records remain
explicit coverage gaps. Cached input is part of input; reasoning output is part
of output. Token counters remain measurements; the report's separately labelled
public-rate estimates are not subscription billing or an actual API charge.

Repeated `finish` with the same status and `report --run-dir <run-dir>` render
only the stored snapshot. They never rescan logs or advance measured counters.
Invalid input exits 2 with JSON error; success exits 0 with JSON paths.

## Publish automatically

Include the outcome and the generated interactive report in the final answer.
On Codex hosts supporting inline visualization, use `fragment_path` from the
tool output as the absolute path in the content reference:

```text
visualize{"path":"<absolute fragment_path>"}
```

Also link the full offline HTML (`report_path`) and JSON (`snapshot_path`) using
absolute local Markdown links. On other clients, publish those links directly.
No visualize skill installation is required. Do not start an HTTP server, upload
reports, or install a service just to show them. HTML runs offline with no remote
assets. Details expose only safe summaries and normalized metadata.

The report opens with the run overview: outcome, human-readable time, token
breakdown, shared timeline/call relations, Coordinator shares, a sortable and
filterable invocation table, model/effort, coverage and safe invocation details.
Both offline HTML and the fragment provide this view without remote assets.
Report
generation failure must be disclosed separately from flow outcome; preserve
the journal and show a retry command. Never turn a failed flow into success
because its report rendered, or discard completed work because telemetry failed.

## Overview metrics and estimates

The interface labels uncached input **«Вход без кэша»**: `input_tokens` minus
`cached_input_tokens`. It is not necessarily newly written text. Cached input,
output and reasoning output are shown separately; reasoning remains a subset of
output. Missing values stay unavailable, while partial known subtotals retain
their coverage label. Coordinator shares require complete coverage and a
nonzero denominator.

Full elapsed time is the Coordinator's start-to-end wall interval, including
pauses. Active measurement windows use its separate `duration_ms` counter.
Journal pause-to-resume intervals are shown separately. Child intervals are
clipped to the run's wall bounds and merged before summation, including nested
and parallel calls. Time outside those intervals includes tools, transitions
and pauses; it does not measure Coordinator model-compute time. Each agent's
wall interval and native runtime duration remain separately available in details.
Milliseconds remain in machine-readable data; the interface uses hours, minutes
and seconds.

The estimate control switches between **Codex credits · Standard** and the
**API · Standard speed / Short context** comparison scenario. Rates use exact
model names from the embedded dated catalog, not inferred aliases. Codex credits
are unavailable on other runtimes. Missing counters or unknown rates never
become zero: a known monetary subtotal must be explicitly partial, including
the number of covered invocations. Even complete token/rate coverage produces
an estimate, not proof of an actual debit or subscription-limit consumption.

The current catalog covers GPT-6.3 Astra, GPT-6.2 Sol, GPT-6.1 Terra and GPT-6 Luna.
It also covers GPT-6.2 Astra for existing runs. Rates were verified on
**2026-12-22** against the official
[Codex credit rates](https://learn.chatgpt.com/docs/pricing) and
[API prices](https://developers.openai.com/api/docs/pricing), including the
[GPT-6.2 Astra model page](https://developers.openai.com/api/docs/models/gpt-6.2-astra).
Rates, source URLs,
verification date and assumptions are embedded in `report-view-data`, alongside
derived timing, tokens and estimates. `report-data` retains the sealed snapshot;
the persisted epoch schema and counters are unchanged. Rendering never requests
live prices or imports account/authentication data.

Speed, long-context pricing, cache-write charges and regional modifiers are not
collected. The API number therefore remains an explicitly hypothetical
Standard/Short scenario. Rate changes require an explicit catalog update;
rerendering with a newer generator may update presentation and dated estimates,
while the sealed measurements remain immutable. See technical debt for the
current pricing and browser-validation limits.

## Coverage and scope

Codex collection uses only registered root turns and registered invocation
attempts, verified by lineage, turn membership and source boundaries. Existing
responses at start/resume are excluded. Distinct response records are counted
once; cumulative and mirrored counters are not summed. No unrelated chat usage
is imported. Every nullable measurement has provenance/coverage; a partial
known subtotal is not represented as a complete total.

Claude/OpenCode use real journal timings and events in this release; native
token counters are unavailable until separately verified adapters exist. Local
Codex formats may change. See technical debt for adapter and coverage limits.

## Fix runs

Use `--command fix` for explicit `enki fix` and ordinary requests routed to the
same local-fix workflow. Start before investigation/short planning; no generated
milestone or routine acceptance pause is required. Record actual role invocations
only: Test-writer if needed, Developer if needed, independent Reviewer, and any
authorized Auditor invocation. Coordinator performs final checks; do not invent
Planner/Validator rows. Clarification or a proposed workflow change seals a paused
report. Finish and publish using the same immutable epochs and coverage rules.

## Task records and runs

Task CRUD starts a report with `--command task`; record the management operation
in the final Coordinator outcome alongside report links, and in existing event
summaries only when those events actually occur. The journal has no note event;
do not invent one or create fictitious author invocations. For execution/planning with a task selector, keep the selected flow as
the report command (`fix`, `code`, `full`, `plan` or `iac`). Task history stores the run
reference and flow. Do not change sealed report schemas or import unrelated task
history into measured usage. Persist task/state changes before sealing, outside
all role snapshot/audit intervals; reporting failure is separate from the actual
CRUD/execution outcome.

## Code task runs

Use --command code for the selected saved-task code workflow. Record only real
Test-writer/Developer/Reviewer calls and safe findings, without fabricated
Planner/Architect/Fixer/Validator rows. Coordinator performs final checks. Task
history uses flow code and this report's run ID; matching outcomes and evidence
follow tasks.md. Keep invalid selection distinct from successful implementation,
pause for genuine scope/contract decisions and finish task/state updates before
sealing. The existing event/snapshot schemas and measurement rules are unchanged.

## Compute-profile context

Follow model-selection.md before role dispatch. Preserve requested mode and
resolved profile/model/effort in the short plan, STATE handoff and existing
invocation summary. Keep report model/effort fields grounded in actual host or
telemetry evidence; unconfirmed settings stay unknown. No new event fields,
commands or epoch schema are introduced by the catalogs. Mode changes do not
rewrite sealed measurements; keep an explicit mode through a user-selected
flow switch while starting a separate report for the new command.

## Standalone review runs

Use --command review for code/sec/full subtypes after subtype/mode validation;
invalid review arguments do not start a run. Preserve subtype, source identity
and requested compute mode in existing context/summaries, without new event
fields or epoch schemas. Record only actually dispatched reviewing/validation
roles, never fictitious implementation calls. The consolidated analysis report
and coverage artifacts are linked separately from the shared run telemetry;
Coordinator may store safe review findings/coverage summaries as a derived
review artifact in the run directory outside role snapshot/audit intervals.
Review completeness, findings and test outcomes follow pipeline.md and are
separate from lifecycle status: completed means the entire review finished,
even with findings/failing assertions. Missing required work is INCOMPLETE:
paused for clarification, failed for terminal inability, interrupted on
cancellation. Never seal an incomplete review as completed. No task is marked
done or source modified merely because the analysis finished.
