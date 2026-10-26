# Command run reporting

Reporting is a shared Coordinator lifecycle for **all registered chat flows**:
`full`, `plan`, `iac`, `audit`, and `sync`. Terminal installer commands are not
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
of output. Token counters are not subscription billing or dollar estimates.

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

The report includes timeline/call relations, a sortable/filterable invocation
table, model/effort, duration, tokens, coverage and expandable details. Report
generation failure must be disclosed separately from flow outcome; preserve
the journal and show a retry command. Never turn a failed flow into success
because its report rendered, or discard completed work because telemetry failed.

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
