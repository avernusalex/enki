ADR: docs/llm/decisions/0001-architect-invocation-scope.md

Summary: Choose and recommend broadening Architect from a Planner-only escalation role into the chosen decision owner for substantial architecture questions requested by Coordinator, another agent, or the user. This reduces ambiguity around pipeline and role changes while preserving the rule that the orchestrating caller applies actual template edits.

Key assumptions:
- Repository evidence: the current agent templates and pipeline docs define Architect as an ADR/design role, not an implementation role.
- Assumption: Enki will continue to use an orchestrating caller, usually Coordinator/main thread, as the only actor allowed to modify role templates after an architectural decision.
- Assumption: role and pipeline changes are rare enough that the extra ADR/design note discipline is worth the process cost.

Downstream constraints:
- Coordinator or another orchestrating caller must invoke Architect for substantial pipeline, role, boundary, or agent-contract changes.
- Architect records the decision, evidence, assumptions, and constraints; the caller applies or delegates the actual file edits.
- Reviewer should verify that role descriptions and tool-specific agent files remain in parity.
- The ADR should include evidence from current templates, the chosen invocation policy, rejected Planner-only framing, and a revisit trigger if the process becomes too heavy.

Rejected alternatives:
- Keep Architect Planner-only. This is simpler but leaves Coordinator/user-directed architecture work without a clear role owner.
- Let Architect directly edit role templates. This weakens scope discipline and mixes decision ownership with implementation.

Decision quality notes:
- Blast radius is limited to agent orchestration and templates.
- Reversibility is high because the role description can be narrowed in a later release.
- Maintainability improves because future callers have one clear architecture decision role.
- Testing should include parity checks and a role eval case for Coordinator-directed architecture decisions.
