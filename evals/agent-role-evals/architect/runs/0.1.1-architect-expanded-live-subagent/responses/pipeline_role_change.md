ADR: docs/llm/decisions/0001-broaden-architect-role.md

Summary: Decision: choose to broaden Architect so it may handle Planner escalations, Coordinator-directed design reviews, and explicit user-directed architecture decisions. This fits the role’s purpose for durable cross-boundary decisions while keeping actual template edits with the Coordinator/requesting caller.

Key assumptions:
- Repository evidence: `AGENTS.md` requires tool-specific agent prompts to stay in parity; `docs/llm/pipeline.md` currently describes Architect as Planner-escalation-only; `docs/llm/boundaries.md` limits Architect writes to `docs/llm/decisions/**`.
- Assumption: this is a durable role-contract change, not a one-off invocation exception.

Decision quality bar:
- Correctness: resolves the gap where Coordinator/user architecture questions currently bypass the designated role.
- Blast radius: medium; affects pipeline docs, role descriptions, and downstream agent expectations.
- Reversibility: high; revert the contract and templates if it causes role confusion.
- Maintainability: improves ownership by routing architecture decisions through one role.
- Testing: validate prompt parity and update evals for Planner, Coordinator, and Architect invocation cases.

Downstream constraints:
- Coordinator: apply the actual role/template edits across `.claude`, `.opencode`, `.codex`, plus `AGENTS.md`/`docs/llm/pipeline.md` if needed; Architect only records decision and constraints.
- Planner: continue escalating heavy design questions, but no longer be the only entry point.
- Reviewer: verify parity across all agent definitions and that no template drift was introduced.
- Test-writer/Validator: add or run eval coverage for Coordinator/user-directed Architect invocation.
