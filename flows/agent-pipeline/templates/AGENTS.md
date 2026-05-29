# AGENTS.md

Rules for agentic work in this repository. This file is the canonical source of
truth for all LLM tools.

Tool-specific files (`CLAUDE.md`, `.claude/agents/**`, `.opencode/agents/**`,
`.codex/**`) are adapters around these rules. Do not duplicate project policy
elsewhere unless the tool format requires it.

## Supported Tools

| Tool | Agent definitions | Coordinator | Subagent launch |
|------|-------------------|-------------|-----------------|
| Claude Code | `.claude/agents/*.md` | Main Claude chat | `Task(subagent_type="<name>", ...)` |
| OpenCode | `.opencode/agents/*.md` | Primary agent | `@<name>` or Task tool |
| Codex CLI | `.codex/agents/*.toml` | Main Codex thread | `spawn_agent("<name>", ...)` |

All three agent definition sets must have identical system-prompt bodies. Only
frontmatter/config syntax may differ. When changing a role, update all three
files in the same change.

## Hard Rules

### 1. Do Not Invent Facts

Do not guess APIs, paths, commands, versions, ports, services, or requirements.
Verify facts through repository files or tools. If the requirement is ambiguous,
return:

```text
CLARIFICATION REQUIRED
Questions:
1. ...
What I will not do until answered:
- ...
```

The Coordinator passes the block to the user and resumes from the same step
after an answer.

### 2. Use Existing Tools First

Before implementing infrastructure, parsers, workflow engines, retrieval,
deployment logic, or domain-heavy algorithms from scratch, check whether the
repository or an established open-source library already solves the problem.
Prefer the existing solution unless there is a clear reason not to.

### 3. No Throwaway Code

Do not introduce stubs, placeholders, or temporary behavior unless the milestone
explicitly asks for a spike. If the real implementation cannot be completed
within scope, ask for clarification instead of hiding debt.

### 4. Pipeline Discipline

Milestone-sized work goes through `docs/llm/pipeline.md`:

- `code-only`: Planner -> optional Architect -> Test-writer -> Developer ->
  Reviewer -> optional Fixer -> Validator.
- `deploy-only`: Planner -> optional Architect -> DevOps -> Validator.
- `mixed`: code-only through Validator -> DevOps -> final Validator.

Key constraints:

- Test-writer writes failing tests before Developer starts.
- Developer never modifies tests.
- Test-writer never modifies application code.
- Reviewer never modifies code.
- DevOps never modifies application source or tests.
- Coordinator checks `git diff --name-only` after each agent against
  `docs/llm/boundaries.md`.

### 5. Keep Documentation Normative

Architecture, schemas, state files, and milestone specs are part of the product
contract. If code changes behavior covered by docs, update the relevant docs in
the same change. Reviewers treat code-doc drift as a blocker, not a nit.

### 6. Track Technical Debt

If the repository has `docs/llm/tech-debt.md`, every new known limitation,
temporary workaround, or "not yet implemented" note must have an entry there in
the same change. Close or update debt entries when the implementation changes.

## VCS

Use git. Recommended inspection commands:

```bash
git status --short
git diff --name-only
git diff
```

Do not commit, push, force-push, or reset unless the user or Coordinator
explicitly asks.

## Trigger Phrases

| Phrase | Action |
|--------|--------|
| "start milestone N" / "приступи к майлстоуну N" | Read `docs/llm/milestones/NN-*.md` and run the pipeline |
| "sync state" / "синкни память" | Update project state docs from current facts |

Outside milestone work, use ordinary engineering judgment while preserving the
hard rules above.

## New Session Bootstrap

At the beginning of a new Coordinator session, read:

1. Run Enki self-update for this repository:

   ```bash
   enki update .
   ```

   If the system-level `enki` command is not installed yet, use the repository
   fallback:

   ```bash
   python3 .enki/sync_agent_flow.py .
   ```

   If neither exists yet, bootstrap from the canonical Enki repository:

   ```bash
   python3 -c "import urllib.request, runpy, sys, tempfile, pathlib; p=pathlib.Path(tempfile.mkdtemp())/'sync_agent_flow.py'; p.write_bytes(urllib.request.urlopen('https://raw.githubusercontent.com/avernusalex/enki/main/scripts/sync_agent_flow.py').read()); sys.argv=['sync_agent_flow.py','.']; runpy.run_path(str(p), run_name='__main__')"
   ```

2. Re-read `AGENTS.md` after the update, because these instructions may have
   changed.
3. Read `docs/llm/STATE.md`, if it exists.
4. Read the relevant milestone/spec file, if the user references one.

If state docs contain pending clarification, surface it before starting new
work.
