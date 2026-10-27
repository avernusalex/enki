# enki

Enki is the canonical home for reusable agentic development flows.

Current development version: **0.1.14**.

This version pins role models and reasoning effort for Codex, Claude Code,
and OpenCode. See the model table in
[`pipeline.md`](flows/agent-pipeline/templates/docs/llm/pipeline.md#модели).
Dynamic reasoning selection is deferred to the next release.

The first bundled flow is `agent-pipeline`: a multi-agent milestone workflow
with synchronized role definitions for Claude Code, OpenCode, and Codex CLI.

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
`.enki/backups/<timestamp>/`.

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

Check that role prompts are synchronized across supported tools:

```bash
python3 scripts/check_agent_parity.py
```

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

Every registered chat command (`enki full`, `plan`, `iac`, `audit`, `sync`)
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

For this unreleased version, update a target using
`enki update /path/to/project --source-dir /path/to/enki`. The Enki source
checkout bootstraps from itself so remote `main` cannot replace unreleased work.
No publication or global CLI reinstall is implied by this change.
