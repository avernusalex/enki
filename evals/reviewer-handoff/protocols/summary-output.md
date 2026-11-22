## Output to Coordinator

Return the verdict, chain marker and round. Apply the full relevant quality
bar during review and summarize the evidence that determines the outcome.

- `APPROVE`. State briefly why the change meets its contract. Include any
  outstanding nonblocking findings or material limits on verification.
- `NEEDS_FIXES`. Give each actionable finding an ID, severity, exact source
  location, evidence, impact and required correction. Identify test findings
  for Coordinator to route to the test author. Include material evidence gaps.
- `CLARIFICATION REQUIRED`. Name the conflicting or missing facts, cite their
  evidence, and state the decision Coordinator needs before review can proceed.

On re-review, report each previous finding by ID and status. Attach verification
needed for closure to the corresponding finding. On a deployment diff, use
the DevOps quality bar and report applicable artifact identity, approval,
rollback or verification issues as findings or gaps.
