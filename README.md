# enki

Enki is the canonical home for reusable agentic development flows.

Current version: **0.1.26**.

Reviewer receives the protocol for its assigned review, and implementation and
test authors receive the resolved contract from Coordinator. Model and reasoning
assignments for Codex, Claude Code and OpenCode come from
[`model-matrix.toml`](flows/agent-pipeline/model-matrix.toml).
Edit model IDs and efforts there, then run `python3 -B src/enki/model_matrix.py --write`
and `python3 -B src/enki/model_matrix.py --check` to refresh and verify the
distribution. See [model selection](flows/agent-pipeline/templates/docs/llm/model-selection.md)
for installation, mode overrides and native runtime checks.

The first bundled flow is `agent-pipeline`: a multi-agent milestone workflow
with synchronized role definitions for Claude Code, OpenCode, and Codex CLI.

## Coordinator helpers

New installations select instructions for the current process from the
project's rules and model catalogs. To inspect the instructions for a planning
run without starting it, use this command at the installed checkout root.

```sh
python3 -B .enki/process_context.py --root . --pipeline plan --runtime codex
```

The [local decision helper](flows/agent-pipeline/templates/docs/llm/decisions/0007-coordinator.md)
groups invocation recording with boundary checks. It returns the next permitted
action after each verified result. The host still launches agents and handles
approvals, scheduling, messages and cancellation. Clients with a blocking
callback can wait across empty intervals in one call. Native timeouts may
still require a model turn. The guarded CLI needs a shared writable host
temporary directory and POSIX file locks. Other hosts retain the documented
manual checks. Existing chat commands and mode names are unchanged.

On hosts with shared private files, `prepare --brief` assembles an
[assignment](flows/agent-pipeline/templates/docs/llm/decisions/0007-coordinator.md#verified-assignments)
for each delegated role. The Coordinator sends the path and SHA-256 with
a verification instruction. Reviewers receive their protocol and the
attributed changes. Hosts without shared access retain manual delivery.

Across all processes the Coordinator groups short local commands in one
host call up to the next decision. For example, after a role returns it
can inspect the audit, show the changes and run an assigned check together.
It evaluates the evidence before confirming the next step. Hosts that cannot
stop a group on unexpected results use separate calls. See the
[examples by process](flows/agent-pipeline/templates/docs/llm/pipeline.md#grouping-local-commands).

See [synthetic workflow checks](evals/coordinator/README.md) for a fast local
suite and a paired comparison on disposable projects. The
[reliability checks](evals/coordinator/reliability-0.1.26.md) cover
interrupted runs, installed upgrades and local resource usage.

## Enki in linked Git worktrees

Use the current system-level Enki CLI to install Enki in the primary checkout
or run `enki update` there once for an existing installation. Both save a
snapshot of the installed Enki templates and runtime in the repository's common
Git directory. Worktrees can use those files after the original source is
unavailable.

Run `enki` or `enki worktree prepare` inside a linked checkout. Enki discovers the
primary checkout through Git, initializes the flow from that snapshot and
preserves Git exclusions. A prepared checkout can be opened repeatedly.
Enki checks managed instructions and runtime files against their recorded
SHA-256 digests and restores missing or damaged files from a matching snapshot.
Older worktrees need that snapshot or an explicit source once to record digests.
Project-owned content and tracked project context remain under project control.
A different source identity or incompatible set of helpers requires
an explicit source selection. A fresh worktree can still use a complete
historical snapshot. If there is no saved source, update the primary checkout
before trying again. An explicit
source can still be selected with `enki worktree prepare TARGET --from PRIMARY
--source-dir SOURCE`.

Run the same command as a pre-agent setup hook in any worktree manager.
In Orca's **Settings → Repository**, enable local **Setup** and choose
**Wait for setup** for agent startup. Use **Run both** if the project already
uses a shared `orca.yaml` hook. The setup shell needs `enki` on its PATH.
Enki's runtime requires Python 3.11 or newer in the agent terminal.

```bash
enki worktree prepare
```

Preparation initializes missing project context from ignored files in the
primary checkout, including ownership, audit, ops, decisions, milestones and
technical debt. Each worktree starts with its own local handoff and stores its
own reports. Existing project context in the worktree is preserved on repeat
setup. Save branch-local notes and reports before removing a worktree if they
are needed later.

Select existing tasks with the normal chat commands, such as `enki code T-001`.
In local mode, all prepared worktrees use the primary checkout's task records
and lifecycle. Use separate linked worktrees for parallel local runs. Shared
task writes can appear in the primary checkout's boundary audit while it runs
an agent. In external mode, the worktree inherits the project's memory
binding through the common Git configuration and keeps its own branch
provenance. Setup works when the configured API is unavailable. The durable
queue lives in common Git metadata and can flush from any checkout of the
repository after the server returns. Run the initial local-to-external
migration from the primary checkout if it contains the records to migrate.

[Orca Setup documentation](https://orca.dev/docs/model/orca-yaml)

## Install or Update a Repo

Install the system-level CLI with uv:

```bash
uv tool install git+https://github.com/avernusalex/enki.git
```

For local Enki development:

```bash
uv tool install -e /Users/avi/repos/enki --force
```

Then, from any git repository root:

```bash
enki
```

Equivalent explicit commands:

```bash
enki install
enki update
```

The CLI clones the canonical Enki repository
`https://github.com/avernusalex/enki.git` into a temporary directory and installs
from that checkout. It writes `.enki/flow.lock` with the source commit and
copies the standalone updater to `.enki/sync_agent_flow.py` in the target
repository.

### Upgrading from 0.1.25

Upgrade the CLI before preparing linked worktrees with the new cache. The
archive still uses format 1. Archives containing both Coordinator helpers
require reader generation 2. A 0.1.25 reader cannot load the extended file
list. The current reader also accepts original archives without a reader
declaration.

With an approved local Enki checkout in `SOURCE` and your Git project in
`TARGET`, use the current installer directly.

```sh
python3 -B "$SOURCE/scripts/sync_agent_flow.py" "$TARGET" --source-dir "$SOURCE"
```

If you started the transition with the installed **0.1.25** standalone
updater, it can replace its own file and exit successfully while leaving the
two new helpers uninstalled. Keep the same source revision. Verify the
replacement and complete a second pass before starting an agent.

```sh
cmp "$TARGET/.enki/sync_agent_flow.py" "$SOURCE/scripts/sync_agent_flow.py" &&
  python3 -B "$TARGET/.enki/sync_agent_flow.py" "$TARGET" --source-dir "$SOURCE" &&
  cmp "$TARGET/.enki/process_context.py" "$SOURCE/src/enki/process_context.py" &&
  cmp "$TARGET/.enki/runtime.py" "$SOURCE/src/enki/runtime.py"
```

If comparison fails, inspect the selected source and use the current
installer directly. After an interrupted publication, repair the primary
checkout from that source before preparing any dependent worktree. Finish
an already running process with its original frozen helpers.

Maintainers regenerate the portable updater from the package sources with
`PYTHONPATH=src python3 -B -m enki.standalone --write`. Run the same command
with `--check` to verify its contents and the process definitions against
the role catalogs. Keep both checks in the release workflow when changing
the matrix renderer or installed helpers.

### Standalone installation

From an existing Enki checkout without installing the CLI:

```bash
python3 scripts/sync_agent_flow.py /path/to/target/repo
```

First install without a local checkout:

```bash
cd /path/to/target/repo
python3 -c "import urllib.request, runpy, sys, tempfile, pathlib; p=pathlib.Path(tempfile.mkdtemp())/'sync_agent_flow.py'; p.write_bytes(urllib.request.urlopen('https://raw.githubusercontent.com/avernusalex/enki/main/scripts/sync_agent_flow.py').read()); sys.argv=['sync_agent_flow.py','.']; runpy.run_path(str(p), run_name='__main__')"
```

After that, update from inside the target repository:

```bash
enki update
```

Install or update from a specific Enki ref:

```bash
enki update --ref v0.1.0
```

Preview changes without writing:

```bash
enki install --dry-run
```

By default the script installs `flows/agent-pipeline/templates` into the target
repository and creates a backup copy of any overwritten file under
an operation-specific directory under `.enki/backups/`. Two updates in the
same second keep separate backup copies.

Install and update also add Enki-managed paths to the target repository's local
`.git/info/exclude`, so agent definitions and `.enki/` support files remain
local by default instead of appearing as files to commit in the target project.

`docs/llm/audit/**` and `docs/llm/ops/**` files are versioned seed templates.
Audit templates store repository evidence by category: product, codebase,
architecture, code health, quality, dependencies, security, operations,
documentation, risks, and questions. Ops templates store normative build,
deploy, runtime, secret, rollback, and verification rules.

Enki creates missing audit/ops templates, but once a target repository edits
them with project-specific answers, later updates skip those local files. If
Enki ships a different `Template-Version`, the new template is written to
`.enki/reference/<flow>/<path>` so the Coordinator can ask the user whether and
how to merge it. References are tracked in
`.enki/reference/<flow>/.manifest.json` so a manual `enki update` before a
Codex/Coordinator session still leaves a pending decision for the next session.
After the user decides to merge, skip, or keep the local file, acknowledge the
reference:

```bash
enki references acknowledge . docs/llm/audit/README.md
```

The fallback updater supports the same state without an installed `enki`
command:

```bash
python3 .enki/sync_agent_flow.py . --ack-reference docs/llm/audit/README.md
```

Once acknowledged, unchanged references do not prompt again. A later template
change rewrites the reference and makes it pending again.

## Building role prompts

Edit [role sources](flows/agent-pipeline/roles) and
[shared prompt blocks](flows/agent-pipeline/shared-prompts) in the Enki checkout.
The build expands includes into the three native adapter formats before
distribution. The installers consume the checked-in, self-contained prompts.

Run `uv sync --dev` once. From the repository root, regenerate the adapters and
verify the result before updating any target.

```bash
uv run --dev python -B scripts/build_prompts.py --write
uv run --dev python -B scripts/build_prompts.py --check
uv run --dev python -B scripts/check_agent_parity.py
```

See the [flow authoring guide](flows/agent-pipeline/README.md#building-role-prompts)
for include syntax, ownership of metadata and compatibility.

Run development-only role evals:

```bash
python3 scripts/evaluate_agent_responses.py list
python3 scripts/evaluate_agent_responses.py score \
  --role architect \
  --run-id 0.1.1-golden \
  --version 0.1.1 \
  --responses-dir evals/agent-role-evals/architect/golden
```

The eval scorer records both quality and token economics, so prompt changes can
be compared by score, total tokens, and score per 1k tokens.

For Enki development, install from the local checkout instead of GitHub:

```bash
python3 scripts/sync_agent_flow.py /path/to/target/repo --source-dir /Users/avi/repos/enki
```

## Initialize a project coordinator

Use an Enki build with `project init` to create a directory shared by Codex and Claude Code.
The directory can live next to the component repositories.

```sh
enki project init ~/repo/idp-coordinator
cd ~/repo/idp-coordinator
```

Open a new Codex or Claude Code chat in that directory. Both clients read the
same coordinator instructions. Ask the coordinator to remember or recheck a
claim. It stores the knowledge locally in `.enki/project.sqlite3`, so it can
retrieve it in a later chat. For example, ask “Remember how the CLI obtains
the user status and save the API file that proves it.”

The chat uses these terminal operations to store and inspect evidence:

```sh
enki project knowledge set user-status --root . \
  --claim 'The user payload includes status' \
  --repo ../idp-api --source src/status.py
enki project knowledge list --root .
```

Evidence records include the repository, source path, observed Git revision and
file digest. A changed revision, changed content or missing source marks the
record stale. The coordinator rechecks task-relevant claims against the
component before relying on them. Repeating initialization preserves the
stored knowledge and generated instructions.

### Deliver a goal across projects

Open the coordinator directory in Codex or Claude Code. Give it a user-visible
goal and identify the repositories it may change. The chat can register
components, inspect dependencies, clarify missing product requirements, and
prepare an independent acceptance check. Explicitly say “decide the technical
scope across these projects yourself” to delegate this goal. Keep reference
projects read-only. The coordinator guide in `.enki/PROJECT.md` is installed
by `enki project init`; run it again to upgrade an existing workspace.

For example, with the primary checkouts already registered in local Orca and
updated with Enki, configure the writable components and a reference repository:

```sh
enki project component set api --repo ../directory-api --root .
enki project component set cli --repo ../directory-cli --depends-on api --root .
enki project component set contract --repo ../directory-contract --access read --root .
enki beads-orca configure --root ../directory-api --component api --tracker ../board --base-branch main --coordinator "$PWD" --runtime codex
enki beads-orca configure --root ../directory-cli --component cli --tracker ../board --base-branch main --coordinator "$PWD" --runtime codex
```

The chat records the goal, its acceptance criteria, component tasks and a
reviewed verifier. The CLI exposes the same operations:

```sh
enki project goal create --root . --file goal.json --delegate-scope
enki project goal confirm directory-status --root .
enki project start --root .
enki project goal status directory-status --root .
```

The confirmed goal pins the verifier and repository revisions. Run
`enki project run --once --root .` to reconcile one pass. A managed card
carries one component and links to the original goal. A scope request records
the technical proposal, evidence, work involved and the smaller alternative.
The project coordinator publishes required follow-ups or returns the product
question to the owner. Workers can read a ready decision from their original
checkout. The coordinator records that receipt and skips a later notification
for the same decision. Reopen the coordinator chat to inspect questions,
decisions, child runs, candidate Git revisions and the joint verification.
Integration into protected branches and deployment follow each project's
normal release process.

## Select the repository memory mode

Start the local memory pilot with Docker Compose from the Enki repository.

```sh
docker compose -f evals/shared-state-pilot/compose.yaml up -d --wait
```

The pilot binds to loopback and runs without authentication. A new database
applies `schema.sql`, `gateway.sql`, `repository.sql`, and `catalog.sql` in order.
For an existing pilot database, back it up and apply only the missing scripts
in the same order.

Set your default PostgREST server from any directory. The address is stored in
the user-level Git config under `enki.memoryurl`.

```sh
enki memory server set http://127.0.0.1:17421
enki memory server show
```

Then opt in from each Git checkout. Clones connected to the same memory server
and configured with the same Git remote use the same project ID.

```sh
enki memory use external
enki memory status
enki memory recall --all-branches
enki memory context T-001
```

Clones using the default server resolve its current address on each invocation.
Use `enki memory server unset` to remove the user default. Use `--url` with
`enki memory use external` to pin this clone to a specific server. Existing
connections configured with `--url` keep their pinned address. To switch a
pinned clone to the default server, run `enki memory use external` again and
include `--project` or `--remote` if you originally used one.

Enki uses the first configured fetch URL of `origin` from local Git config.
It hashes the remote identity with SHA-256. Git URL rewrite rules, branch
names and commit SHAs do not enter the calculation. Standard HTTPS and
`git` user SSH addresses on `github.com` and `gitlab.com` share an ID for
the same repository path, with or without a terminal `.git` suffix.
[GitHub remote URLs](https://docs.github.com/en/get-started/git-basics/about-remote-repositories) ·
[GitLab remote URLs](https://docs.gitlab.com/user/project/repository/mirror/troubleshooting/#invalid-url)

For other servers the identity includes the transport, non-default port,
SSH login when specified, and case-sensitive path. Use the same configured
remote across clones or select a shared project ID explicitly when your
server offers multiple URLs for one repository.

Use `--remote upstream` to choose another remote. Use `--project my-project`
to connect to an existing ID in the shared store or work without a network
remote. The two options are alternatives. When a repository moves to another
host or path, reuse its previous ID with `--project` to connect new clones to
the same memory.

The mode, project ID and any pinned URL live under `enki.memory` in the clone's
local Git config. This selection survives a restart, branch switch, remote
change and `enki update`. Enki resolves the Git remote when running
`memory use external`. Linked worktrees share the selection. A new clone starts
in local mode. Use `enki memory use local` to switch back.
`recall` and `context` make live API requests and report connection failures.
`recall` includes the current branch and project by default.

Coordinator sessions consult this setting before planning. External mode uses
shared tasks, milestones, branch/run handoffs and repository knowledge.
The installed `.enki/tasks.py` selects the same backend for CRUD and execution
transitions. Both installers ship `.enki/memory.py` and its queue helper for
direct use. When an older CLI only updates the
templates, run `python3 -B .enki/sync_agent_flow.py .` against the same Enki
source to install the helper, then use `python3 -B .enki/memory.py` with the
same arguments as `enki memory`.

### Import a clone and continue during an outage

After enabling external mode, import each contributor's local snapshot:

```sh
enki memory import --dry-run
enki memory import
enki memory records milestone
enki memory records state
```

The import includes task history, milestone Markdown, `STATE.md` and the
repository knowledge selected by `memory export`. Add `--coordinator PATH`
to include evidence-backed coordinator claims. PostgreSQL allocates shared
task numbers and retains source aliases. Identical task snapshots merge;
independent tasks with the same local number each get a shared number.
Imported active attempts are parked as blocked with the original history
retained, and can be claimed as new shared runs. Source tasks whose milestone
is missing are preserved in `memory records archive` for reconciliation.

Use `enki memory put milestone docs/llm/milestones/01-build.md --file spec.md`
for a milestone and `enki memory put state main/run-id --file handoff.md` for a
handoff. `memory put adr`, `memory put experiment` and `memory put finding`
publish knowledge from a file, with optional branch scope and disposition.
Approve ADRs with `memory approve-adr`. Pass `--expected` with the current
version on updates. For a live
evidence-backed claim, `enki project knowledge set` uses external memory if its
component repository has selected that mode. `enki project knowledge list --repo
PATH` reads that component's claims.

The client saves every outgoing write and its exact payload in the Git common
directory before attempting HTTP. A temporary outage returns `queued` and
the task helper can use cached records and pending edits. A queued claim is
provisional. A background retry process drains the queue when the server
returns on macOS and Linux. The next Enki operation and `enki memory flush`
also retry pending writes. `enki memory queue` shows conflicts with their
original payload. `enki memory discard OPERATION` retains a rejected write
and its dependent edits in the journal and allows a fresh write based on the
server version. Queue records remain bound to the URL and project at enqueue.
Repeating an export behind an unresolved conflict on the same document
reports the conflict. Inspect the blocking operation before retrying.
Confirmed task aliases remain usable from the offline cache even when a
merge leaves the task version unchanged. An import from a prepared linked
worktree uses the shared local task store and its parent milestones.

### Read project memory at the right depth

`enki memory projects --query billing` lists matching project names and IDs
on the memory server. Existing projects are discoverable by ID. Publish a
reference profile to add a searchable name and answers about the project.

| Request | Server response |
| --- | --- |
| `enki memory profile` in an external checkout | `work` with shared tasks, milestones, branch handoffs and applicable knowledge. Use `--limit` to adjust the preview. |
| `enki memory profile billing` for a declared dependency | `integration` with the contract for the declared release. Use the dependency name when several releases of a provider are linked. |
| `enki memory profile "Billing CLI" --level reference` | `reference` with the published Markdown card and its source revision. It works outside Git using the user's default server. |

Without `--level`, Enki chooses from the checkout binding, dependency names
and published project names. From a bound checkout a dependency name takes
priority for automatic and integration queries without an explicit release.
Use the project ID with `--level reference` for a direct reference lookup.
To inspect an exact contract for a project ID, run `enki memory profile
PROJECT_ID --level integration --version 1.4.0`. A missing release is
reported explicitly.

Publish both Markdown inputs from the provider's external checkout:

```sh
enki memory profile-publish reference --name "Billing CLI" --file reference.md
enki memory profile-publish integration --version 1.4.0 --file integration-1.4.md
```

In the consumer's checkout, link the provider ID shown in the catalogue to
the exact release used by the consumer:

```sh
enki memory dependency billing --project PROVIDER_ID --version 1.4.0 --source lock.txt
enki memory profile billing
```

Provide a repository-relative `--source` when the dependency is documented in
a manifest or lockfile. Use `--expected` with the current record version to
update a card, contract or link. Profile writes use the durable memory queue
and keep the exact version, contents and destination during retries. The three
levels shape retrieval in the unauthenticated pilot.

### Export local project knowledge

From a clone in external mode, preview the selected files and then upload them
to the configured memory project.

```sh
enki memory export --dry-run
enki memory export
```

By default this exports repository decisions from `docs/llm/decisions/*.md`,
audit documents from `docs/llm/audit/*.md`, and `docs/llm/tech-debt.md`.
Selection skips empty documents, shipped Enki protocol decisions in installed
projects, and placeholder templates. Use `--file path/to/notes.md` to replace
the default Markdown selection. Repeat `--file` for several documents. Use
`--coordinator /path/to/coordinator` to add SQLite claims from `enki project
knowledge` for the current checkout. Claims with stale evidence appear as
skipped in the summary.

The server stores exported content as project findings. Markdown body text
preserves the original decision, evidence, and any status recorded in the
document. The record includes the relative source path, Git HEAD and a SHA-256
fingerprint. When the bytes differ from HEAD, the source marks them as a
worktree snapshot. The first export creates the record, a repeat with the same
content reports `unchanged`, and a different existing record yields
`conflict`. For SQLite claims, equality also includes the recorded evidence
and Git revision. Conflicts and failed requests return exit code 2 with per-source
results. A temporary outage saves the remaining entries as `queued`; the replay
uses the captured contents even if the source files change.

### Complete a shared task from a published branch

The PostgREST pilot can require a list of knowledge record IDs when it creates
a task. The shared completion operation saves those results and closes the
active run in the same PostgreSQL transaction. Prepare a JSON request with
`run_key`, `event_key`, `expected` (task version), `detail`, `verification`
and an optional `publications` array. Use the same event ID and payload when
retrying a request with an uncertain result.

```sh
enki memory complete result.json --published-ref refs/heads/my-branch
enki memory approve-adr ADR-032 --expected 1 \
  --approval-ref 'Review protocol 42' --approver 'Project owner'
```

Completion requires the active run's branch. The CLI checks that the worktree
is clean and its HEAD matches the branch tip on the trusted Git remote
(`origin` by default, configurable with `--remote`). Send the recorded approval
separately when a proposal becomes an active ADR.

## Project layout and semantic boundaries

Enki does not require application code in `src/` or tests in `tests/`.
Project-owned `docs/llm/ownership.toml` declares application source, tests,
test support, manifests/build configuration, deployment/IaC, documentation and
agent configuration. These are responsibility categories, not directories.
`audit/codebase.md` records evidence; `boundaries.md` defines the normative schema
and role ceilings. Unknown or overlapping categories deny writes.

The installed ownership file is an unversioned seed: install creates it if
absent; update preserves it byte-for-byte. The default is a compatibility example
for existing src/tests projects with test/support exclusions. Review it against
repository evidence before using a different layout. No application files move.

For Go colocated tests, review and adapt the relevant rules, retaining other
project-specific classifications:

```toml
schema_version = 1

[[rules]]
category = "application_source"
include = ["cmd/**/*.go", "internal/**/*.go", "*.go"]
exclude = ["**/*_test.go", "internal/testutil/**"]

[[rules]]
category = "tests"
include = ["**/*_test.go", "integration/**", "e2e/**"]
exclude = ["internal/testutil/**"]

[[rules]]
category = "test_support"
include = ["internal/testutil/**"]
```

`internal/testutil/` is an example chosen by this project, not an Enki standard.
Ordinary `.go` helpers there belong to Test-writer, not Developer or Fixer.
`**/*_test.go` includes module-root tests. Another ecosystem can declare adjacent
`*.test.ts` / `*.spec.ts` files and its own helpers using the same categories.
Shared setup/support must be excluded from broad source/tests rules and declared
positively as test_support. Rules have no order-based priority.

Planner supplies exact paths and category/domain per invocation. Permission is
the intersection of classification, immutable role limits and that plan; adding
a forbidden path to the plan never grants permission. Senior Developer owns
application dependency changes, including test dependencies. Junior roles retain
their stricter source-only or tests-only constraints; junior Test-writer cannot
change test support. IaC tests/manifests use a separate domain and chain.

Coordinator runs the installed standalone checker with Python 3.11+, even when
no system enki package is installed:

```bash
python3 .enki/boundary_guard.py check --root . --plan /private/tmp/enki-plan.json --path internal/httpapi/handler.go
python3 .enki/boundary_guard.py snapshot --root . --plan /private/tmp/enki-plan.json --output /private/tmp/enki-baseline.json
python3 .enki/boundary_guard.py audit --root . --plan /private/tmp/enki-plan.json --snapshot /private/tmp/enki-baseline.json --snapshot-sha256 <recorded-sha256>
```

Use an OS-appropriate protected location outside the checkout for plan and
baseline, with the recorded SHA outside delegated writable state. See the
[full plan/JSON contract](flows/agent-pipeline/templates/docs/llm/boundaries.md).
Serialize writers for the entire baseline interval. Audit includes untracked and
ignored files, index and worktree changes, both rename endpoints and changes to
already-dirty files; untouched preexisting edits are not attributed to the role.
Do not automatically restore/delete files from a cumulative HEAD diff.

The guard is a preflight and post-execution acceptance gate, not a per-role OS
sandbox. Codex agents inherit host containment; obsolete per-directory profiles
have been removed. Claude/OpenCode tool permissions are additional controls and
are not semantic file classification. Enki does not translate ownership globs
into vendor permission rules or grant both roles an entire mixed package tree.
Actual prevention before each write requires separately verified mediation.
The guard observes persisted state, not transient reverted writes or external
side effects; run it from trusted bytes and retain native sandbox/approvals.
Build/test caches should be redirected outside the checkout or explicitly
classified and approved. No silent ignored-file exemption exists.

## Automatic command reports

Every registered chat command (`enki full`, `fix`, `code`, `plan`, `iac`, `audit`, `sync`, `task`, `review`)
automatically records a run and ends with an interactive local report, including
failed outcomes and clarification pauses. No separate report request is needed.
The report opens with a run overview, human-readable time, a shared timeline,
separate uncached/cached input and output, model/effort, Coordinator shares,
filtering, sorting and safe agent details. Coordinator seals the measurement
before rendering; report generation/publication are excluded.

Both installers ship `.enki/run_report.py`; run state lives in `.enki/runs` and
survives updates. Offline HTML and an embeddable fragment need no server or
visualization skill. Codex has a native local metadata adapter; other clients
retain real journal timings and explicit unavailable token coverage. These are
runtime counters, not monetary billing. A dated offline catalog adds separate
Standard Codex-credit estimates and an explicitly hypothetical Standard/Short
API-price comparison. Unknown rates and partial telemetry stay labelled;
estimates do not establish actual charges or subscription-limit consumption.
Protocol, metric definitions and CLI examples:
[`reporting.md`](flows/agent-pipeline/templates/docs/llm/reporting.md).

Use `enki update /path/to/project --source-dir /path/to/enki` to update a target
from a local Enki checkout. The Enki source repository also uses its own
checkout for bootstrap.

### Export telemetry from an existing project

Run this terminal command with Enki 0.1.25 or later. Choose a new output file.
Projects with compatible local run journals need no update or rerun.

```sh
enki telemetry export /path/to/project --output ~/enki-metrics.jsonl
```

The exporter reads the selected project's local `.enki/runs` collection offline. It
reads run state and sealed snapshots only. It never scans chat sessions, runs
project code or uploads data. Use a stable local collection and a destination
outside it on a filesystem that supports hard links. Symlinks and existing
destinations are rejected. The output is private to the current user.

Each UTF-8 JSON line describes one run. Schema version 1 uses `project` 1 and
a one-based `run` number local to this file. It includes `flow`, `runtime`,
`status`, the latest cumulative `epoch`, `duration_ms`, `tokens`, `coverage`
and an ordered `invocations` list. Invocation `index` and `parent` refer to
zero-based positions in that list. A null parent identifies the coordinator.
Rows include role, model, effort, status, duration, coverage, token counters,
finding count and `estimates` in Codex credits and API Standard/Short USD.

- Run duration measures active coordinator time across sealed epochs. Gaps
  between epochs are excluded. Adding child durations counts overlapping
  work twice. Cached input and reasoning output are already part
  of input and output respectively.
- Coverage is `measured`, `partial` or `unavailable`. Partial totals include
  known values only. Missing measurements and unknown prices stay null.
  Estimates use the exporting CLI's rate table and are separate from billing.
- The exporter replaces unknown roles with `other` and unknown models and
  efforts with null. It leaves out free text, raw identifiers, paths and
  absolute timestamps. Review metrics before sharing them since timing and
  usage patterns can still reveal activity.

The command prints counts for exports, coverage, running directories,
duplicates and invalid inputs. Running directories are skipped. Copies of
the same run contribute only the highest valid epoch. Conflicting snapshots
at that epoch exclude the run. Exit 0 means at least one run was exported
without invalid inputs. Exit 2 can leave a valid subset when some entries
are invalid. No empty file is published.

## Local corrections with `enki fix`

In chat, use `enki fix <problem>` for a bounded local bug, typo or small
non-deployment configuration/documentation correction with known expected
behavior. Ordinary actionable requests such as "исправь вот это" use the same
suitability rules; they do not automatically start `full`.

Coordinator investigates and records a short exact-path plan, optional Test-writer
adds missing regression coverage before implementation, Developer implements,
independent Reviewer reviews, then Coordinator runs the planned checks and
publishes the shared report. Existing regression coverage can be reused with a
reason; non-executable changes use direct checks. Documentation remains with its
authorized author. No Planner, milestone file or separate Validator is required.

For free-text fixes, new features require a workflow change. Selected persisted
tasks may use the shortened flow for bounded small features. Public contract
changes, migrations, IaC, deployment or unbounded work always require a proposed workflow change and the user's decision. `fix` preserves
role permissions, the `code-only` guard phase, junior limits and reporting;
compute modes follow the enabled registry in modes.toml, with omitted/default
preserving pipeline defaults. This is a chat command,
not a new installer CLI subcommand.

## Persistent tasks

In chat, `enki task create <description>` creates a standalone task;
`enki task create milestone 01 <description>` links it to an existing milestone.
Use `enki task list`, optionally `milestone 01` or `all`, and
`enki task delete T-001` for soft deletion with retained history.

Choose execution separately: `enki fix T-001`, `enki full T-001`,
`enki code T-001`, `enki plan T-001` or `enki iac T-001`. No task run/bare task-ID command executes
implementation. A task can be a bounded small feature or correction; larger or
infrastructure work still needs the appropriate chosen flow. Task creation never
starts implementation; plan does not mark a task done. Completion requires review
and verification. Completing children never automatically completes a milestone.

Task records live in `docs/llm/tasks/`, are owned by the project and survive Enki
updates. Both installers ship `.enki/tasks.py` for deterministic local management;
chat commands are interpreted by Coordinator, not new installer CLI subcommands.
See [task contract](flows/agent-pipeline/templates/docs/llm/tasks.md).

## Saved-task implementation with enki code

Use `enki code T-001` in chat for a saved bounded feature, behavior change,
refactor or fix. It accepts a saved task ID only. Coordinator prepares a short
exact-path plan, Test-writer adds missing/changed coverage when needed before
source changes, Developer implements, independent Reviewer reviews and Coordinator
runs the planned checks before marking done. Existing sufficient tests can be
reused with a reason. No Planner, Architect or separate Validator is invoked.

Reports and task history record code; boundary plans retain code-only. Parent
constraints, junior limits, review and evidence requirements remain. Application
architecture/public-contract/migration-source concerns produce a warning and
Continue code / Switch full choice; the informed user choice is honored. Unknown
or unbounded requirements and actual IaC/deployment/runtime permissions remain
separate constraints. No automatic switch or task/spec creation occurs. Compute
modes follow modes.toml; omitted/default preserves pipeline defaults. The existing
full milestone code-only chain retains its own choreography.

## Run a Beads queue through Orca

Each registered Git checkout can opt into a component on a local Beads tracker.
Cards can be created from Beads Board for Orca, `bd` or other tools writing to
that tracker. To view a separate tracker in Beads Board, add the tracker folder
to Orca and select its exact path in the board’s project picker. Enki uses local
task storage and the Codex agent in Orca. The integration was tested on macOS with
Beads 1.3.2 and Orca 1.4.304. For concurrent access from the board and automation,
use a Dolt server on the same host.

Register each primary checkout in Orca, install the Enki CLI and run
`enki update` in the checkout to prepare its worktree source. Give each
`component:<slug>` on the tracker one owning Git repository on this host.

```sh
enki beads-orca configure --root /path/to/catalog \
  --tracker /path/to/beads-tracker --component catalog --base-branch main
```

Use `--bd` and `--orca` to select absolute executable paths if the scheduler and
terminal have different PATH entries. Add `agent-ready` and exactly one
`component:catalog` label to a bounded application card. Write the task
contract in its description and acceptance criteria. Beads selects eligible
cards in its native priority order and respects dependencies. Severity labels
such as `severity:S3` remain available for board filters.

`enki beads-orca run --root /path/to/catalog` performs one pass. It can start one
worker or synchronize an existing attempt. The `status` command with the same
`--root` shows the current attempt or latest result. The binding and attempt
record live in the repository's common Git directory and survive
`enki update`.

### Schedule the queue

Create an Orca automation in an existing control workspace for the checkout.
Use absolute paths so the automation can find the same Enki CLI and repository.

```sh
orca automations create --name 'Catalog Beads queue' \
  --workspace path:/path/to/catalog --provider codex --trigger '*/5 * * * *' \
  --precheck '/path/to/enki beads-orca precheck --root /path/to/catalog' \
  --prompt 'Execute this exact command and report its JSON output: /path/to/enki beads-orca run --root /path/to/catalog' \
  --disabled
```

Resolve any first-run Codex account, workspace or hook prompts in both the
control workspace and worker environment before enabling unattended runs.
Test one pass, then enable the schedule. The read-only precheck exits zero when
there is work to do and skips an idle queue. Orca's manual **Run now** bypasses
the precheck. `run` checks the binding and the queue again before claiming a
card. [Orca scheduled automations](https://orca.dev/docs/cli/automations)

### Review results and recover an attempt

Enki launches the work in its own Orca worktree with the installed `code`
Coordinator profile. When the saved task is verified and its matching report
is published, Enki records the verification and report path on the Beads card
and closes it. A blocked card carries the reason. The changes are available in
the worktree for review and integration. If another card depends on those
changes in the shared base, use a Beads integration card as a blocker and close
it after checking the base.

For a held attempt, pause the automation and use the IDs and reason in `status`
to inspect the card, worktree and agent. Resume the known Enki `code` run in
that worktree when it has paused. If a launch reply was lost, verify which
agent exists before acting. Enki keeps the reservation while its identity is
uncertain. To explicitly requeue a resolved card, reopen it, clear its assignee
and confirm that it still meets the `agent-ready` card contract.

If an assignment is stuck in `claim`, use `status` to identify the current
`attempt_token`. For a lost response **after** assignment, use the normal
`run` path to reconcile the owned card. Only the binding operator who has
independently verified that the request was never submitted and no operation
is outstanding can clear an interrupted reservation locally.

```sh
enki beads-orca recover-claim --root "$ROOT" --attempt "$TOKEN" \
  --confirm-not-submitted --evidence "$REFERENCE"
```

Supply a nonempty reference to that evidence, without secrets. An empty
queue or a timeout is insufficient. The command checks the current binding
and ownership under the queue lock and records the recovery locally. It
does not issue a new claim. The next normal pass can select work again.

## Compute modes

Enki chat flows accept `mode efficient`, `mode balanced`, `mode quality` and
`mode max` immediately after the command, for example `enki code mode efficient
T-001` or `enki full mode max T-001`. Omitted mode resolves to default, and
default selects balanced for every pipeline (equivalent to explicit mode balanced). cost-efficient was renamed to efficient; fast remains disabled.

Three installed TOML catalogs define role profiles, enabled modes and pipeline
defaults. See `docs/llm/model-selection.md` for native host application, main-chat
handling and validation. These are chat Coordinator instructions, not new flags
for the terminal installer; unsupported native settings never silently fall back.

## Security Reviewer

Enki includes security-reviewer for explicitly requested project/change security
reviews and verification of findings. It is read-only in the repository, returns
confirmed findings separately from hypotheses and reports scope coverage. It can
be an optional check in existing execution/audit flows; it does not automatically
run in every pipeline. Standalone review sec/full explicitly requires it. Coordinator
routes remediation and authorized documentation writes. See the role registry and
pipeline.md for the scope, scratch and review-loop rules.

The installed boundary guard must also recognize security-reviewer. Use a current
installer/updater; older globally installed CLIs may refresh templates without
refreshing runtime helpers. For an unreleased local checkout, run its current
scripts/sync_agent_flow.py with the target and --source-dir explicitly. Do not
bypass an unknown-role guard error.

## Project review

These are standalone chat commands, separate from implementation workflows:

```text
enki review code
enki review sec
enki review full
enki review mode quality full
```

code reviews the whole project's development practices, language idioms and
maintainability; sec performs deep security analysis; full runs both analyses,
all discovered test suites and measured coverage/gap analysis. Omitted mode uses
balanced. Reports distinguish findings, test failures and incomplete checks;
unavailable required suites or coverage never count as a complete full review.
There are no automatic fixes, task completions or release approvals. The common
mode goes before the subtype. Use a current enki update to install both managed
instructions and the reporting helper; these are not terminal installer commands.
