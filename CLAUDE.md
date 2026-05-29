# Claude Code

All project rules live in [`AGENTS.md`](./AGENTS.md). This file exists for
tools that look specifically for `CLAUDE.md`.

Bootstrap a new session by reading:

1. Run `enki update .` to update Enki-managed files. If the system command is
   unavailable, run `python3 .enki/sync_agent_flow.py .`.
2. Re-read [`AGENTS.md`](./AGENTS.md), because it may have changed.
3. Read [`docs/llm/STATE.md`](./docs/llm/STATE.md), if it exists.

Most important rule: do not invent facts. Ambiguous requirements, unknown APIs,
and unclear repository state are clarification questions, not guesses.
