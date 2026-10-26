# Milestone 03 — Automatic command run reports

## Type

`code-only`

## Version

`0.1.13`

## Goal

Every registered Enki chat command ends with a local interactive report of its
actual calls, durations and available token usage. Reporting and publication
are outside the sealed measurement window. No commit, push or release.

## Acceptance Criteria

- AC-1. Current Enki metadata/docs show 0.1.13; historical records are preserved.
- AC-2. All registered chat commands full, plan, iac, audit, sync start or resume
  one identified run and produce a final interactive report on success, failure
  or pause.
- AC-3. Reports expose role/attempt relations, model/effort, durations,
  input/cached/output tokens and safe drill-down details. Unknown values are
  explicitly unavailable.
- AC-4. Codex root/child records are correlated to this run only. Usage is not
  double-counted; cache and reasoning remain subsets.
- AC-5. Measurement is sealed before rendering/publication; measured Coordinator
  work is completed through that boundary. Rendering never advances counters.
- AC-6. A persistent journal supports paused/resumed and interrupted runs.
  Missing logs and unsupported adapters produce honest coverage gaps.
- AC-7. Both installers ship the standalone stdlib runtime and offline report;
  Coordinator automatically invokes it and publishes the report without extra
  user commands or a visualization skill dependency.
- AC-8. New regression tests and existing tests, role parity and file-map checks
  pass. Relevant documentation and technical debt are updated.

## Plan

- Senior Test-writer owns `tests/test_run_report.py` and reporting installation
  regressions in `tests/test_install_boundaries.py` (tests/application).
- Senior Developer owns `src/enki/run_report.py`, `src/enki/cli.py`,
  `scripts/sync_agent_flow.py`, `src/enki/__init__.py`
  (application_source/application), `pyproject.toml` and `uv.lock`
  (manifests_build/application).
- Architect owns `docs/llm/decisions/0002-command-run-reporting.md`; approved
  CLI, schemas, measurement and privacy contract live there.
- Coordinator owns normative templates/mirrors, classification, release notes,
  README, state and debt. No pipeline role gains agent-configuration writes.
- Reviewer judges the attributed implementation plus Coordinator documentation;
  Validator runs the full suite and static checks.

### Test-writer level

senior — filesystem/subprocess fixtures, persistence and temporal boundaries.

### Developer level

senior — new runtime module, collection, lifecycle and safe interactive output.

## Constraints

- Existing Python 3.11 baseline; no new runtime dependencies or hosted service.
- First native token adapter is Codex. Other hosts receive functional journal
  reports with unavailable token coverage, never invented estimates.
- Keep existing role/model assignments and all historical version records.
- Serialize writers and guard each invocation. Reporting artifacts are written
  by Coordinator only outside snapshot-to-audit windows.

## Validation

- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B -m pytest -q -p no:cacheprovider`
- `python3 -B scripts/check_agent_parity.py`
- `python3 -B scripts/check_files_map.py`
- `git diff --check`
