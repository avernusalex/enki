# Reviewer protocol: project

Use for standalone development review under execution marker `review` with
subtype `code` or `full`. Require the source identity (Git revision plus relevant
dirty and untracked content), first-party module/language inventory, justified
exclusions, project conventions and agreed scope. Use the empty-write
snapshot/audit context. An implementation diff, milestone plan, saved task
and passing test results are unnecessary for this protocol.

Analyze the entire supplied first-party inventory. Follow cross-module call
paths, public and internal contracts, data transformations and failure paths.
Evaluate correctness, language idioms, documented practices, abstractions,
coupling, maintainability, error handling, concurrency, resource lifetime,
dependency and API usage, and test adequacy. Verify uncertain external API
or practice claims against primary documentation. General security observations
can be reported here. The dedicated Security Reviewer owns deep security
analysis in `review full`.

Use `CLARIFICATION REQUIRED` when essential facts need an answer before the
review can proceed. When analysis can proceed with a coverage gap, report
the available analysis and name the gap. Mark unavailable files, unseen
paths and context or size limitations as `NOT_VERIFIED` with reasons.

## Output to Coordinator

- State the source identity, included scope and justified exclusions.
- Return a coverage table for required areas. Use `VERIFIED` for areas analyzed,
  `NOT_APPLICABLE` for justified exclusions, and `NOT_VERIFIED` for evidence or
  access gaps. `VERIFIED` records analysis coverage.
- Give findings with location, severity, evidence, impact and recommendation.
  Label hypotheses and recommendations separately from confirmed findings.
- State missing facts and next actions. Return `COMPLETE` only when every
  required area was analyzed or justified as not applicable. Return
  `INCOMPLETE` when any required area remains unverified, including when
  some findings are confirmed. Report completeness and findings independently.

Return the coverage report to Coordinator. Its completeness status applies
to the review scope. Release approval and implementation correction rounds
are outside the project-review protocol.
