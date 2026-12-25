# ADR 0006 — Local telemetry export

## Date

2026-12-25

## Context

[Milestone 06](../milestones/06-telemetry-export.md) requires offline analysis
of existing projects. An export must preserve gaps and exclude identifying text.

## Alternatives

1. Enki CLI maintainers project validated snapshots into versioned JSONL.
   This adds field selection and compatibility tests while reusing accounting.
2. Enki reporting maintainers could redact whole reports. Each new report field
   would need review to prevent accidental disclosure.
3. Runtime adapter maintainers could rescan sessions. Supporting each host's
   log revisions would expand access and risk changing sealed measurements.

## Evidence

| Claim | Evidence level | Source / verification |
|---|---|---|
| Resuming carries earlier rows and coordinator totals forward. | Repository | `src/enki/run_report.py`, finish branch for epoch > 1 |
| Snapshots contain text, identities and source metadata. | Repository | `run_report.validate_snapshot`, ADR 0002 |
| Local validation, aggregation, pricing and exclusive publication already exist. | Repository | `run_report.load`, `validate_snapshot`, `aggregate`, `report_tokens`, `report_estimates`, `exclusive_json` |
| Input directories are stable during export and the destination supports exclusive linking. | Assumption | Use local copies and test refusal on publication failure. |

## Decision Quality Bar

| Criterion | Evaluation |
|---|---|
| Correctness | One cumulative record per run, with reconciled counters. |
| Existing system fit | Reuse the terminal CLI and standard library reporting helpers. |
| Blast radius | One selected project and one new local file. |
| Reversibility | Removing the command leaves all journals intact. |
| Migration path | Version the projection independently of the stored schema. |
| Operational risk | Isolate invalid records and refuse unsafe publication. |
| Observability | Numeric summary and exit code expose incomplete exports. |
| Security/privacy | Allowlist values and fields. Metrics can still reveal activity patterns. |
| Performance/cost | Read selected epochs locally. Retaining projections for deduplication costs memory proportional to retained rows. |
| Maintainability | Keep schema selection in one CLI module. |
| Change and support cost | Option 1 confines compatibility work to the export contract. Options 2 and 3 couple it to evolving text or host formats. |
| Testing strategy | Synthetic secrets, partial coverage, duplicate epochs, collisions and copied historical journals. |

## Decision

Choose option 1. `enki telemetry export <project> --output <file.jsonl>`
reads only immediate run directories under the project's `.enki/runs`.
Skip running directories. Validate each state and its named sealed snapshot,
including matching status, token totals and coverage. Group by internal run ID.
Keep the highest valid epoch, collapse identical copies and omit the run as
invalid if the highest snapshots conflict. Never sum epochs.

Each UTF-8 line has `schema_version` 1, `project` 1, a one-based `run` ordinal,
`epoch`, `flow`, `runtime`, `status`, coordinator `duration_ms`, `tokens`,
`coverage` and ordered `invocations`. Run duration sums active coordinator measurement
windows and excludes gaps between epochs. Each invocation exposes zero-based
`index`, nullable parent index `parent`, `role`, `model`, `effort`, `status`,
`duration_ms`, `coverage`, `tokens`, `finding_count` and numeric or null
`estimates` for `api_standard_short_usd` and `codex_standard_credits`.
Use only fixed enum values and validated numeric fields. Unknown roles become
`other`, unknown model and effort become null. Keep unavailable data null.
Exclude absolute timestamps, paths, source IDs, findings, reasons and free text
from data and diagnostics. No network, session scans or project execution.

Reject symlink traversal and output inside the input collection. Stage a
private file beside the destination and publish exclusively as in
`exclusive_json`. Never replace an existing file. Report counts for
`exported`, `running`, `duplicate`, `invalid` and coverage. Return 0 when
at least one record was published and none was invalid. Otherwise return 2.
Publish valid subsets on record errors and leave no empty export.

## Consequences

An analyst can compare runs without raw journals. Ordinals are local to the
export. Missing usage and rates remain gaps. Review metrics before sharing.

## Revisit Trigger

Revisit when stable cross-export identities, larger archives or destinations
without exclusive link support become requirements.
