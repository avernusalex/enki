# Agent Pipeline Flow

Reusable multi-agent workflow copied from `worldsim` and generalized here as
the canonical Enki-managed version.

## Contents

- `templates/AGENTS.md` — project-level coordinator rules.
- `templates/CLAUDE.md` — compatibility pointer for Claude Code.
- `templates/docs/llm/files.md` — canonical map of every `docs/llm/**` file:
  path, update mode, purpose, and the authority for each concern. See that
  file for the full documentation inventory instead of duplicating it here.
- `templates/.claude/agents/*.md` — Claude Code subagents.
- `templates/.opencode/agents/*.md` — OpenCode subagents.
- `templates/.codex/agents/*.toml` — Codex CLI subagents.
- `templates/.codex/config.toml` — supported Codex agent settings; host containment is inherited, not a semantic directory sandbox.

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

Install development dependencies with `uv sync --dev` first. The checker
validates the registry inventory, adapter metadata and prompt-body parity.

```bash
uv run --dev python scripts/check_agent_parity.py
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

When adding new versioned project-owned templates:

- Add `Template-Version: N`.
- Do not add a status field for whether the user has filled it.
- Place the file under a project-owned template directory or register the path
  in the updater's project-owned template list.
- Keep user data in the installed project path and fresh Enki templates in the
  `.enki/reference/<flow>/` structure.

There is a separate, lighter **seed-file** class for per-project living state
that has no upstream template evolution to merge — currently
`templates/docs/llm/STATE.md`, `templates/docs/llm/tech-debt.md`, and
`templates/docs/llm/ownership.toml`, registered
in the updater's `SEED_TEMPLATE_FILES`. A seed file is created only when absent
and then never overwritten regardless of content; it carries no
`Template-Version` and uses no `.enki/reference/**` machinery. Deleting one
re-creates it from the template on the next update. Use a seed file (not a
versioned project-owned template) when the content is living project state, not
an evolving Enki template.

## Semantic ownership and guard distribution

`templates/docs/llm/ownership.toml` is project-owned living configuration, using
the same create-once seed mechanism as STATE and technical debt. It declares
semantic categories/domains rather than required directory names. Colocated
Go/TypeScript tests, ordinary-language helpers and separate suites retain their
own test/test-support ownership. A plan cannot override a role's category ceiling.

`src/enki/boundaries.py` is the single executable checker source. Both updaters
install its bytes at `.enki/boundary_guard.py`; no copied implementation is
maintained in templates. The installed standalone Python tool provides check,
snapshot and audit without a system Enki package. Read the normative contract in
`templates/docs/llm/boundaries.md` and ADR 0001 before changing the schema or gates.
Semantic guard matching is component-based, root-anchored and unordered;
unknown/conflicting classifications deny. It is not a vendor permission matcher.

Before/after snapshots include index, worktree and untracked/ignored files;
Coordinator must serialize writers, keep trusted controls outside the checkout,
and preserve preexisting changes. Native adapter containment remains separate.
