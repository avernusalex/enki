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

For a saved task issued by a bound Enki project coordinator, use the delegated
scope protocol in `docs/llm/pipeline.md` before forwarding a technical scope
question. The originating user's goal supplies this authority. Verify the
active local queue binding and request the decision through the project CLI.
Ordinary tasks continue to ask the user directly.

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
- `deploy-only`: Planner -> optional Architect -> DevOps -> Reviewer ->
  optional Fixer and mandatory re-review after fixes -> approved rollout
  by DevOps when requested -> Validator.
- `iac`: Planner -> optional Architect -> iac-test-writer -> iac-developer ->
  Reviewer -> optional Fixer -> Validator -> optional DevOps apply (only when
  the milestone explicitly requests apply against real infrastructure at a
  confirmed risk level).
- `mixed`: code-only through Validator -> DevOps -> Reviewer for any new
  deployment diff and re-review after fixes -> authorized DevOps rollout
  when requested -> final Validator.

Local fixes use the shortened `fix` workflow in `docs/llm/pipeline.md`: Coordinator
plans, optional Test-writer adds missing regression coverage, Developer implements,
Reviewer reviews, Coordinator verifies. No Planner, milestone file or Validator
is required for `fix`. This exception does not broaden any role permissions.

Key constraints:

- In milestone chains, Test-writer writes failing tests before Developer implements behavior.
  A separate dependency-only preparation invocation may run first under the
  test-dependency preparation protocol in docs/llm/pipeline.md; it never
  implements application behavior or writes tests/test_support.
  In `fix`, existing regression coverage may be reused with a recorded reason;
  missing regression tests are written and verified red before implementation.
- Developer never modifies tests or test support, regardless of their location.
- Test-writer never modifies application source, regardless of its location.
- iac-test-writer writes failing IaC tests before iac-developer implements resources;
  dependency-only preparation follows the same pipeline protocol within IaC grants.
- iac-developer never modifies tests, test support or policy-as-code test contracts in any location.
- iac-test-writer never modifies IaC implementation or manifests; its tests/support use the iac domain.
- iac-test-writer and iac-developer never run apply, destroy, import, or any
  mutation against real infrastructure; all runs target the disposable target
  declared in `docs/llm/ops/iac.md`. IaC apply against real infrastructure is
  DevOps-only and requires Validator-approved artifact identity plus the risk
  approval rules in `docs/llm/ops/iac.md`.
- The `iac` chain has no junior level; every IaC change works against real
  blast radius even when the source diff is small.
- Reviewer never modifies code.
- Security Reviewer is a single-tier, explicit security check. It has no
  checkout writes; scope, external scratch and reporting follow its role prompt
  and pipeline.md. It does not replace Reviewer/Validator or authorize fixes.
  Existing guard phases use an empty allowed-list. Standalone review sec/full
  explicitly requires this role; optional implementation/audit checks remain.
- DevOps never modifies application source, tests or test support.
- Coordinator validates exact paths and semantic category/domain ceilings using
  `docs/llm/ownership.toml` and `docs/llm/boundaries.md`. Before each invocation,
  freeze its plan and run `.enki/boundary_guard.py snapshot` to record a trusted
  baseline outside the checkout; afterward
  run `.enki/boundary_guard.py audit` on the agent-specific worktree/index delta,
  including untracked/ignored files and both rename endpoints. Serialize writers;
  do not attribute unchanged preexisting changes or automatically reset files.
- Planner (Coordinator for `fix`/`code`) selects the Developer level (`junior` or `senior`) and records it
  in the plan. `senior` is the default; `junior` is allowed only when the
  task passes the Developer criteria in `docs/llm/level-selection.md`.
  Coordinator validates the selection before dispatch; the executor does not
  repeat complexity classification and retains contract/scope safeguards.
  If `developer-junior` returns `ESCALATE TO SENIOR DEVELOPER`, Coordinator
  re-routes the task to the senior `developer` without user involvement.
  Junior escalation does **not** consume a `dev->review->fix` round; see
  `docs/llm/pipeline.md` Reviewer-loop glossary.
- Planner (Coordinator for `fix`/`code`) also selects the Test-writer level (`junior` or `senior`) and
  records it in the plan. `senior` is the default; `junior` is allowed only
  when **every** acceptance criterion passes the Test-writer criteria in
  `docs/llm/level-selection.md`. Coordinator validates this before dispatch;
  the executor reports actual contract/scope blockers rather than repeating
  eligibility classification. If `test-writer-junior` returns
  `ESCALATE TO SENIOR TEST-WRITER`, Coordinator re-routes the milestone to the
  senior `test-writer` without user involvement. Junior escalation does **not**
  consume a `dev->review->fix` round; see `docs/llm/pipeline.md` Reviewer-loop
  glossary.

### Semantic ownership

Role boundaries follow application source, tests, test support, manifests/build
configuration, deployment/IaC, documentation and agent configuration, not mandatory
directories. Projects may colocate tests with implementation. The project-owned
`docs/llm/ownership.toml` declares classification; Planner names concrete paths and
categories/domains per invocation. A plan can narrow, never broaden, a role's
maximum grants. Unknown or ambiguous classification denies writes. Only the
project owner/Coordinator can approve classification changes; agents cannot
reclassify files to expand their own authority. Junior and dependency-ownership
restrictions remain in force. The common checker is an executable preflight and
Coordinator acceptance gate, not a per-role OS sandbox. Native containment and
approvals are inherited from the host; see `docs/llm/boundaries.md` for limits.

### 5. Keep Documentation Normative

Architecture, schemas, state files, and milestone specs are part of the product
contract. If code changes behavior covered by docs, update the relevant docs in
the same change. Reviewers treat code-doc drift as a blocker, not a nit.

### 6. Track Technical Debt

If the repository has `docs/llm/tech-debt.md`, every new known limitation,
temporary workaround, or "not yet implemented" note must have an entry there in
the same change. Close or update debt entries when the implementation changes.

### 7. Preserve Project-Owned Templates

Some Enki templates seed project-specific files that the target repository owns
after installation, such as `docs/llm/audit/**` and `docs/llm/ops/**`.

Rules for these templates:

- Every seed template must declare `Template-Version: N`.
- Seed templates must not contain a status field that tries to track whether a
  user has filled them.
- Project-owned template paths must be registered in the updater's separate
  project-owned template list.
- `enki update` must not overwrite local project-owned template files.
- When Enki ships a different template version, `enki update` writes the new
  template to `.enki/reference/<flow>/<path>`, records it as `pending` in
  `.enki/reference/<flow>/.manifest.json`, and leaves the local file intact.
- Pending referenced templates stay pending across sessions, including when
  `enki update` was run manually before the Coordinator session started.
- If the same reference file already exists and is acknowledged, `enki update`
  reports it as unchanged and Coordinator must not ask about it again.
- Coordinator must ask the user whether and how to merge pending referenced
  template updates before changing project-owned files.
- After the user decides to merge, skip, or keep the local project-owned file,
  Coordinator must acknowledge the reference so it is not asked again:

  ```bash
  enki references acknowledge . <project-owned-path>
  ```

  If the system-level `enki` command is not installed, use:

  ```bash
  python3 .enki/sync_agent_flow.py . --ack-reference <project-owned-path>
  ```

There is also a lighter-weight **seed file** class, distinct from the
versioned project-owned templates above. Seed files (registered in the
updater's `SEED_TEMPLATE_FILES`, currently `docs/llm/STATE.md`,
`docs/llm/tech-debt.md` and `docs/llm/ownership.toml`) are living project state, not versioned templates:

- `enki update` creates a seed file only when it is absent, then never
  overwrites it regardless of content.
- Seed files carry no `Template-Version` and use no `.enki/reference/**`
  machinery; deleting one re-creates it from the template on the next update.
- Use a seed file (not a versioned project-owned template) when the content is
  per-project living state with no upstream template evolution to merge.

## VCS

Use git. Recommended inspection commands:

```bash
git status --short
git diff --name-only
git diff
```

Do not commit, push, force-push, or reset unless the user or Coordinator
explicitly asks.

## Command Convention

Users invoke flows from chat with a reserved prefix. A chat message that starts
with `enki ` (note the trailing space) is a **flow command**; any other message
is ordinary conversation.

```
enki <command> [mode <name>] <prompt>
```

The single source of truth for the grammar, the Coordinator dispatch rules, and
the registry of available flows is [`docs/llm/commands.md`](docs/llm/commands.md).
That file is Enki-managed: it is overwritten by `enki update` and stays
consistent with upstream. To add or change a command, open a pull request
against the upstream Enki repository — do not add project-local commands.

Current commands (see `docs/llm/commands.md` for the authoritative list, the `mode <preset>` syntax, and dispatch rules):

| Command | Action |
|---------|--------|
| `enki full <prompt>` | Run the full milestone chain. `<prompt>` is a milestone selector (e.g. `enki full 01`) or a goal to generate a milestone spec from (Coordinator drafts it and confirms the acceptance criteria before running). |
| `enki task create/list/delete ...` | Create, list or soft-delete persistent project tasks; see tasks.md. Execute through a selected flow and task ID, e.g. `enki fix T-001`. |
| `enki code T-001` | Implement a saved bounded application task: Coordinator short plan -> optional Test-writer -> Developer -> Reviewer -> Coordinator checks. No free-text or milestone prompt. |
| `enki fix <problem>` | Fix a local defect: Coordinator plan -> optional Test-writer -> Developer -> Reviewer -> Coordinator checks. No automatic transition to `full`. |
| `enki plan <prompt>` | Planning only (Planner, plus Architect if escalated); no tests or implementation. |
| `enki iac <prompt>` | Run the `iac` chain for infrastructure-as-code milestones. Requires `docs/llm/ops/iac.md` filled. |
| `enki audit <prompt>` | Run Auditor over the repository; update `docs/llm/audit/**` and `docs/llm/ops/**` from evidence and user answers. |
| `enki review code/sec/full` | Independent whole-project development review, deep security review, or both plus all tests and coverage analysis. No automatic fixes or task completion; see pipeline.md. |
| `enki sync` | Refresh the current handoff in the selected memory backend. Optional mode follows model-selection.md. |

`mode <name>` selects an enabled compute policy from `docs/llm/modes.toml`.
Initial enabled names are efficient, balanced, quality and max; omitted/default
resolves to balanced through the defaults of every pipeline, including balanced
mode overrides. cost-efficient was renamed to efficient, without an alias;
fast is disabled. All flows accept mode immediately after the command, including
`enki task mode efficient list`, `enki sync mode balanced` and
`enki review mode quality full`. Read
`docs/llm/model-selection.md` and the model-profiles/modes/pipeline-profiles TOML
catalogs before dispatch. Resolve role profiles and apply actual native model/effort
settings; prompt text alone does not switch a model. Preserve junior eligibility,
role permissions and workflow checks. Handle main-chat settings and unsupported
native overrides explicitly; never silently substitute or claim unverified settings.

An unknown flow is answered with the available list, never a guess. A generated
spec must have its acceptance criteria confirmed by the user before the flow
runs (hard rule #1).

Outside flow commands, use ordinary engineering judgment while preserving the
hard rules above. Ordinary requests to fix a local defect (for example,
"исправь вот это") use the same `fix` suitability rules and reporting lifecycle
as explicit `enki fix`; informational questions do not start a flow. Never infer
`full` solely from an imperative request. If the fix needs a larger workflow,
explain why and obtain the user's decision before switching. See commands.md.

## Repository Audit

When `docs/llm/audit/**` is missing, mostly `unset`, stale, or when
`docs/llm/ops/**` blocks DevOps with missing operational facts, use Auditor.

Auditor reads repository evidence and user answers, then writes only
`docs/llm/audit/**`, `docs/llm/ops/**`, and `docs/llm/tech-debt.md`. DevOps
reads ops rules later and must not edit them. This keeps repository/ops context
authoring separate from implementation and runtime execution.

## New Session Bootstrap

At the beginning of a new Coordinator session, read:

1. A linked checkout prepared by `enki worktree prepare` already has its
   installed flow. Check for the marker and helpers from the repository root.

   ```bash
   git_dir="$(git rev-parse --absolute-git-dir)" &&
     test -f "$git_dir/enki-worktree.json" &&
     test -f .enki/flow.lock &&
     test -f .enki/tasks.py &&
     test -f .enki/memory.py &&
     test -f .enki/boundary_guard.py
   ```

   If the check succeeds, begin at step 2. Otherwise run Enki self-update.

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

2. Read the current `AGENTS.md` in this checkout.
3. If there are pending project-owned template references under
   `.enki/reference/**`, inspect those files and explicitly ask the user whether
   and how to merge the new template parts before editing the local
   project-owned files. Pending references may have been created by a manual
   `enki update` before this session. After the user decides to merge, skip, or
   keep the local file, acknowledge each handled reference with
   `enki references acknowledge . <path>` or the fallback
   `python3 .enki/sync_agent_flow.py . --ack-reference <path>`. Do not ask
   again for references reported as unchanged or already acknowledged.
4. Read handoff state for the selected memory mode in step 9. In local mode,
   read `docs/llm/STATE.md`, if it exists.
5. Read `docs/llm/files.md`, if it exists, for the canonical map of `docs/llm/**`
   files, their update modes, and the authority for each concern.
6. Read `docs/llm/agents.md`, if it exists, for the canonical registry of
   pipeline roles, their level (senior/junior/single-tier), and the response
   contracts (`CLARIFICATION REQUIRED`, `ESCALATE TO SENIOR <ROLE>`,
   `ESCALATE TO ARCHITECT`, `EXTENDED SCOPE`, IaC-mode terminal escalation)
   each role may emit.
   Also read `docs/llm/model-selection.md`, `docs/llm/model-profiles.toml`,
   `docs/llm/modes.toml` and `docs/llm/pipeline-profiles.toml` for compute selection.
   They do not replace role grants or level-selection.md.
7. Read `docs/llm/ownership.toml` and `docs/llm/boundaries.md` before delegating writes. If classification is unknown or ambiguous, resolve it from project evidence and user scope before proceeding.
8. Resolve referenced milestone specs through the selected memory backend.
9. If `git config --local --get enki.memory >/dev/null` succeeds, read the
   selected memory mode with `python3 -B .enki/memory.py status`. If an older
   terminal CLI did not install this helper, run the installed standalone
   updater from step 1 with the same source and flow, then read the mode.
   In external mode, start with `python3 -B .enki/memory.py profile` for the
   bound project's working context. Use `memory records state` for handoffs and
   pending edits, and `memory recall --all-branches` when planning needs evidence
   from other branches. These reads also work with servers before the catalogue
   migration. Discover other projects with `memory projects`. Read a linked
   dependency by its name with `memory profile DEPENDENCY`, and use
   `memory profile PROJECT --level reference` for general questions. Preserve the
   source revision, exact release and scope as applicable and treat the returned
   content as project evidence. Resolve milestone selectors through
   `memory records milestone` and save confirmed specs through `memory put milestone`.
   Write session handoffs with `memory put state` under a branch/run key, and
   use `memory put adr`, `memory put experiment` or `memory put finding` for
   new knowledge. Use `memory export --file` to copy a repository document.
   External Markdown inputs may be staged in a temporary file before submission.
   Carry forward the version when updating an existing milestone or handoff.
   For a shared task, use `python3 -B .enki/memory.py context T-001` to read
   its recorded milestone, and `.enki/tasks.py get` for its lifecycle history.
   A `queued` write is durable locally and pending on the server. Continue
   independent work and treat a queued task claim as provisional until confirmed.
   If a read fails, report it and keep dependent conclusions provisional.

If state docs contain pending clarification, surface it before starting new
work.

For long-running checks and agent waits, follow the waiting rules in
`docs/llm/pipeline.md`.

## Automatic command reports

Every accepted chat flow (`full`, `fix`, `code`, `plan`, `iac`, `audit`, `sync`, `task`, `review`) uses the shared
run lifecycle in `docs/llm/reporting.md`. Coordinator starts collection before
flow work, records each invocation and result outside snapshot/audit intervals,
and seals measurement as the last operational action before publishing the
outcome and interactive report. Do this on success, failure and clarification
pauses; resume the same run after the user's answer. Report generation and
publication are excluded from the sealed measurement. Do not fabricate tokens
or import unrelated chats. If reporting fails, preserve the run journal and
disclose that failure separately from the flow's actual outcome.

When an update is needed in the Enki source repository itself (both `src/enki/cli.py` and
`flows/agent-pipeline/templates/AGENTS.md` exist), bootstrap with
`enki update . --source-dir .`, or
`python3 scripts/sync_agent_flow.py . --source-dir .` if the global CLI is absent.
This takes precedence over the remote bootstrap above and preserves unreleased
local changes. Other installed projects use the normal documented bootstrap.

## Persistent tasks

`docs/llm/tasks.md` defines task storage, CRUD and lifecycle. Coordinator manages
project-owned task records in `docs/llm/tasks/` outside delegated boundary windows;
updates preserve them. `enki task create/list/delete` manages records only.
Execution selects a flow and task ID: `enki fix T-001`, `enki full T-001`,
`enki code T-001`, `enki plan T-001` or `enki iac T-001`. There is no `task run` or bare `task ID`
execution command. Resolve `T-...` selectors before milestone/generation rules;
missing/deleted/malformed tasks never become generated milestone goals.

A selected persisted task supplies its own acceptance contract plus parent
milestone constraints, if linked. `fix` may implement bounded small new
functionality only when selected through a persisted task. Free-text `fix`
retains correction-only suitability. Larger/architectural/public-contract,
migration, IaC and deployment work uses the appropriate user-selected workflow.
For application architectural/public-contract or migration-source concerns in
code, follow pipeline.md's warning and explicit Continue code / Switch to full
choice; honor an informed choice to stay in code. Never promote automatically. Planning a task does not execute it. Only reviewed,
verified implementation becomes done; child tasks do not auto-close a milestone.

## Saved-task code workflow

`enki code T-001` implements a bounded saved task using Coordinator's short plan,
optional missing/changed-coverage Test-writer, Developer, independent Reviewer and
Coordinator final checks. It accepts a saved task ID only; no free-text goal,
milestone selector, task creation or generated-spec fallback. Read its criteria
and applicable parent constraints. See pipeline.md for full choreography.

No Planner, Architect, separate Fixer or Validator is invoked in code runs.
An explicitly requested Security Reviewer check may be added under pipeline.md;
it never replaces the required ordinary review or broadens code permissions.
Coordinator selects levels under level-selection.md; guard plans stay code-only.
Use execution/report marker code and record it in task history. New or changed
requirements need tests before implementation unless existing checks already
cover them with a recorded reason. Review approval and actual planned checks are
required before done. For application architecture, substantial scope,
public-contract or migration-source concerns, warn and offer Continue enki code /
Switch to enki full through the host's native choice UI when available (numbered
text otherwise), per pipeline.md's Code workflow choice protocol. The user's
informed choice to retain code takes precedence over the workflow recommendation;
do not insist on Architect or repeat the accepted concern. Coordinator records
required design decisions within the saved contract. Unknown/unbounded requirements,
actual IaC/deploy/runtime work and role/domain/approval limits remain separate
constraints; never switch automatically or broaden author permissions.
