# Level selection

This Enki-managed file is the authoritative junior/senior assignment policy.
Planner evaluates eligibility in milestone chains; Coordinator evaluates it
directly for `fix`/`code` and validates and dispatches the plan.
Executors do not select their own compute profile or repeat the eligibility checklist.
Coordinator resolves mode/model/effort separately under model-selection.md; a mode
never selects junior instead of senior or changes either level's restrictions.
Role write permissions remain defined by `boundaries.md` and project ownership.

## Responsibilities

1. Planner (Coordinator for `fix`/`code`) selects Developer and Test-writer levels using the criteria below,
   records each selection and a concrete justification in the approved plan.
   Senior is the default; uncertainty or a failed criterion selects senior.
2. Coordinator validates the selections against the actual spec, plan and role
   limits before dispatch. Re-evaluate only after a plan revision or newly
   discovered facts that change its contract, not on every executor action.
3. Executors use the assigned level and exact approved scope. They check actual
   contract consistency and permissions, not task complexity or estimated LOC.
   They never expand their own scope or reclassify paths.
4. A missing/contradictory contract or invalid ownership/plan requires
   `CLARIFICATION REQUIRED`. A newly required operation outside the executor's
   authorized files or role limits, or a failed permitted junior attempt,
   requires the existing `ESCALATE TO SENIOR <ROLE>` signal. Coordinator routes
   that evidence and approves any revised plan before the next writer acts.

## Developer junior eligibility

Planner/Coordinator require all of the following for the planned task:
- The plan touches at most 2 files.
- The total expected diff is at most ~30 lines of code.
- No new dependency is introduced (no manifest or lockfile edits).
- No new module, class, public function, or public type is introduced.
- No public API, return shape, or error contract changes.
- Follow an existing implementation pattern in the authorized file or its immediate neighbors.
- No concurrency, async, retry, locking, or shared-state logic is added.
- No security-sensitive surface is touched (auth, crypto, secrets, sanitization, deserialization of untrusted input, file/network ingress).

## Test-writer junior eligibility

Planner/Coordinator require all of the following for every acceptance criterion:
- The unit under test is a pure function or method with no I/O (no database, no network, no filesystem, no subprocess).
- The test is a happy path returning a value, or a simple expected-exception path (assert that a specific error/condition is raised for a specific bad input).
- Follow an existing test pattern in the authorized file or its immediate neighbors.
- At most 2 test files are touched.
- No new or changed shared test setup of any kind — no new reusable fixtures, bootstrap, base test classes, or shared helpers, in whatever form the project uses. You only add tests to the files the approved plan names.
- No test doubles — no mocks, no fakes, no stubs, no patching of any collaborator.
- No async, no concurrency, no time-dependent assertions, no clock control.
- No new test dependency (no manifest or lockfile edits, no new import that is not already used in the touched file).
- No new test directory.
- Variant tables over plain literals (the project's table/parameterized form fed only constant values) are allowed; anything that needs its own setup, doubles, or shared state is not.

Choose one Test-writer level for the milestone or local task, not a level per criterion.
In `fix`/`code`, record a Test-writer level only when that role is needed.
These existing thresholds are unchanged in 0.1.14; calibration is tracked in
TD-011. An estimate changing during implementation does not itself authorize
new work or require the executor to rerun this classification.

## Execution safeguards retained

- Developer-Junior writes only authorized application source; never tests,
  test support, manifests, dependencies, documentation or agent configuration.
  New modules/classes/public interfaces, concurrency/retry/shared-state logic
  and security-sensitive changes remain outside this role's limits.
- Test-writer-Junior writes only authorized application tests following existing
  patterns; no new/changed shared setup, test doubles, integration, async,
  concurrency, clock control, dependency/import expansion or new test directory.
  Constant-only parameterized variants remain permitted.
- Preserve the existing single attempt per Developer task and per Test-writer
  acceptance criterion. Junior never extends scope; Coordinator routes failed
  attempts to senior. Escalation does not consume a Reviewer round.

Changing model capability thresholds is separate from granting file-category
permissions. Neither this policy nor a plan broadens immutable role ceilings.
