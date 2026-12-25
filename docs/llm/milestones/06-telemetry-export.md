# Milestone 06 — Export project telemetry

## Type

`code-only`

## Version

`0.1.25`

## Goal

Allow local analysis of existing Enki projects without starting agents or
sending data to a service. The user confirmed the criteria and full workflow.

## Acceptance Criteria

- [x] AC-1. The terminal command `enki telemetry export <project> --output <file.jsonl>`
  reads existing local Enki run records without changing them. Export each
  sealed run once using its latest cumulative epoch.
- [x] AC-2. Expose workflow, role sequence, timing, tokens, cost estimates and
  coverage gaps. Preserve missing data and identify incomplete or skipped runs.
- [x] AC-3. Exclude free text, raw IDs, paths and source content. Avoid network
  and project code execution. Protect existing outputs.
- [x] AC-4. Document usage and verify with synthetic cases and copies of
  historical measurements. No live benchmarks.

## Scope

Terminal CLI, local export logic, tests and usage documentation. No new chat
flow, agent runtime, adapter changes or experimental orchestration policies.

## Validation

Use repository tests, offline CLI checks and documentation review.

## Plan

Use the default balanced code-only pipeline. The Planner escalated the
privacy and public JSONL contract to the Architect. Follow the
[approved ADR](../decisions/0006-telemetry-export.md). Keep the existing
snapshot version and pricing helpers. The Coordinator owns README.md,
this milestone, the project handoff and debt record.

### Test-writer level

Senior. CLI integration, filesystem and synthetic journal fixtures require
`tests/test_telemetry.py` (tests, application). Confirm red for the missing
command before implementing the behavior.

### Developer level

Senior. Register the terminal command in `src/enki/cli.py` and implement
allowlisted output and safe publication in `src/enki/telemetry.py`
(application_source, application). The public interface, new module and file
handling require senior ownership. Run telemetry, run-report and packaging
tests, then obtain independent review.

### Final checks

Validate the full repository pytest suite, parity and files-map scripts,
whitespace, offline wheel CLI help and two copied collections. Compare source
hashes, run counts, token counters, estimates, durations and omitted identifiers.
No lint or type checker is configured. No live benchmarks.
