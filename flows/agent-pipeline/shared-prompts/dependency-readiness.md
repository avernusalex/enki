### Dependency readiness

Before writing/running tests, check the required test dependencies and setup.
For a missing dependency, give Coordinator its concrete name, required version,
purpose and readiness command; use Test-dependency preparation in `docs/llm/pipeline.md`.
Do not edit manifests/dependencies yourself. If the request is already approved
and fully specified, Coordinator routes preparation without a new requirements
clarification; unknown facts or unapproved scope still require `CLARIFICATION REQUIRED`.
Resume the same task after preparation, complete all assigned criteria and verify
correct red; a dependency/setup failure is not valid red. This does not replace
whole-task preflight or permit a partial-completion handoff.
