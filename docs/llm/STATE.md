# Agentic State

This file is the Coordinator handoff log. Keep it factual and short.

## Current Status

- Current development version: `0.1.12` (not published by this session).
- Active task: none; semantic role boundaries implemented and Reviewer/Validator approved for 0.1.12.
- Pending clarification: optional local merge decision for docs/llm/ops/iac.md template 1 -> 2. Upstream template is updated; local project-owned file preserved, reference pending.
- Last completed verification: pytest 235/235; role parity 13/13 canonical and installed; files-map 34/34; Python AST 8 files, TOML 31 files and YAML frontmatter 52 files parse; diff check passes. Auditor, regression Test-writer, Reviewer and Validator invocation deltas passed the common guard; Validator final audit had no changes. Native per-role semantic sandbox is not provided or claimed.

## Next Step

Await the local IaC template merge decision or the next requested change. Dynamic model/reasoning selection remains deferred (TD-007). No commit, push or publication performed.

## Known Issues

- See `docs/llm/tech-debt.md` for tracked limitations. Live provider/account validation is not performed (TD-008).

## Session Log

| Date | Note |
|------|------|
| 2026-10-19 | Bumped current development version to 0.1.12 in package metadata, exported version, lockfile, README, pipeline and changelog. Historical 0.1.11 entries preserved; no publication or global CLI reinstall. |
| 2026-10-19 | Implemented project-owned semantic ownership, exact invocation plans and standalone preflight/delta guard. Removed obsolete directory permission profiles; synchronized all three adapter sets. TDD plus architecture review, Reviewer approved after nested manifest/docs seed correction, Validator PASS 235 tests. Known observation/trust/inventory limitations recorded in TD-009. |
| 2026-10-19 | Applied fixed Codex Astra/Sol/Luna and Claude Opus/Sonnet/Haiku 5.5 model/effort assignments across all 39 template role files and installed mirrors. Updated pipeline model table and OpenCode adaptive thinking settings; dynamic selection deferred. |
| 2026-10-19 | Aligned repository, local .venv and global CLI at 0.1.11; global CLI installed from this local checkout. Tests 10/10, role parity 13/13 and files-map 32/32 pass. Model assignments unchanged pending user selection. No commit, push or release requested. |
| 2026-06-29 | 0.1.9: added `iac` pipeline chain, `iac-test-writer` + `iac-developer` roles (×3 formats), DevOps IaC handoff section, `docs/llm/ops/iac.md` + `docs/llm/audit/iac.md` (versioned project-owned seeds), 2 new Codex sandboxes (`agent-iac-tests-only`, `agent-iac-only`), 3 new classification tests, AGENTS.md + pipeline.md + boundaries.md + files.md + audit/README.md + ops/README.md + commands.md updates. Version 0.1.8→0.1.9. |
