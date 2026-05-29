# Agent Pipeline Flow

Reusable multi-agent workflow copied from `worldsim` and generalized here as
the canonical Enki-managed version.

## Contents

- `templates/AGENTS.md` — project-level coordinator rules.
- `templates/CLAUDE.md` — compatibility pointer for Claude Code.
- `templates/docs/llm/pipeline.md` — milestone pipeline and role choreography.
- `templates/docs/llm/boundaries.md` — write/read scopes by role.
- `templates/docs/llm/STATE.md` — Coordinator handoff state.
- `templates/docs/llm/milestones/00-template.md` — milestone spec shape.
- `templates/docs/llm/decisions/0000-template.md` — ADR shape.
- `templates/docs/llm/tech-debt.md` — technical debt ledger.
- `templates/.claude/agents/*.md` — Claude Code subagents.
- `templates/.opencode/agents/*.md` — OpenCode subagents.
- `templates/.codex/agents/*.toml` — Codex CLI subagents.
- `templates/.codex/config.toml` — Codex permission profiles.

## Update Contract

Role prompt bodies must stay in parity across the three tool formats:

- `.claude/agents/<name>.md`
- `.opencode/agents/<name>.md`
- `.codex/agents/<name>.toml`

If a role changes, update all three files in the same Enki change, then run the
sync script for each target repository.

Run this before syncing:

```bash
python3 scripts/check_agent_parity.py
```

The installed repository receives `.enki/sync_agent_flow.py` and
`.enki/flow.lock`. New Coordinator sessions should run the updater first so the
local repo picks up newer Enki role and pipeline changes from GitHub.

The installer records the copied flow paths in the target repository's local
`.git/info/exclude`, including `.enki/`, so Enki's working files stay local to
that project unless the project explicitly chooses to track them.
