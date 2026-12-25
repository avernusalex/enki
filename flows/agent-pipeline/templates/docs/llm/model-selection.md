# Model profiles and modes

This file and the three TOML catalogs are Enki-managed. `enki update` installs
and refreshes them. Make policy changes in the Enki source repository.
They govern compute selection, never role permissions or workflow gates.

## Editing model assignments in the Enki source repository

Edit only `flows/agent-pipeline/model-matrix.toml` for model IDs and reasoning
efforts. The `models` table maps aliases to provider IDs. Each role has
`efficient`, `balanced`, `quality` and `max` bindings of the form `alias:effort`.
An omitted OpenCode binding inherits Claude's effort and adds the `anthropic/`
prefix to its model ID. An explicit `opencode` binding uses its exact model ID.
The generated `default` profile copies `balanced`. Both are the native baseline.
Mode routing and pipeline overrides remain separate from model assignments.

From the Enki source checkout run these commands to refresh and verify the
distribution templates before publishing. The third command refreshes the
installed copies in the source checkout.

```sh
python3 -B src/enki/model_matrix.py --write
python3 -B src/enki/model_matrix.py --check
python3 -B scripts/sync_agent_flow.py . --source-dir .
```

The packaged and standalone installers also derive the installed catalog and
native metadata from the source matrix. Older source trees without a matrix
retain their existing catalog and adapters. Keep the generated files in the
distribution for older clients. Never edit generated assignments in a target
project. A running client may require a new session to pick up changed defaults.

## Catalogs

- `model-profiles.toml`: `schema_version = 1`, then
  `roles.<role>.profiles.<profile>.<runtime>` with only nonempty `model` and
  `effort` strings. Runtimes are `codex`, `claude`, `opencode`. Each registered
  role plus Coordinator has default, efficient, balanced, quality and max profiles.
- `modes.toml`: `schema_version = 1`, then `modes.<name>` with `enabled` boolean,
  nonempty `description` and a `profiles` role-to-profile mapping. Every enabled
  mode covers all registered roles plus Coordinator. `default` is an implicit alias for balanced and
  must not be a mode entry. A disabled mode may have an incomplete mapping.
- `pipeline-profiles.toml`: `schema_version = 1`, then
  `pipelines.<pipeline>.defaults` mapping every eligible role (including conditional
  roles) to a profile. Optional `pipelines.<pipeline>.mode_overrides.<mode>`
  overrides particular role profiles for that enabled mode in that pipeline.

These are configuration, not instructions executable from arbitrary task text.
Use a standard TOML reader (Python 3.11+ `tomllib`) rather than inventing a parser.
Reject unsupported schema versions, malformed values, unknown roles/runtimes,
permission or prompt fields in profiles, missing required role mappings and
references to nonexistent profiles. Effort is one of low/medium/high/xhigh/max;
validate actual model/client support separately. Unknown or ambiguous input is
an error, not permission to guess a fallback.

`full` is a command, not a separate profile table: select its actual code-only,
deploy-only or mixed pipeline before resolving defaults. `iac` remains explicit.
Other tables cover fix, code, plan, audit, sync, task and review.
The review table covers Coordinator, Reviewer, Security Reviewer and Validator;
code/sec/full are review subtypes, not separate compute pipelines. Required
roles follow the subtype; no optional role is launched merely by its binding. Selecting a profile
never invokes a role that the workflow does not already require or permit.
Security Reviewer is registered for explicit optional calls under pipeline.md;
its bindings exist only in eligible pipelines. Standalone review sec/full
explicitly requires the role. Unknown commands/subtypes follow commands.md.

## Chat syntax and enabled modes

The common chat syntax is `enki <command> [mode <name>] <arguments>`.
Examples:

```text
enki code mode efficient T-001
enki full mode max T-001
enki plan mode quality T-001
enki sync mode balanced
enki task mode efficient list
enki review mode quality full
```

For task management, mode comes before create/list/delete. These are chat
commands interpreted by Coordinator, not new terminal installer flags. `--mode`
is not an alias. Existing command/task/spec validation still applies.

Initial modes:

| Name | Enabled | Intent |
|------|---------|--------|
| default / omitted | implicit | Select balanced through pipeline defaults; identical to explicit mode balanced. |
| efficient | true | Cost-conscious role profiles; no junior promotion or fewer required checks. |
| balanced | true | Current working assignments, explicitly selected as a mode. |
| quality | true | Stronger reasoning and model profiles where configured. |
| max | true | Highest configured compute policy for the selected role and runtime. |
| fast | false | Reserved until complete latency-oriented profiles are supplied. |

`cost-efficient` was renamed, not aliased: reject it with
`mode 'cost-efficient' was renamed to 'efficient'`. An unknown name reports the
catalog's available modes; a known disabled name returns `mode '<name>' disabled`.
Neither silently runs default. To enable a new mode, supply complete profile
mappings and set enabled = true; disable one with enabled = false. Profiles are
policy intentions, not measured guarantees of cost, latency or security quality.

## Resolution before each invocation

1. Coordinator reads the catalogs at bootstrap. Parse mode before flow work;
   unknown/disabled/renamed modes fail before a run starts. A valid command/mode
   starts reporting under reporting.md before task/spec resolution.
2. Normalize an omitted mode to requested mode default, whose effective mode is
   balanced. Preserve requested and effective mode in the run context and STATE handoff. Resolve the
   command's actual pipeline and active phase. For full, omitted/default mode
   uses the selected pipeline's defaults; mixed uses its mixed table throughout
   both phases. Conditional roles resolve only if they are actually dispatched.
3. Select the role and its junior/senior variant under level-selection.md first.
   With omitted mode or mode default, take pipeline.defaults[role], which must
   match modes.balanced.profiles[role], and apply mode_overrides.balanced[role]
   if present. Balanced must be enabled: disabling it cannot silently pick another
   default. With an explicit enabled mode, take modes[mode].profiles[role], then
   apply that pipeline's mode_overrides[mode][role] if present. Thus omitted mode,
   mode default and mode balanced resolve identically, including overrides. Resolve model/effort from the selected
   role profile for the host runtime. There is no implicit cross-profile fallback.
4. Record pipeline, requested mode, role, profile, runtime and requested model/effort
   in the exact invocation plan's accompanying context, outside boundary_guard JSON.
   The guard schema and category/domain ceilings do not change. A stronger model
   has exactly the same role prompt, grants, scope, tests and review-loop limits.
5. Check that the host can actually apply both model and effort for this invocation.
   Use the host's documented native overrides or supported launch configuration;
   merely mentioning a model in a prompt does not apply it. Where Codex exposes
   spawn model/reasoning overrides, use a fresh invocation with the resolved role
   instructions and complete approved inputs; respect host context/fork restrictions.
   Claude/OpenCode use their supported model/effort options, subject to installed
   client/provider support.
   Do not rewrite shared adapter files in the checkout
   per invocation or create unregistered role variants to bypass profile support.
6. If the requested settings cannot be applied or are overridden by host policy,
   stop before dispatch and ask for supported client configuration or an explicit
   alternative. Never substitute a cheaper model or claim a profile was applied
   from configuration alone. This protocol supplies chat selection and catalogs;
   it does not add a terminal dispatcher or promise native overrides in every client.
7. Record requested mode/profile/model/effort in the existing invocation event
   summary; keep actual model/effort in the report's established fields only when
   confirmed by the host/telemetry. If unavailable, leave actual settings unknown.
   Do not invent journal fields or schema changes. On junior escalation or another
   invocation, resolve the new role again under the same requested mode.

Coordinator is the already-running main chat, not a dispatched subagent. Its
profile specifies requested/recommended session settings. Enki cannot assume it
can switch that session: compare against known actual settings; if different,
ask the user to switch the client setting or explicitly accept and record the
session deviation. sync/task may have only Coordinator and must not claim a model
switch merely because mode was parsed. Preserve an accepted deviation across
handoffs without repeated requests for the same known settings.

Pause/resume preserves the requested mode. If the user explicitly switches code
into full, carry forward an explicitly chosen mode and re-resolve for full's actual
pipeline. Omitted/default mode uses the new pipeline defaults. Never rewrite an
old report or an active attempt's command/identity; follow Code workflow choice.

## Validation and defaults

Every pipeline default selects balanced. The catalog profile named default is
retained only as the native baseline; it is not selected by implicit mode default
and is never a fallback for a missing mapping.

Native adapter metadata remains the installed default baseline. Catalog default
profiles must match it exactly for all three runtimes; Coordinator defaults match
the documented recommended session settings. The balanced profiles equal
that baseline; enabled efficient/quality/max profiles are explicit alternatives.
A profile does not change a prompt, add a stage or reduce checks.

Maintainers run:

```text
PYTHONDONTWRITEBYTECODE=1 uv run --dev python -B -m pytest -q -p no:cacheprovider tests/test_model_profiles.py
uv run --dev python scripts/check_agent_parity.py
python3 scripts/check_files_map.py
```

Catalog validation does not establish account entitlement, native option support
or measured quality. Live-host validation remains tracked in TD-008.
