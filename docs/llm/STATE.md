# Agentic State

This file is the Coordinator handoff log. Keep it factual and short.

## Current Status

- Current development version: `0.1.11` (not published by this session).
- Active task: none; approved fixed model/effort assignments applied for 0.1.11.
- Pending clarification: none.
- Last completed verification: pytest 10/10, role parity 13/13, files-map 32/32; all 26 role YAML headers and 13 TOMLs parse, docs/config model matrix agrees, fresh local CLI install and standalone repeat-update pass.

## Next Step

Await the next requested change. Dynamic model/reasoning selection is deferred to the next release (TD-007). No commit, push or publication requested.

## Known Issues

- See `docs/llm/tech-debt.md` for tracked limitations. Live provider/account validation is not performed (TD-008).

## Session Log

| Date | Note |
|------|------|
| 2026-10-19 | Applied fixed Codex Astra/Sol/Luna and Claude Opus/Sonnet/Haiku 5.5 model/effort assignments across all 39 template role files and installed mirrors. Updated pipeline model table and OpenCode adaptive thinking settings; dynamic selection deferred. |
| 2026-10-19 | Aligned repository, local .venv and global CLI at 0.1.11; global CLI installed from this local checkout. Tests 10/10, role parity 13/13 and files-map 32/32 pass. Model assignments unchanged pending user selection. No commit, push or release requested. |
| 2026-06-29 | 0.1.9: added `iac` pipeline chain, `iac-test-writer` + `iac-developer` roles (×3 formats), DevOps IaC handoff section, `docs/llm/ops/iac.md` + `docs/llm/audit/iac.md` (versioned project-owned seeds), 2 new Codex sandboxes (`agent-iac-tests-only`, `agent-iac-only`), 3 new classification tests, AGENTS.md + pipeline.md + boundaries.md + files.md + audit/README.md + ops/README.md + commands.md updates. Version 0.1.8→0.1.9. |
