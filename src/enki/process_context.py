"""Select installed Coordinator rules and requested native compute settings."""

import argparse
import json
from pathlib import Path
import re
import tomllib


DOCS = Path("docs/llm")
PIPELINE = DOCS / "pipeline.md"
COMMANDS = DOCS / "commands.md"
REPORTING = DOCS / "reporting.md"
MODELS = DOCS / "model-selection.md"
AGENTS = Path("AGENTS.md")
CATALOGS = tuple(DOCS / f"{name}.toml" for name in ("modes", "pipeline-profiles", "model-profiles"))
IMPLEMENTATION = frozenset({"fix", "code", "code-only", "deploy-only", "mixed", "iac"})
PROCESSES = IMPLEMENTATION | {"plan", "audit", "sync", "task", "review"}
APPLICATION = frozenset({"fix", "code", "code-only", "mixed"})
MILESTONE = frozenset({"code-only", "deploy-only", "mixed"})
SELECTS_TASK = IMPLEMENTATION | {"plan"}
SECURITY = IMPLEMENTATION | {"audit"}
REVIEW_ROLES = {
    "code": {"reviewer"},
    "sec": {"security-reviewer"},
    "full": {"reviewer", "security-reviewer", "validator"},
}
HOST_LAUNCH = {
    "codex": "Use native Codex subagent launch with the role instructions and approved inputs. Respect fork and override restrictions.",
    "claude": "Use native Claude Code Task/subagent selection and supported model and effort settings.",
    "opencode": "Use native OpenCode agent/Task selection and supported model options for the client and provider SDK.",
}
HEADINGS = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.+?)[ \t]*$")
FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")


def _catalog(root, relative):
    with (root / relative).open("rb") as stream:
        data = tomllib.load(stream)
    if type(data.get("schema_version")) is not int or data["schema_version"] != 1:
        raise ValueError(f"Unsupported schema in {relative}")
    return data


def resolve_profile(root, pipeline, role, runtime, mode="default"):
    """Resolve a requested profile from the selected pipeline and host catalogs."""
    if pipeline not in PROCESSES:
        raise ValueError(f"Unknown pipeline: {pipeline}")
    if runtime not in HOST_LAUNCH:
        raise ValueError(f"Unknown runtime: {runtime}")
    if mode == "cost-efficient":
        raise ValueError("mode 'cost-efficient' was renamed to 'efficient'")

    modes, pipelines, models = (_catalog(Path(root), path) for path in CATALOGS)
    effective = "balanced" if mode == "default" else mode
    try:
        mode_entries = modes["modes"]
        if "default" in mode_entries:
            raise ValueError("The default mode is implicit in modes.toml")
        if effective not in mode_entries:
            available = ", ".join(name for name, entry in mode_entries.items() if entry.get("enabled") is True)
            raise ValueError(f"Unknown mode '{mode}'. Available: default, {available}")
        selected = mode_entries[effective]
        if selected["enabled"] is False:
            raise ValueError(f"mode '{effective}' disabled")
        if selected["enabled"] is not True:
            raise ValueError(f"Malformed enablement for mode '{effective}' in modes.toml")

        config = pipelines["pipelines"][pipeline]
        default_profile = config["defaults"][role]
        selected_profile = selected["profiles"][role]
        if effective == "balanced" and default_profile != selected_profile:
            raise ValueError(f"Inconsistent balanced defaults for {pipeline}/{role}")
        profile = config.get("mode_overrides", {}).get(effective, {}).get(role, selected_profile)
        bindings = models["roles"][role]["profiles"]
        if selected_profile not in bindings or default_profile not in bindings:
            raise ValueError(f"Missing model profile for {pipeline}/{role}")
        compute = bindings[profile][runtime]
    except (AttributeError, KeyError, TypeError) as error:
        raise ValueError(f"Invalid or missing catalog entry for {pipeline}/{role}/{runtime}: {error}") from error

    if (
        not isinstance(compute, dict)
        or compute.keys() != {"model", "effort"}
        or not isinstance(compute["model"], str)
        or not compute["model"].strip()
        or compute["effort"] not in ("low", "medium", "high", "xhigh", "max")
    ):
        raise ValueError(f"Invalid model/effort in model-profiles.toml for {role}/{profile}/{runtime}")

    return {
        "pipeline": pipeline,
        "role": role,
        "runtime": runtime,
        "requested_mode": mode,
        "effective_mode": effective,
        "profile": profile,
        **compute,
    }


class _Context:
    def __init__(self, root):
        self.root = root
        self.files = {}
        self.slices = []
        self.headings = {}

    def read(self, path):
        if path not in self.files:
            body = (self.root / path).read_text(encoding="utf-8")
            if not body.strip():
                raise ValueError(f"Required material is empty: {path}")
            self.files[path] = body
        return self.files[path]

    def section(self, path, title):
        body = self.read(path)
        if path not in self.headings:
            offset, fence = 0, None
            headings = []
            for line in body.splitlines(keepends=True):
                line_text = line.rstrip("\r\n")
                marker = FENCE.fullmatch(line_text)
                if marker and fence is None:
                    if marker[1][0] != "`" or "`" not in marker[2]:
                        fence = marker[1]
                elif fence is not None:
                    if marker and marker[1].startswith(fence) and not marker[2].strip():
                        fence = None
                else:
                    heading = HEADINGS.fullmatch(line_text)
                    if heading:
                        headings.append((heading[2], len(heading[1]), offset, offset + len(line)))
                offset += len(line)
            self.headings[path] = headings
        headings = self.headings[path]
        indexes = [index for index, heading in enumerate(headings) if heading[0] == title]
        if len(indexes) > 1:
            raise ValueError(f"Ambiguous required section {title!r} in {path}")
        if indexes:
            index = indexes[0]
            _, level, _, start = headings[index]
            end = next((child[2] for child in headings[index + 1:] if child[1] <= level), len(body))
            section = body[start:end].strip().removesuffix("\n---").rstrip()
            if section:
                return section
        raise ValueError(f"Missing required section {title!r} in {path}")

    def add(self, path, title, *, excerpt=None):
        section = self.section(path, title)
        if excerpt is not None:
            section = excerpt(section)
            if not section:
                raise ValueError(f"Missing required rules in {path}, section {title!r}")
        self.slices.append(f"### {path.as_posix()} · {title}\n\n{section}")

    def required_sections(self, path, *titles):
        for title in titles:
            self.section(path, title)
        self.slices.append(f"Required reading at the relevant step in {path.as_posix()}: " + ", ".join(titles) + ".")

    def required_reading(self, *paths):
        for path in paths:
            self.read(path)
        self.slices.append("Required reading when the corresponding step applies: " + ", ".join(map(str, paths)) + ".")


def _command_context(context, pipeline, subtype):
    command = "full" if pipeline in MILESTONE else pipeline
    context.add(COMMANDS, "Registry", excerpt=lambda body: next(
        (row for row in body.splitlines() if row.startswith(f"| `{command}` |")), ""
    ))
    if pipeline in MILESTONE | {"plan", "iac"}:
        def trigger_excerpt(body):
            paragraphs = []
            for paragraph in body.split("\n\n"):
                if paragraph.startswith("Coordinator:"):
                    if pipeline in {"plan", "iac"}:
                        lines = paragraph.splitlines()
                        paragraph = "\n".join(line for line in lines
                                               if not line.startswith(("3. Определяет тип для `full`:",
                                                                       "4. Если реализация требует IaC,")))
                    paragraphs.append(paragraph)
                elif paragraph.startswith(f"Команда `enki {command}"):
                    paragraphs.append(paragraph)
            return "\n\n".join(paragraphs)

        context.add(PIPELINE, "Триггер", excerpt=trigger_excerpt)
    if pipeline == "review":
        context.add(PIPELINE, "Standalone project review", excerpt=lambda body: next(
            (row for row in body.splitlines() if row.startswith(f"| {subtype} |")), ""
        ))
    if pipeline == "task":
        context.add(DOCS / "tasks.md", "Chat commands")
        context.add(DOCS / "tasks.md", "Installed helper", excerpt=lambda body: "\n".join(
            line for line in body.splitlines()
            if line.startswith(tuple(f"python3 -B .enki/tasks.py {name} " for name in ("create", "list", "delete")))
        ))


def _host_context(context, runtime, role):
    def native_rules(body):
        if role == "coordinator":
            return next((paragraph for paragraph in body.split("\n\n") if paragraph.startswith("Coordinator is the already-running")), "")
        match = re.search(r"^5\. Check that the host.*?(?=^6\. )", body, re.MULTILINE | re.DOTALL)
        return match[0].strip() if match else ""

    context.add(MODELS, "Resolution before each invocation", excerpt=native_rules)
    context.slices.append(
        f"{HOST_LAUNCH[runtime]} Apply both settings before launch or ask for an explicit supported alternative. "
        "Report requested settings separately from confirmed actual settings. Re-resolve when the role changes."
    )


def _delegation_context(context):
    context.add(PIPELINE, "Обязательный gate каждой invocation")
    context.add(PIPELINE, "Ожидание агентов и проверок")
    context.required_reading(DOCS / "ownership.toml", DOCS / "boundaries.md")
    context.slices.append(
        "Use the authorized exact-path guard plan and role prompt. The host owns launch, operation identity and "
        "completion. A wait interval expiring leaves the status unknown. Audit after confirmed termination even "
        "on failure or interruption. Use the same handle to reconcile incomplete work."
    )
    context.slices.append(
        "For every delegated role use runtime prepare --brief TEXT with the approved case facts and evidence "
        "references from pipeline.md § Agent handoffs. Add --include-role unless the host confirms injection of "
        "the registered role prompt. Check the wait result and confirmed profile. Dispatch only assignment_path "
        "and assignment_sha256, instructing the selected role to verify SHA-256 and read those same bytes before "
        "acting, also verifying referenced evidence. Recover the same references with step without relaunching. "
        "Use the complete manual handoff only on hosts without shared private reads, omitting these flags."
    )


def _implementation_context(context, pipeline):
    phases = ("mixed", "code-only", "deploy-only") if pipeline == "mixed" else (pipeline,)
    for phase in phases:
        context.add(PIPELINE, phase)
    if pipeline in APPLICATION:
        context.add(PIPELINE, "Application verification plan")
        context.required_reading(DOCS / "level-selection.md")
    if pipeline in APPLICATION | {"iac"}:
        context.add(PIPELINE, "Test-dependency preparation")
    if pipeline == "code":
        context.required_sections(PIPELINE, "Code workflow choice", "Scope decisions for managed project tasks")
        context.slices.append(
            "Apply pipeline.md § Code workflow choice before architectural, substantial, public-contract or "
            "migration-source changes. Warn once and await Continue code / Switch to full. Honor the recorded "
            "choice. A switch seals the old code run as interrupted and starts a distinct full run. For verified "
            "managed tasks use § Scope decisions for managed project tasks and the bound request channel."
        )
    context.add(PIPELINE, "Glossary")
    context.required_sections(PIPELINE, "Agent handoffs", "Раунды")
    context.slices.append(
        "Include the approved contract, plan references and actual checks in the brief, plus prior finding IDs "
        "and responses for re-review. For file delivery the runtime supplies the implementation protocol, "
        "phase, round, source identity, attributed delta and audit summary. If automatic attribution is incomplete, "
        "verify the complete change against the candidate, plans and audits before supplying a private --delta FILE. "
        "Manual handoffs require the complete docs/llm/reviewer/implementation.md protocol and the same evidence, "
        "with diffs up to 6,000 UTF-8 bytes verbatim and verified references for larger diffs. "
        "Route findings only to the authorized author, then require another verdict. Round three findings escalate."
    )


def _ops_context(context, pipeline):
    ops = DOCS / "ops"
    if pipeline == "iac":
        path = ops / "iac.md"
        for title in (
            "IaC stack", "IaC source paths", "Disposable Target", "Allowed `iac-test-writer` commands",
            "Allowed `iac-developer` commands", "State backend", "Rollback path",
        ):
            context.add(path, title, excerpt=lambda body: body.partition("\n\nPossible ")[0])
        context.required_reading(path)
        audit = DOCS / "audit/iac.md"
        if (context.root / audit).is_file():
            context.required_reading(audit)
        else:
            context.slices.append("IaC audit evidence is unavailable at docs/llm/audit/iac.md. Resolve required project facts before starting.")
        context.slices.append(
            "Resolve required unset, missing or contradictory IaC facts before starting. Include ops/iac.md and "
            "the disposable target in IaC handoffs, and audit/iac.md for the test-writer when applicable. Read "
            "ops/iac.md § Preflight requirements and § Apply rules for an explicit real apply. Only DevOps "
            "with target, risk and artifact identity approval may perform it."
        )
    else:
        context.add(ops / "README.md", "Read order")
        context.add(ops / "README.md", "Template rules")
        context.slices.append(
            "DevOps receives the approved plan, applicable project ops rules and audit evidence, manifest/artifact "
            "paths and the exact operation, target and applicable risk approval. Use ops/README.md to find "
            "project-specific rules and confirm required project facts before changing deployment or runtime. "
            "Rollout requires an explicit request, prior independent approval of the deployment diff and "
            "the applicable ops authorization for the verified state. Validator runs fresh deployment and health checks."
        )


def _review_context(context, subtype):
    context.add(PIPELINE, "Inventory and readonly preparation", excerpt=lambda body: (
        body if subtype == "full" else body.partition("\n4. In full")[0]
    ))
    if subtype == "full":
        context.add(PIPELINE, "Execution and coverage")
    context.required_sections(PIPELINE, "Outcome and completion", "Agent handoffs")
    context.slices.append(
        "Follow pipeline.md § Outcome and completion. Report verified source, included scope, exclusions and "
        "evidence gaps. Missing required work gives INCOMPLETE. Return findings without automatic fixes or "
        "task lifecycle changes. For full, preserve test outcomes independently of completeness and coverage."
    )
    if subtype in {"code", "full"}:
        context.slices.append(
            "The runtime supplies Reviewer with the project protocol, marker review and selected subtype. "
            "For a manual handoff include the complete docs/llm/reviewer/project.md protocol, marker and subtype."
        )


def _report_context(context, command, runtime):
    context.add(REPORTING, "Start and persistence", excerpt=lambda body: body.partition("\n\nReplace")[0].replace(
        "--command full --runtime codex", f"--command {command} --runtime {runtime}"
    ))
    context.required_sections(REPORTING, "Pause, resume and interrupted work", "Final action and measurement boundary")
    if runtime == "codex":
        context.add(REPORTING, "Publish automatically", excerpt=lambda body: body.partition("\n\nThe report opens")[0])
    else:
        context.section(REPORTING, "Publish automatically")
        context.slices.append("Publish the offline HTML report_path and JSON snapshot_path as absolute local Markdown links.")
    context.slices.append(
        "Retain run_id and run_dir. Record invoke before snapshot and complete after audit with a fresh ID for "
        "every invocation. Record a pause and seal paused before a clarification or required choice. Resume the "
        "same run in a new epoch. Complete checks and task/state updates before sealing with finish as the "
        "last operational action. Publish the outcome and the report using the host format in reporting.md. "
        "Unknown telemetry remains unknown."
    )


def compile_context(root, pipeline, runtime, *, mode="default", role="coordinator", subtype=None, security=False):
    """Compile selected rules, required readings and profile for an installed process."""
    if pipeline == "review":
        if subtype not in REVIEW_ROLES:
            raise ValueError("review requires exactly one subtype: code, sec, full")
        if role != "coordinator" and role not in REVIEW_ROLES[subtype]:
            raise ValueError(f"Role {role} is not part of review {subtype}")
    elif subtype is not None:
        raise ValueError("Only review accepts a subtype")
    if security and pipeline not in SECURITY:
        raise ValueError(f"Explicit optional security review is unavailable in {pipeline}")

    profile = resolve_profile(root, pipeline, role, runtime, mode)
    context = _Context(Path(root))
    _command_context(context, pipeline, subtype)
    _report_context(context, "full" if pipeline in MILESTONE else pipeline, runtime)
    _host_context(context, runtime, role)
    if pipeline not in {"task", "sync"}:
        _delegation_context(context)
    if pipeline in IMPLEMENTATION:
        _implementation_context(context, pipeline)
    if pipeline in SELECTS_TASK:
        context.add(PIPELINE, "Task-selected execution", excerpt=lambda body: (
            body.partition("\n\nCoordinator starts the selected flow report")[0] if pipeline == "plan" else body
        ))
        context.required_reading(DOCS / "tasks.md")
    if pipeline in {"task", "sync"} | SELECTS_TASK:
        context.section(AGENTS, "New Session Bootstrap")
        context.slices.append(
            "Follow AGENTS.md § New Session Bootstrap for the selected memory backend. In local mode read "
            "docs/llm/STATE.md if present. In external mode use .enki/memory.py status, profile and records state, "
            "and records milestone or task context when needed. Resolve any pending clarification. Report failed "
            "reads and keep dependent conclusions provisional."
        )
    if pipeline == "sync":
        context.slices.append(
            "Write the handoff in the selected backend (STATE.md or memory put state with the current version "
            "and branch/run key). A queued write is durable locally and pending on the server."
        )
    if pipeline in {"deploy-only", "mixed", "iac"}:
        _ops_context(context, pipeline)
    if pipeline == "audit":
        context.add(AGENTS, "Repository Audit")
        context.required_reading(DOCS / "audit/README.md", DOCS / "ops/README.md")
    if pipeline == "review":
        _review_context(context, subtype)
    if security or (pipeline == "review" and subtype in {"sec", "full"}):
        context.add(DOCS / "agents.md", "Security Reviewer dispatch and output")
    if security:
        context.add(PIPELINE, "Optional security review")

    return {
        "text": "\n\n".join(context.slices) + "\n",
        "sources": [path.as_posix() for path in (*CATALOGS, *context.files)],
        "profile": profile,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--pipeline", required=True)
    parser.add_argument("--runtime", required=True)
    parser.add_argument("--mode", default="default")
    parser.add_argument("--role", default="coordinator")
    parser.add_argument("--subtype", choices=REVIEW_ROLES)
    parser.add_argument("--security", action="store_true")
    try:
        result = compile_context(**vars(parser.parse_args(argv)))
    except (OSError, ValueError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
