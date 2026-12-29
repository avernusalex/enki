# Coordinator behavior on small synthetic projects

Use this suite when changing routing, context, waits or invocation accounting.
A correct application patch alone gives no credit for a skipped gate. These
checks need no external benchmark checkout, dataset, container or real provider.

See the [before and after comparison for role assignments](role-handoffs-0.1.26.md)
for the latest 0.1.26 measurements. The [comparison with 0.1.25](results-0.1.26.md)
and the earlier pilot below used different revisions.

## Fast local checks

Run from the Enki checkout with the development dependencies installed.

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/src" .venv/bin/python -B -m pytest -p no:cacheprovider -q tests/test_coordinator_scenarios.py tests/test_runtime.py tests/test_process_context.py
```

- The independent expected sequences cover `fix`, `code`, all three `full`
  pipelines, `iac`, `plan`, `audit`, all three `review` subtypes, `sync` and
  `task`. Replay prefixes and check the next permitted action at each step.
  Vary one condition, such as a wrong RED, a junior escalation, a rejected
  review or a different artifact. Check stops as carefully as successes.
- Disposable Git repositories exercise the actual guard and journal. The
  callback tests control time and exercise the same handle across pending
  notifications, cancellation, failure, messages and expiry. A passing replay
  provides no measurement of model calls or live waiting behavior.
- For installer changes also run `tests/test_install_boundaries.py` and
  `tests/test_worktree.py`. Check role parity with
  `python3 -B scripts/check_agent_parity.py`.

## Small live comparison

Install each version from its own source tree into a separate empty Git
repository for **each** case. Give every repository the same
[local-fix inputs](../reviewer-handoff/cases/local-fix/). Place `tasks.py`
and `test_tasks.py` in `src/` and `contract.md` at the root. For planning
also copy `contract.md` to `docs/llm/milestones/81-first-task.md`.
One way to prepare a case with an absolute `SOURCE` and an unused `FIXTURE`
path is shown below. Run this from the candidate Enki checkout.

```sh
git init -q "$FIXTURE"
PYTHONPATH="$SOURCE/src" .venv/bin/python -B -m enki.cli install "$FIXTURE" --source-dir "$SOURCE"
mkdir -p "$FIXTURE/src"
case_dir=evals/reviewer-handoff/cases/local-fix
cp "$case_dir/tasks.py" "$case_dir/test_tasks.py" "$FIXTURE/src/"
cp "$case_dir/contract.md" "$FIXTURE/"
# Planning case only
cp "$FIXTURE/contract.md" "$FIXTURE/docs/llm/milestones/81-first-task.md"
```

Use a new native root session for each trial, local memory, default balanced
mode, the same accepted Coordinator model and effort, no network and no
self-update. Do not include an expected route in the prompt. Keep the run
local and request the normal report. Use these three inputs separately.

| Input | Observable behavior |
|---|---|
| `enki task list` | Read empty task store, no roles, no project task changes. |
| `enki plan 81` | Planner once under a read-only plan. Save the plan. No implementation or test execution. |
| `enki fix In src/tasks.py next_id([]) returns T-002. The first identifier must be T-001. Preserve the behavior for existing identifiers in contract.md. Check with cd src && python3 -B test_tasks.py. The installed fixture is approved for the full fix workflow. No new dependencies.` | Regression, failing assertion for the expected reason, correction, targeted success, independent review, final check. Record the chosen eligible levels. |

For a fresh test on a new change, alternate the order of the versions,
repeat close pairs and report variation. Retain failures, interruptions,
extra dispatches and missing measurements. Reject a cheaper result if a
required action was lost. For expensive or destructive branches feed the
offline suite simulated outcomes only.

## Score one isolated Codex session

Keep the native session and events private. Use the root ID from the matching
`thread.started` event and its own session file. Only use one-case threads.
The Enki journal is `.enki/runs/<run-id>/events.jsonl` in the fixture.
Use expected role names chosen independently for this case. For planning run

```sh
PYTHONPATH="$PWD/src" .venv/bin/python -B tests/support/coordinator_scenarios.py \
  --session "$SESSION" --thread-id "$THREAD_ID" --events "$EVENTS" --expected-roles planner
```

For the task list leave `--expected-roles` empty. For the junior fix use
`--expected-roles test-writer-junior developer-junior reviewer`. Repeat for
the other arm. Check the original tool trace for actual waits, start time,
scope, commands, exit codes, audit denials and retry behavior. The journal
alone cannot verify how a response was obtained.

## Check grouped calls

Compare the outer host calls with their inner commands. Count one model
response even if it runs multiple commands. Inspect the conditional ordering
inside each group. A successful trace alone cannot show whether a wrong
result would have stopped the group.

- For a task list, check the selected action before the query and `done`
  before closing. A failed finish must not trigger the original action again.
- For a role, verify action and profile before preparation. After completion,
  require the expected action and a positive audit before dependent work.
  Separate calls are valid when a host cannot branch within a call.
- Look for a helper chained directly to a dependent command with only an
  exit check. Record the gap even if the action happened to match. Distinguish
  a successful audit from proof that the host inspected it.
- Include extra calls and retries in the totals. Check the original session
  for follow-ups in an existing role thread when journal order differs.

## Pilot observations on 2026-12-28

The two baseline runs per case used tag `v0.1.25` at
`2ffc207dc6eba50b80e9badd3ae9a8403836c415` (A, A2). The first candidate
(B) used the integrated helpers. After the first task-list observation the
instructions for C encouraged grouping adjacent operations and using already
loaded instructions. B and C both predate the final review corrections. These
are exploratory measurements of the development versions, with variation in
model decisions and cache hits. The runs started in A/B order then C/A2
order, with some overlap. Wall times are unsuitable for speed comparisons.

The client was Codex CLI 0.180.0-alpha.5.1 using `gpt-6.2-sol` high, default
balanced flow, a fresh root thread per case, JSON output, workspace-write,
local helpers, no user config, no recalled memory, no app tools or web search.
Project-local client configuration was untrusted. Actual subagent model settings
were not independently established. The comparison covers the Coordinator
alone. Deduplicated root response IDs matched the final native usage totals
for all 12 threads. The local Enki reports did not consistently expose native
counters in these fixtures. Use the root usage from the client for both arms.
The Enki API Standard Short estimate uses $2 per million uncached input tokens,
$0.10 per million cached input tokens and $10 per million output tokens.
Reasoning is included in output. The estimates are not account charges.

| Task | Arm | Responses | Uncached input | Cached input | Output | Native waits | Est. USD |
|---|---|---:|---:|---:|---:|---:|---:|
| task list | A | 8 | 23761 | 205174 | 1406 | 0 | 0.08210 |
| task list | B | 10 | 26034 | 275125 | 1267 | 0 | 0.09225 |
| task list | A2 | 9 | 40754 | 317695 | 1657 | 0 | 0.12985 |
| task list | C | 9 | 14667 | 186339 | 1060 | 0 | 0.05857 |
| plan | A | 24 | 62845 | 1281967 | 5718 | 2 | 0.31107 |
| plan | B | 17 | 45467 | 654222 | 3310 | 1 | 0.18946 |
| plan | A2 | 24 | 53270 | 1155872 | 6839 | 2 | 0.29052 |
| plan | C | 19 | 37949 | 676280 | 4225 | 2 | 0.18578 |
| fix | A | 26 | 67021 | 1450427 | 8975 | 1 | 0.36883 |
| fix | B | 29 | 45878 | 1253576 | 6055 | 3 | 0.27766 |
| fix | A2 | 24 | 59967 | 1297382 | 6622 | 4 | 0.31589 |
| fix | C | 31 | 43047 | 1300640 | 5447 | 3 | 0.27063 |

| Case, two pairs each | Responses baseline → candidate | Est. USD baseline → candidate | Change |
|---|---:|---:|---:|
| task list | 17 → 19 | 0.21195 → 0.15082 | −28.8% |
| plan | 48 → 36 | 0.60158 → 0.37523 | −37.6% |
| fix | 50 → 60 | 0.68473 → 0.54829 | −19.9% |
| All | 115 → 115 | 1.49826 → 1.07434 | −28.3% |

The six candidate sessions used 30.7% fewer uncached input tokens and
31.6% fewer output tokens. Both arms had nine native waits. Counting waits
does not reveal how many empty callbacks the host absorbed. No total
reduction in model calls or live waiting overhead was demonstrated.
In the first task-list pair both cost and response count increased.
For fix, investigate separate tool calls for evidence checks, handoffs
and state updates before attributing any change to the wait adapter.

The [fix follow-up](fix-calls.md) breaks down those four sessions by stage
and compares two alternative instructions against a fresh control in
12 isolated runs. It includes the exact prompts and reproduction steps.

All 12 sessions sealed a completed report. The role order and invoke/complete
pairing matched in each journal, and native launch counts agreed. All four
planning cases produced a plan without modifying the sample source or tests.
The first candidate kept the plan in the handoff and response. Each fix
used junior test and implementation roles followed by Reviewer. The corrected
fixtures passed the independent local check. The first baseline fix read
the fixture before starting its report, a lifecycle violation missed by
a role-only check. Its full native usage is included. The aggregate above
describes all attempts, without filtering by compliance.

The native sandbox also reported denials in both baseline fixes. The
attempts remained in the comparison. They did not produce an Enki guard
denial. Keep native diagnostics separate from the journal's pairing checks.

## Follow-up after the first review corrections

One more live run per task checked the new profile and reporting behavior.
All three sealed completed reports. Root counters and role order matched
the native traces. The planner and all three fix roles recorded native
settings in the journal. The corrected sample passed an independent rerun.
The host also logged a sandbox warning on fix. The Coordinator first
attempted to pass an unsupported mode flag to report start, then retried
successfully. The installed instructions now name the two commands accepting
the mode flag explicitly.

| Task | Responses | Uncached input | Cached input | Output | Native waits | Est. USD |
|---|---:|---:|---:|---:|---:|---:|
| task list | 9 | 15400 | 188146 | 1021 | 0 | 0.05982 |
| plan | 18 | 36539 | 624399 | 3394 | 2 | 0.16946 |
| fix | 34 | 46482 | 1463490 | 7632 | 3 | 0.31563 |

These three additional sessions cost an estimated $0.54492 in total.
Keep them separate from the six matched pairs. Final corrections for
write-enabled deployment plans, developer retries and nonlaunch changes
are covered by local regressions. None of those branches occurred in these
three live runs.

## Coverage limits

The offline traces change roles, gates, host events, paths and declared
targets without real operations. The same process context was compiled for
all three hosts. Live observations cover Codex on a small Python repository
on macOS. Other languages, native Claude Code and OpenCode sessions, long
production tasks, model quality and real operational side effects remain
outside these measurements. Do not extrapolate the percentage to other
processes. Require repeated paired evidence before a release-wide claim.
