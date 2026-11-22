# Technical Debt

Long-lived known limitations and intentionally deferred work.

## Active

### TD-015 — Project/security review behavior needs scenario evaluation

- Introduced: 2026-11-01, read-only security-reviewer registration.
- Verified: adapter parity, seven-section layout, compute bindings, native metadata
  and executable rejection of declared/actual checkout writes across all guard phases.
- Limitation: these contract tests do not establish finding accuracy, false-positive
  rate, coverage discipline, secret redaction or resistance to instructions in inputs.
  No native model security review was run as part of adding the role. Standalone
  review orchestration is also normative: whole-project coverage discipline,
  suite discovery and coverage-gap interpretation need scenario evaluation;
  lifecycle/catalog tests do not establish model analysis quality.
- 0.1.20 evidence: the seven-scenario Codex Reviewer comparison covers an
  unavailable project module, implementation verdicts, re-review, deployment
  review and conflicting requirements. See
  [Reviewer evaluation results](../../evals/reviewer-handoff/results/README.md).
  Broader project and Security Reviewer scenarios remain open.
- Exit criteria: evaluate approved profiles on secure and vulnerable scenarios,
  scanner false positives with central defenses, blocked checks, secret-bearing
  inputs, prompt-injection content and remediation verification. Record evidence
  and coverage; include multi-language projects, untracked source, interrupted
  test collection, skipped suites and misleading/incomplete coverage artifacts.
  Do not treat an offline schema test as a review-quality result.


### TD-014 — Local task store requires serialized control writes

- Introduced: 2026-10-28, persistent task management in 0.1.15; ADR 0003.
- Owner/context: task records use individual atomic JSON files and linear scans;
  Coordinator serializes writes across chats sharing a checkout. Task state and
  report artifacts are not updated in one transaction.
- Impact: concurrent writers are unsupported; interrupted control updates need
  inspection of actual task/report state. Large-store performance is unmeasured.
- Exit criteria: if parallel writers or large stores become requirements,
  benchmark representative data, define coordination/recovery semantics and test
  them before adding locking, indexing or a database migration.

### TD-001 — Latency-oriented fast mode remains uncalibrated

- Introduced: 2026-06-30; updated 2026-10-31 for the compute catalog implementation.
- Implemented: schema-versioned role profiles, pipeline defaults, enabled
  efficient/balanced/quality/max and Coordinator mode parsing/application protocol.
  cost-efficient was renamed to efficient. Modes vary compute only; they do not
  alter role grants, junior eligibility or review/Architect gates.
- Remaining limitation: fast is disabled with no profile mappings; no measured
  latency-oriented configuration has been selected. Existing modes express policy
  intentions rather than measured cost/quality guarantees.
- Exit criteria: evaluate latency/cost/quality on representative tasks, provide a
  complete role/runtime fast mapping and enable it explicitly. Native-host
  application verification is tracked separately in TD-008.

### TD-002 — Duplicate updater implementations and limited automated coverage

- Introduced: recorded 2026-10-19, repository audit.
- Owner/context: [verified] src/enki/cli.py and scripts/sync_agent_flow.py retain duplicated updater logic. Initial audit found only 10 classification tests; current 211-test suite adds both-updater lifecycle, standalone guard, semantic policy and Git-delta coverage (test sources; Developer/Coordinator-reported result). No tracked CI workflow found.
- Impact: duplicated updates can drift; comprehensive reference acknowledgement lifecycle and installer failure-recovery coverage remain incomplete. Installation coverage is improved; debt not closed.
- Exit criteria: characterize both supported entry paths and reference/backup/dry-run behavior; reduce duplication while preserving standalone bootstrap; establish documented automated gates.

### TD-003 — Installer assumes .git is a directory

- Introduced: recorded 2026-10-19, repository audit.
- Owner/context: [verified] ensure_repo in both updaters accepts .git existence, but update_local_git_exclude writes target/.git/info/exclude directly.
- Impact: Git worktrees and other .git-file layouts fail when writing excludes. Finding established by source inspection; no mutation reproduction performed by Auditor.
- Exit criteria: resolve actual Git metadata/exclude location through Git, define shared-worktree semantics, and add integration regression coverage for both entry paths.

### TD-005 — Update-source and backup retention policy unspecified

- Introduced: recorded 2026-10-19, repository audit.
- Owner/context: [verified] both updaters default to main, record commit in flow.lock, preserve timestamped backups without cleanup; source-dir records HEAD even when files differ locally.
- Impact: default updates follow mutable instructions; backup history can accumulate local file contents; local development lock identity is not a content attestation.
- Exit criteria: document intended pinning/trust, local dirty-source identity and backup retention behavior; implement stronger guarantees only if required by the product contract.

### TD-007 — Dynamic model/reasoning selection deferred

- Introduced: 2026-10-19, user-approved 0.1.11 model refresh.
- Closed: 2026-10-31, user-approved role/profile/mode/pipeline catalogs.
- Result: Coordinator resolves role profiles independently of junior/senior,
  understands mode syntax and must apply supported native model/effort settings
  or obtain an explicit alternative. Default profiles preserve adapter metadata.
  Catalogs cover all current roles/runtimes and pipeline branches; regression
  checks verify references and default parity. No terminal execution engine or
  report/task schema change was introduced.
- Follow-up: actual client/provider invocation validation remains TD-008;
  latency/cost/quality calibration remains TD-001 and TD-011.

### TD-008 — Updated model configs lack live host/account validation

- Introduced: recorded 2026-10-19, 0.1.11 model refresh.
- Owner/context: [verified] Static model/effort metadata updated against official documentation; Coordinator reports Claude/OpenCode executables unavailable. Parity/schema checks do not execute provider calls (audit/dependencies.md, quality.md).
- Impact: account entitlement and provider-specific acceptance of exact IDs/options remain unverified. This includes the new compute profiles and per-invocation native overrides; parsing mode or resolving a catalog entry is not proof that the host applied it.
- Exit criteria: validate representative role launches in intended Codex, Claude Code and OpenCode provider/authentication contexts; record bounded results without treating current static checks as live validation.

### TD-009 — Semantic gate observation limits and full-inventory cost

- Introduced: 2026-10-19, semantic-boundaries implementation; ADR 0001.
- Owner/context: [verified] src/enki/boundaries.py checks exact plans and persisted index/worktree deltas, including ignored/untracked files and rename endpoints. It is an executable preflight/Coordinator acceptance gate, not an OS sandbox; inherited host controls remain separate (docs/llm/boundaries.md).
- Impact: transient writes restored before audit and external effects are unobserved; concurrent writers break attribution. Trusted external policy/plan/baseline controls and verifier bytes are required. Full content inventory has unbenchmarked cost on large generated/ignored trees; nested repositories/submodules are rejected rather than inspected.
- Validation boundary: [verified] implementation checkpoint 211 tests pass per Developer/Coordinator, before subsequent review fixes; not final validation. Claude/OpenCode executables unavailable; Codex 0.159.2 legacy-profile runtime probe inconclusive (default_permissions required a permissions table), so no native per-role isolation verified.
- Exit criteria: benchmark representative large repositories; document supported limits and preserve full-inventory correctness. If prevention before every write is required, separately design/test a mediating hook or invocation sandbox; do not infer it from the current guard. Keep serial-writer/trusted-control requirements explicit.

### TD-010 — Runtime telemetry adapters and recovery limits

- Introduced: 2026-10-26, version 0.1.13; ADR 0002.
- Owner/context: native token collection is implemented for observed Codex local
  metadata only. Claude/OpenCode use real journal timings with unavailable tokens.
  Local schemas may change; late/unflushed source records after seal are excluded.
  Invocations continuing across a pause retain known prior counts with partial
  coverage; uncollected continuation is never presented as fully measured.
- Impact: coverage depends on available correlated records and complete
  Coordinator registrations. Abrupt client shutdown needs next-session recovery;
  a stopped client cannot publish a final chat message. Single-writer local run
  state is required. Session-inventory cost is not benchmarked on large histories.
- Validation boundary: isolated JavaScript filter/sort/details checks passed;
  full browser QA was unavailable (no bundled browser executable; native browser
  policy rejects local file URLs). No browser-policy workaround was used.
- Exit criteria: verify additional adapters with native fixtures/live launches,
  measure large-history scan cost, and extend crash-recovery guarantees if needed.
  Never replace unknown counts with estimates or silently move sealed cutoffs.

### TD-011 — Calibrate junior complexity thresholds against current models

- Introduced: 2026-10-27, user-requested follow-up for 0.1.14.
- Owner/context: user requested revisiting two-file/~30-LOC and other junior
  eligibility limits in light of stronger lower-cost models. SWE-bench results
  motivate testing; they do not establish suitable limits for Enki itself.
- Impact: current thresholds may route more work to senior than necessary;
  changing them without local evaluation may increase retries or defects.
- Exit criteria: evaluate representative Enki implementation/test tasks with
  matched context, tools and budgets. Compare completion, review findings,
  escalation/retry rate, elapsed time and reported token usage (cash cost only
  with a valid rate basis). Separate model-capability limits from immutable
  role category/domain grants, then approve revised thresholds.

### TD-013 — Public-rate report estimates lack actual billing context

- Introduced: 2026-10-27, user-approved report overview redesign in 0.1.14.
- Owner/context: report estimates use an offline catalog verified on 2026-10-27
  for four exact GPT-6 model IDs. Native snapshots do not record the complete
  speed, per-request context-tier, cache-write, regional or account billing basis.
- Impact: Codex Standard credits are a public-rate comparison, not actual
  subscription consumption. The API Standard/Short number is a scenario, not a
  reconstructed charge. Unknown rates remain unavailable; partially covered
  estimates are labelled known subtotals. No automatic live rate refresh occurs.
- Exit criteria: verify native billing metadata and per-request pricing rules
  before claiming actual costs; version rate catalogs and retain their sources.
  Keep scenario assumptions explicit until that evidence exists. Full browser
  visual QA remains subject to the environment limitation recorded in TD-010.

Use this format when adding debt:

```markdown
### TD-001 — Short title

- Introduced: YYYY-MM-DD, milestone/link
- Owner/context: why this exists
- Impact: what can go wrong or what remains limited
- Exit criteria: what must happen to close it
```

## History

Closed entries move here with the closing date and milestone/link.

### TD-004 — Package version and Coordinator state drift

- Introduced: recorded 2026-10-19, repository audit.
- Original evidence: [verified] pyproject.toml=0.1.10, src/enki/__init__.py __version__=0.1.2, docs/llm/STATE.md called 0.1.9 active and ready to merge.
- Original impact: inconsistent release and handoff information for users and agents.
- Closed: 2026-10-19, user-requested 0.1.11 version alignment. [verified] pyproject.toml and src/enki/__init__.py both report 0.1.11; README/CHANGELOG and STATE refreshed; historical release entries preserved. No publication implied.

### TD-006 — Role model assignments need provider-specific refresh

- Introduced: recorded 2026-10-19, user-requested current-model review.
- Original evidence: [verified] [official Codex docs](https://learn.chatgpt.com/docs/models) listed GPT-5.5/GPT-5.4/mini as retired for Codex ChatGPT sign-in and GPT-5.3-Codex deprecated; OpenCode configs pinned older Claude IDs. API-key/provider availability differs.
- Closed configuration gap: 2026-10-19, user-approved fixed 0.1.11 model/effort refresh across all 39 canonical role metadata files and pipeline model table; installed mirrors synchronized. [verified] Coordinator reports 40 updated, 20 unchanged, 16 preserved, zero references; role bodies unchanged.
- Validation boundary: [verified] 10 tests, 13-role parity and 32-doc mapping pass (Coordinator evidence). This closes the configuration refresh only; live host/provider validation remains TD-008, and dynamic selection is TD-007.

### TD-012 — Separate level selection from execution-time scope checks

- Introduced: 2026-10-27, user feedback on A06.
- Closed: 2026-10-27, user-approved A06 implementation in 0.1.14.
- Result: assignment criteria moved unchanged to `docs/llm/level-selection.md`.
  Planner selects and Coordinator validates; executors no longer repeat
  complexity classification. Contract/scope checks, role limits and first-attempt
  escalation remain. All adapters, descriptions and normative references synced.
- Follow-up: threshold calibration remains TD-011; no model or numeric limit
  changes were made by this responsibility transfer.
