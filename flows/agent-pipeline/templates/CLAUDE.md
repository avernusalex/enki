# Claude Code

All project rules live in [`AGENTS.md`](./AGENTS.md). This file exists for
tools that look specifically for `CLAUDE.md`.

Bootstrap a new session by reading:

1. Run the prepared-worktree check in [New Session Bootstrap](./AGENTS.md#new-session-bootstrap). If it passes, begin at step 2. Otherwise, in the Enki source checkout (`src/enki/cli.py` and `flows/agent-pipeline/templates/AGENTS.md` exist), run `enki update . --source-dir .`, or `python3 scripts/sync_agent_flow.py . --source-dir .` if the system command is absent. Otherwise run `enki update .`, falling back to `python3 .enki/sync_agent_flow.py .`.
2. Read the current [`AGENTS.md`](./AGENTS.md) in this checkout.
3. Read handoff state through the memory mode selected in `AGENTS.md`.

Most important rule: do not invent facts. Ambiguous requirements, unknown APIs,
and unclear repository state are clarification questions, not guesses.
