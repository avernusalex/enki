# Technical Debt

Long-lived known limitations and intentionally deferred work.

## Active

### TD-018 — Coordinator host capabilities and evidence

- Verified assignments depend on host access to private files and on the
  recipient checking their content. Hashes cannot confirm consumption.
  Bounded captures cover ordinary text edits. Index changes, large or
  binary inputs and gaps need independent attribution. Keep these files
  private through reconciliation and review. The stage 09 Codex sample
  showed 12 reads with matching digests. Four printed the digest without
  a visible machine comparison. Some commands reopened a verified file.
  Measure a single verified read on each host and check total costs and
  latency before assuming savings across routes.

- The 0.1.26 development follow-up recovers interrupted initialization and
  binds repeated reviews to their source. A 0.1.25 standalone updater can
  only adopt the new helper list on its next invocation. Follow the
  [upgrade instructions](../../README.md#upgrading-from-0125) and upgrade
  the reader before using the paired cache. Interrupted publication leaves
  a pending marker until a successful rerun. Finish existing processes
  with their frozen helpers.

- The local CLI coordinates through POSIX locks in a shared host temporary
  directory. A missing lock facility or isolated temporary roots require the
  manual guard protocol. Helper copies, plans and recovery state depend on
  trusted external storage with the same isolation as the existing guard.
  Keep the original state until all open invocations are reconciled. A
  partial helper upgrade can require a retry. Downgrading to a historical
  source retains files absent from that source.
- The context selector relies on named canonical sections. Update the
  selector and route fixtures together when headings or receipts change.
  Empty wait intervals stay inside a single tool call only where the client
  supports blocking callbacks. Existing clients control their own timeouts.
- Adjacent commands share a host call when the client can stop on an error
  or unexpected action. Actual grouping depends on the client and model.
  Measure output tokens as well as calls. Generated command wrappers can
  offset the savings from fewer turns.
- Exit criteria include equivalent locking and recovery tests on other
  hosts, repeated paired native observations across runtimes and language
  fixtures, and measurements separating callback waits from normal turns.
  See [the synthetic evaluation](../../evals/coordinator/README.md).

### TD-017 — Beads and Orca recovery and automatic task publishing

- Managed launch recovery now uses structured evidence for the original
  worker. The operator can clear a held claim with independent evidence
  of non-submission. Uncertain external effects must remain held. The
  0.1.26 automated checks simulate backend responses.

- Introduced in 0.1.22. The bridge keeps one outstanding attempt per local
  repository binding. An ambiguous launch with no native retry receipt or
  identifiable worker needs operator reconciliation in the original worktree.
- Orca and Codex first-run prompts require a prepared control and worker
  environment before the native schedule can run unattended.
- A separate integration card can hold dependents until reviewed worktree
  changes are available on the base. Research-to-card publishing, multi-host
  dispatch and automated integration remain future milestones.
- Exit criteria: verify safe operator resolution for ambiguous effects, record
  additional live host coverage and design explicit creation and integration
  contracts before expanding the queue.
- Local pilot evidence, 2026-12-12. Chat intake, graph publication, bounded
  follow-ups and joint acceptance were exercised on two disposable components.
  The first run exposed a duplicate fix and repeated terminal hook prompts.
  The repeat used evidence-based deduplication, a persistent Orca control
  terminal and native chat workers. The pilot assembles one changed worktree
  per component per goal and pins a relevant verifier before publication.
- The 0.1.23 package implements component registration, delegation, graph
  publication, durable scope decisions and joint acceptance. The second task
  in a component starts from the first task's private candidate. Branch
  integration and deployment retain the component's ordinary release policy.
- Recovery was exercised by restarting an isolated Orca desktop during a
  native Codex task. The same chat and local run resumed and passed project
  acceptance. A native Claude chat on this host returns a sign-in error.
  Full Claude end-to-end coverage requires an authenticated Claude runtime.
  Truly ambiguous native side effects without a recoverable receipt remain
  held for inspection. Recovery of the shared base remains a separate concern.

### TD-016 — External repository memory follow-up

- The 0.1.26 regression suite exercises linked task imports, conflict
  propagation, cached aliases and a last-reader race with local SQLite.
  The offline pilot checks use synthetic schema and Parquet adapters.
  Real restore and provider behavior remain outside that evidence.

- Structured task histories, milestones, handoffs and claims use the selected
  backend. Legacy pilot-only tasks still use the original RPCs; those rows
  lack the structured history required by the task helper.
- After a host restart, the next Enki invocation or `memory flush --watch`
  resumes the durable journal. The pilot has no login service for monitoring
  all inactive checkouts, and the journal retains applied records for replay
  and reconciliation without automatic compaction.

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


### TD-014 — Local task scan cost and interrupted run recovery

- Introduced: 2026-10-28, persistent task management in 0.1.15; ADR 0003.
- Git-backed mutations now serialize via a lock in the common Git directory.
  The worktree regression test exercises concurrent ID allocation from three
  checkouts.
- Task data and reports are written separately. Inspect both after an interrupted
  lifecycle operation. Local task operations still scan the JSON store.
- Prepared worktrees own their local handoff and reports. Retain needed files
  before removing a worktree.
- Local task JSON is stored in the primary checkout. A linked worktree's task
  update can be attributed by a concurrent boundary audit in the primary
  checkout. Run parallel local execution in separate linked worktrees.
- Exit criteria: measure representative large stores and validate interrupted-run
  recovery before choosing indexing or a transactional store. Move shared
  task writes outside attributed checkouts to support concurrent execution in
  the primary checkout.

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

### TD-002 — Standalone installer parity

- The milestone 08 correction restored `sync_file(backup_root=...)` using
  the shared backup implementation. Include `tests/test_sync_file.py` in
  installer checks to cover both the explicit destination and the automatic
  backup tests in `tests/test_reliability_install.py`.
- Recorded 2026-10-19. In 0.1.26 development, `src/enki/installer.py`
  owns synchronization. `enki.standalone` generates the portable script.
  The freshness, historical migration, staged archive and backup tests
  supplement coverage of references and dry runs. Retain the release
  check until an automated build pipeline enforces freshness.
- Existing worktrees without managed file digests need a matching primary
  snapshot or an explicit source once to rebuild their inventory. The old
  standalone updater still requires the documented second pass.

### TD-003 — Installer assumes .git is a directory

- Introduced: recorded 2026-10-19, repository audit.
- Closed: both installers resolve the common exclusions with
  `git rev-parse --git-path info/exclude`. Linked worktree regressions in
  `tests/test_memory.py` cover install and update through both entry paths.
- `enki worktree prepare` reuses the updater to initialize ignored runtime files
  and separately handles the project context and task store.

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

- Git candidate creation verifies a temporary copy before writing each
  changed regular file as a blob. Allow temporary space for the largest
  changed file. Unchanged files skip this copy. A repository with multiple
  concurrent writers still requires coordination across files.
- The 0.1.26 guard streams file contents and reuses the audited inventory
  for handoffs. A fresh preflight and the subsequent snapshot still read
  the checkout independently where pre-existing drift must be rejected
  before recording an invocation. See the [synthetic observations](../../evals/coordinator/reliability-0.1.26.md).

- Introduced: 2026-10-19, semantic-boundaries implementation; ADR 0001.
- Owner/context: [verified] src/enki/boundaries.py checks exact plans and persisted index/worktree deltas, including ignored/untracked files and rename endpoints. It is an executable preflight/Coordinator acceptance gate, not an OS sandbox; inherited host controls remain separate (docs/llm/boundaries.md).
- Impact: transient writes restored before audit and external effects are unobserved; concurrent writers break attribution. Trusted external policy/plan/baseline controls and verifier bytes are required. Full content inventory has unbenchmarked cost on large generated/ignored trees; nested repositories/submodules are rejected rather than inspected.
- Validation boundary: [verified] implementation checkpoint 211 tests pass per Developer/Coordinator, before subsequent review fixes; not final validation. Claude/OpenCode executables unavailable; Codex 0.159.2 legacy-profile runtime probe inconclusive (default_permissions required a permissions table), so no native per-role isolation verified.
- Exit criteria: benchmark representative large repositories; document supported limits and preserve full-inventory correctness. If prevention before every write is required, separately design/test a mediating hook or invocation sandbox; do not infer it from the current guard. Keep serial-writer/trusted-control requirements explicit.

### TD-010 — Runtime telemetry adapters and recovery limits

- The 0.1.26 reader supports original baselines and checkpointed session
  windows. Older CLIs may reject newly written baseline metadata. Keep
  reporting helpers and their consumers on compatible versions. Preserve
  the original writer throughout a run. Revalidate on actual long-lived
  hosts, including changes to file rotation and partial-line behavior.

- In 0.1.25, the offline export reads sealed records only. Use stable local
  directories and a filesystem supporting exclusive hard links. Missing token
  data and unsupported prices remain unknown. Export-local ordinals cannot
  link runs across files. The exporter retains projected rows for deduplication.
  Revisit storage and publication if large archives or other filesystems are
  needed. Verify any change against resumed, conflicting and partial journals.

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
