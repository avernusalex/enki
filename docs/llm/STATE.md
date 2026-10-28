# Agentic State

This file is the Coordinator handoff log. Keep it factual and short.

## Current Status

- Current development version: `0.1.15` (not published by this session).
- Active task: none; enki code, persistent tasks and fix implemented and verified in 0.1.15. All 52 editorial selections including A06 remain implemented; TD-011 calibration pending.
- Pending clarification: none.
- Last completed verification: 0.1.15 full suite 416 PASS (including Node report interactions), role parity 13/13, files-map 40/40, 24 role + 10 document + 2 runtime mirrors match, version metadata/export/lockfile aligned, diff check and invocation guard audits clean. Code review completed in two rounds; prescribed senior green-refactor and junior escalation corrections applied and mechanically verified. Final prescription check PASS after whitespace normalization. Live multi-client routing was not exercised (existing TD-008/TD-010 validation boundaries).

## Next Step

Review the generated report overview if further design changes are desired, then calibrate junior thresholds (TD-011). Registered Enki chat commands, including code, task management and explicit/inferred fix runs, use automatic reports. Code accepts saved task IDs only and routes refactoring to senior Developer. Task CRUD is separate from flow-selected execution; see tasks.md and ADR 0003. Task state is Coordinator-owned; serialized local-store limits are TD-014. Local instructions/runtime mirrors are updated; global CLI was not reinstalled. Public-rate estimate limitations are TD-013. Dynamic model selection is deferred (TD-007); native adapter/coverage limits are TD-010. No commit, push, publication or global CLI reinstall performed.

## Known Issues

- See `docs/llm/tech-debt.md` for tracked limitations. Live provider/account validation is not performed (TD-008).

## Session Log

| Date | Note |
|------|------|
| 2026-10-28 | User-approved enki code T-001 implemented for saved bounded application tasks with Coordinator plan/checks, optional tests, Developer and Reviewer. Reports/task lifecycle add code with unchanged schemas/grants. TDD red16 -> targeted236 PASS; review completed in two rounds, prescribed prompt fixes applied; final416 PASS, parity13, map40, all changed mirrors and review-prescription checks verified. Version remains 0.1.15. |
| 2026-10-28 | User-approved task create/list/soft-delete plus flow-selected task execution implemented with standalone helper, project-owned JSON records, lifecycle/history and updater preservation. Architect ADR 0003 approved; TDD red82 -> targeted217 PASS. Reviewer round 1 APPROVE without findings; Validator PASS 397 tests, parity13, map40, all changed mirrors/version alignment and clean guard audits. Version remains 0.1.15. |
| 2026-10-28 | Bumped current development version to 0.1.15 at user request. Implemented enki fix after user approval: local/inferred fix routing, short Coordinator plan, optional regression author, independent review and Coordinator checks; report lifecycle supported. Reviewer APPROVE with minor wording corrections applied; Validator PASS 313 tests, parity13, map38, mirrors, version alignment and clean guard audits. |
| 2026-10-28 | User-approved local IaC template 1 -> 2 merge: state-verification paths now resolve through ownership.toml. Reference acknowledged; no infrastructure operations performed. |
| 2026-10-27 | Redesigned command reports with human-readable timing, uncached/cached/output token metrics, explicit Standard credit/API scenario estimates, safe component details and Russian status search. Full suite 309 PASS; parity13, map38, mirrors and boundary audits clean. Prior control snapshot rerendered without modifying measurements. |
| 2026-10-27 | Version 0.1.14: all 52 editorial selections applied. A06 moved selection criteria to level-selection.md; Planner/Coordinator own routing, executors retain contract/scope checks. Full 287 tests, parity13 and map38 pass; review APPROVE. No commit or push. |
| 2026-10-26 | 0.1.13: standalone command-report runtime installed through both updater paths; all five chat flows use journal/seal/report lifecycle. Codex correlated usage, immutable epochs, pause/recovery, offline HTML+fragment. 52 new cases plus 235 existing pass. Role/model assignments and historical versions preserved. |
| 2026-10-19 | Bumped current development version to 0.1.12 in package metadata, exported version, lockfile, README, pipeline and changelog. Historical 0.1.11 entries preserved; no publication or global CLI reinstall. |
| 2026-10-19 | Implemented project-owned semantic ownership, exact invocation plans and standalone preflight/delta guard. Removed obsolete directory permission profiles; synchronized all three adapter sets. TDD plus architecture review, Reviewer approved after nested manifest/docs seed correction, Validator PASS 235 tests. Known observation/trust/inventory limitations recorded in TD-009. |
| 2026-10-19 | Applied fixed Codex Astra/Sol/Luna and Claude Opus/Sonnet/Haiku 5.5 model/effort assignments across all 39 template role files and installed mirrors. Updated pipeline model table and OpenCode adaptive thinking settings; dynamic selection deferred. |
| 2026-10-19 | Aligned repository, local .venv and global CLI at 0.1.11; global CLI installed from this local checkout. Tests 10/10, role parity 13/13 and files-map 32/32 pass. Model assignments unchanged pending user selection. No commit, push or release requested. |
| 2026-06-29 | 0.1.9: added `iac` pipeline chain, `iac-test-writer` + `iac-developer` roles (×3 formats), DevOps IaC handoff section, `docs/llm/ops/iac.md` + `docs/llm/audit/iac.md` (versioned project-owned seeds), 2 new Codex sandboxes (`agent-iac-tests-only`, `agent-iac-only`), 3 new classification tests, AGENTS.md + pipeline.md + boundaries.md + files.md + audit/README.md + ops/README.md + commands.md updates. Version 0.1.8→0.1.9. |
