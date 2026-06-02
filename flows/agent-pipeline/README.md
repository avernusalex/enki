# Agent Pipeline Flow

Reusable multi-agent workflow copied from `worldsim` and generalized here as
the canonical Enki-managed version.

## Contents

- `templates/AGENTS.md` — project-level coordinator rules.
- `templates/CLAUDE.md` — compatibility pointer for Claude Code.
- `templates/docs/llm/pipeline.md` — milestone pipeline and role choreography.
- `templates/docs/llm/boundaries.md` — write/read scopes by role.
- `templates/docs/llm/STATE.md` — Coordinator handoff state.
- `templates/docs/llm/audit/*.md` — empty fill-in templates for repository
  evidence: product, codebase, architecture, code health, quality,
  dependencies, security, operations, documentation, risks, and questions.
- `templates/docs/llm/ops/*.md` — empty fill-in templates for build,
  deployment, runtime, secret, rollback, and verification rules.
- `templates/docs/llm/milestones/00-template.md` — milestone spec shape.
- `templates/docs/llm/decisions/0000-template.md` — ADR shape.
- `templates/docs/llm/tech-debt.md` — technical debt ledger.
- `templates/.claude/agents/*.md` — Claude Code subagents.
- `templates/.opencode/agents/*.md` — OpenCode subagents.
- `templates/.codex/agents/*.toml` — Codex CLI subagents.
- `templates/.codex/config.toml` — Codex permission profiles.

The Auditor role owns the audit/update workflow for `docs/llm/audit/**` and
uses the evidence routing table in `docs/llm/audit/README.md` before writing
facts. DevOps consumes `docs/llm/ops/**` rules for runtime work but does not
edit them.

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

`templates/docs/llm/audit/**` and `templates/docs/llm/ops/**` are versioned
seed-only project templates. Updates create missing files, but skip existing
project-owned files when they differ from the Enki template so audited project
context, rules, and user answers are preserved. If a new `Template-Version` is
available, the updater writes it to `.enki/reference/<flow>/<path>` and the
Coordinator must ask the user whether and how to merge it. Pending references
are tracked in `.enki/reference/<flow>/.manifest.json`, so a manual update
before a Coordinator session still leaves the decision pending. After the user
decides to merge, skip, or keep the local file, Coordinator acknowledges the
reference with `enki references acknowledge . <path>` or the fallback
`python3 .enki/sync_agent_flow.py . --ack-reference <path>`. Acknowledged
unchanged references do not prompt again. A later Enki template change rewrites
the reference and makes it pending again.

When adding new seed-only templates:

- Add `Template-Version: N`.
- Do not add a status field for whether the user has filled it.
- Place the file under a project-owned template directory or register the path
  in the updater's project-owned template list.
- Keep user data in the installed project path and fresh Enki templates in the
  `.enki/reference/<flow>/` structure.
