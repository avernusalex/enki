"""Public Coordinator CLI with disposable Git, real guard and real report journal."""

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tomllib

import pytest

from boundary_support import REPO_ROOT, entry, git, plan_file, write
from enki import cli
from enki.process_context import resolve_profile
from support.coordinator_scenarios import receipt
from test_run_report import append_records, session_records, source_path, task_complete, usage_record


def wait_for(*args, **kwargs):
    try:
        from enki.runtime import wait_for as callback_wait
    except ModuleNotFoundError as error:
        if error.name != "enki.runtime":
            raise
        pytest.fail("The ADR requires the public enki.runtime.wait_for interface")
    return callback_wait(*args, **kwargs)


class Reception:
    """Supply deterministic elapsed times and host events at a blocking boundary."""

    def __init__(self, checks, events):
        self.checks = iter(checks)
        self.events = iter(events)
        self.calls = []

    def clock(self):
        return next(self.checks)

    def receive(self, handle, remaining):
        self.calls.append((handle, remaining))
        event = next(self.events)
        if isinstance(event, Exception):
            raise event
        return event


@pytest.mark.parametrize("event", [
    {"status": "message", "message": "agent asks for input"},
    {"status": "completed", "result": {"summary": "plan ready"}},
    {"status": "failed", "error": "native adapter error"},
    {"status": "cancelled", "reason": "requested by user"},
])
def test_wait_for_pending_then_host_event_preserves_handle_deadline_and_payload(event):
    handle = object()
    host = Reception([10, 12, 14], [{"status": "pending"}, {"status": "pending"}, event])

    result = wait_for(handle, host.receive, 15, clock=host.clock)

    assert result == event
    assert host.calls == [(handle, 5), (handle, 3), (handle, 1)]


def test_wait_for_pending_message_is_relayed_before_receiving_again():
    handle = object()
    message = {"status": "pending", "message": "agent asks for input"}
    host = Reception([10, 12], [message, {"status": "completed"}])

    assert wait_for(handle, host.receive, 15, clock=host.clock) == message
    assert host.calls == [(handle, 5)]


@pytest.mark.parametrize(("checks", "events", "calls"), [
    ([15], [], []),
    ([10, 15], [{"status": "pending"}], [5]),
])
def test_wait_for_expired_deadline_returns_unknown_without_a_new_receive(checks, events, calls):
    handle = object()
    host = Reception(checks, events)

    assert wait_for(handle, host.receive, 15, clock=host.clock) == {"status": "unknown", "handle": handle}
    assert host.calls == [(handle, remaining) for remaining in calls]


def test_wait_for_receive_exception_propagates_unchanged():
    error = OSError("native handle inaccessible")
    host = Reception([10], [error])

    with pytest.raises(OSError) as exc_info:
        wait_for("original", host.receive, 15, clock=host.clock)

    assert exc_info.value is error


def system_command(root, script, *args, exit_codes=(0,)):
    assert script.is_file(), f"Required Coordinator command is missing: {script}"
    result = subprocess.run(
        [sys.executable, "-B", str(script), *map(str, args)],
        cwd=root, text=True, capture_output=True, timeout=15, check=False,
    )
    assert result.returncode in exit_codes, f"{script} {args}: {result.stdout}{result.stderr}"
    payload = json.loads(result.stdout)
    assert isinstance(payload, dict), f"{script} must return one decision object"
    return payload


class Workspace:
    def __init__(self, root, scratch, name="run"):
        self.root = root
        self.scratch = scratch
        self.run_dir = scratch / f"{name}-report"
        self.state = scratch / f"{name}-state"

    def report(self, command, *args):
        return system_command(self.root, self.root / ".enki/run_report.py", command,
                              "--run-dir", self.run_dir, *args)

    def start(self, command, *args, runtime="codex"):
        return self.report("start", "--root", self.root, "--runtime", runtime,
                           "--command", command, "--sessions-dir", self.scratch / "sessions", *args)

    def runtime(self, operation, *args, exit_codes=(0,)):
        return system_command(self.root, REPO_ROOT / "src/enki/runtime.py", operation,
                              "--state", self.state, *args, exit_codes=exit_codes)

    def initialize(self, pipeline, *args, **kwargs):
        return self.runtime("init", "--run-dir", self.run_dir, "--pipeline", pipeline, *args, **kwargs)

    def step(self, action, outcome="ok", **details):
        return self.runtime("step", "--event-json", json.dumps(receipt(action, outcome, **details)))

    def prepare(self, plan, *args, **kwargs):
        return self.runtime("prepare", "--plan", plan, "--agent-path", "synthetic-worker", *args, **kwargs)

    def complete(self, invocation_id, status, *args, **kwargs):
        return self.runtime("complete", "--invocation-id", invocation_id, "--status", status, *args, **kwargs)

    def journal(self):
        return [json.loads(line) for line in (self.run_dir / "events.jsonl").read_text().splitlines()]


@pytest.fixture
def workspace(tmp_path):
    root = tmp_path / "disposable-project"
    root.mkdir()
    git(root, "init", "--quiet")
    assert cli.main(["install", str(root), "--source-dir", str(REPO_ROOT)]) == 0
    write(root, "src/tool.py", "value = 1\n")
    git(root, "add", "src/tool.py")
    git(root, "commit", "--quiet", "-m", "Disposable repository")
    return Workspace(root, tmp_path)


def test_runtime_allowed_delta_reports_one_matching_invocation_and_profile(workspace):
    original = workspace.start("fix")
    assert workspace.initialize("fix")["action"] == "plan"
    assert workspace.step("plan")["role"] == "test-writer"
    path = "tests/test_tool.py"
    plan = plan_file(workspace.scratch, role="test-writer", allowed=[entry(path, "tests")])
    prepared = workspace.prepare(plan)
    ident = prepared["invocation_id"]
    test_file = write(workspace.root, path, "def test_required_result():\n    assert False\n")

    assert prepared["action"] == "wait"
    assert re.fullmatch(r"[a-f0-9]{64}", prepared["snapshot_sha256"])
    profiles = tomllib.loads((workspace.root / "docs/llm/model-profiles.toml").read_text())
    requested = profiles["roles"]["test-writer"]["profiles"]["balanced"]["codex"]
    assert {key: prepared["profile"][key] for key in requested} == requested
    assert workspace.runtime("step")["invocation_id"] == ident
    assert workspace.runtime("step")["invocation_id"] == ident
    workspace.prepare(plan, exit_codes=(1, 2))
    assert [(event["type"], event["invocation_id"]) for event in workspace.journal()] == [("invoke", ident)]

    completed = workspace.complete(ident, "completed", "--outcome", "ok",
                                   "--summary", "Regression contract ready", "--finding", "Missing case")

    assert completed["action"] == "red"
    assert completed["audit"]["allowed"] is True
    assert path in {change["path"] for change in completed["audit"]["changes"]}
    invocation, completion = workspace.journal()
    assert invocation["role"] == "test-writer"
    assert {"thread_id", "turn_id", "model", "effort"}.isdisjoint(invocation), (
        "Requested settings must not be reported as confirmed native fields"
    )
    assert invocation["invocation_id"] == completion["invocation_id"] == ident
    assert completion["status"] == "completed"
    assert completion["summary"] == "Regression contract ready"
    assert completion["findings"] == ["Missing case"]
    assert test_file.is_file()
    assert workspace.runtime("step")["action"] == "red"
    assert len(workspace.journal()) == 2
    assert json.loads((workspace.run_dir / "run.json").read_text())["run_id"] == original["run_id"]


def test_runtime_readonly_delegate_denial_audits_frozen_plan_and_preserves_delta(workspace):
    workspace.start("plan")
    workspace.initialize("plan")
    plan = plan_file(workspace.scratch, role="planner")
    prepared = workspace.prepare(plan)
    ident = prepared["invocation_id"]
    path = "src/tool.py"
    source = write(workspace.root, path, "value = 2\n")
    plan_file(workspace.scratch, role="developer", allowed=[entry(path)])

    result = workspace.complete(ident, "completed", "--outcome", "ok", exit_codes=(1,))

    assert result["audit"]["allowed"] is False
    assert path in {violation["path"] for violation in result["audit"]["violations"]}
    assert result["action"] != "done"
    assert source.read_text() == "value = 2\n"
    plan_file(workspace.scratch, role="planner")
    workspace.prepare(plan, exit_codes=(1, 2))
    assert sum(event["type"] == "invoke" for event in workspace.journal()) == 1


@pytest.mark.parametrize("status", ["failed", "interrupted"])
def test_runtime_terminal_host_status_audits_same_invocation_and_blocks_dispatch(workspace, status):
    workspace.start("plan")
    workspace.initialize("plan")
    plan = plan_file(workspace.scratch, role="planner")
    ident = workspace.prepare(plan)["invocation_id"]
    assert workspace.runtime("step")["invocation_id"] == ident
    workspace.complete("different-id", status, exit_codes=(2,))
    workspace.complete(ident, "completed", "--outcome", "ok", "--details-json",
                       json.dumps({"action": "planner", "invocation_id": "different-id"}),
                       exit_codes=(2,))
    assert workspace.runtime("step")["invocation_id"] == ident

    result = workspace.complete(ident, status)

    assert result["audit"]["allowed"] is True
    assert result["action"] != "done"
    assert [(event["type"], event["invocation_id"]) for event in workspace.journal()] == [
        ("invoke", ident), ("complete", ident),
    ]
    assert workspace.journal()[-1]["status"] == status
    workspace.prepare(plan, exit_codes=(1, 2))


def test_runtime_preflight_rejects_mismatched_delegated_receipt_and_plan(workspace):
    workspace.start("plan")
    workspace.initialize("plan")
    plan = plan_file(workspace.scratch, role="developer", allowed=[entry("src/tool.py")])

    workspace.runtime("step", "--event-json", json.dumps(receipt("planner")), exit_codes=(2,))
    workspace.prepare(plan, exit_codes=(1, 2))

    assert workspace.journal() == []
    assert workspace.runtime("step")["role"] == "planner"


def test_runtime_init_rejects_state_inside_checkout_and_unrelated_report(workspace):
    workspace.start("plan")
    workspace.initialize("task", exit_codes=(2,))
    workspace.state = workspace.root / "runtime-state"

    workspace.initialize("plan", exit_codes=(2,))

    assert workspace.journal() == []
    assert not workspace.state.exists()


@pytest.mark.parametrize("command", ["task", "sync"])
def test_runtime_coordinator_only_receipts_finish_without_invocations(workspace, command):
    workspace.start(command)

    initial = workspace.initialize(command)
    completed = workspace.step(command)

    assert initial["action"] == command and initial["role"] is None
    assert completed["action"] == "done" and completed["role"] is None
    workspace.runtime("step", "--event-json", json.dumps(receipt(command)), exit_codes=(2,))
    assert workspace.journal() == []


def test_runtime_competing_run_has_no_dispatch_and_original_report_seals_once(workspace):
    original = workspace.start("plan")
    workspace.initialize("plan")
    competing = Workspace(workspace.root, workspace.scratch, "competing")
    competing.start("plan")
    competing.initialize("plan")
    plan = plan_file(workspace.scratch, role="planner")
    ident = workspace.prepare(plan)["invocation_id"]

    competing.prepare(plan, exit_codes=(1, 2))
    assert competing.journal() == []
    assert workspace.runtime("step")["invocation_id"] == ident
    assert workspace.complete(ident, "completed", "--outcome", "ok")["action"] == "done"
    workspace.complete(ident, "completed", "--outcome", "ok", exit_codes=(0, 2))
    sealed = workspace.report("finish", "--status", "completed")
    report = json.loads(Path(sealed["snapshot_path"]).read_text())

    assert report["run_id"] == original["run_id"]
    assert report["status"] == "completed"
    assert [row["id"] for row in report["invocations"]] == ["coordinator", ident]
    assert report["invocations"][1]["role"] == "planner"
    assert report["invocations"][1]["status"] == "completed"
    assert report["invocations"][1]["coverage"]["state"] == "unavailable"
    assert all(value is None for value in report["invocations"][1]["tokens"].values())


def test_runtime_resumes_pending_step_only_after_report_resumes(workspace):
    workspace.start("plan")
    workspace.initialize("plan")
    workspace.step("pause")
    sealed = workspace.report("finish", "--status", "paused")
    assert sealed["status"] == "paused"

    workspace.runtime("step", "--event-json", json.dumps(receipt("resume")), exit_codes=(2,))
    resumed = workspace.report("event", "--event-json", json.dumps({"type": "resume", "event_id": "resume-1"}))

    assert resumed["status"] == "running"
    assert workspace.step("resume")["role"] == "planner"


def test_runtime_initializes_route_after_pre_route_report_pause_and_resume(workspace):
    workspace.start("full")
    workspace.report("event", "--event-json", json.dumps({
        "type": "pause", "event_id": "acceptance-required", "summary": "Acceptance criteria need approval",
    }))
    workspace.report("finish", "--status", "paused")
    resumed = workspace.report("event", "--event-json", json.dumps({
        "type": "resume", "event_id": "acceptance-confirmed",
    }))
    assert resumed["status"] == "running" and resumed["epoch"] == 2

    result = workspace.initialize("code-only")

    assert result["action"] == result["role"] == "planner"
    assert [event["type"] for event in workspace.journal()] == ["pause", "resume"]


def test_runtime_known_native_fields_measure_only_the_scoped_turn(workspace):
    sessions = ["--sessions-dir", workspace.scratch / "sessions"]
    append_records(source_path(sessions), *session_records())
    workspace.start("plan", "--thread-id", "root-thread", "--turn-id", "root-turn")
    workspace.initialize("plan")
    plan = plan_file(workspace.scratch, role="planner")
    fields = {"thread_id": "child", "turn_id": "child-turn", "model": "gpt-6.2-sol", "effort": "high"}
    ident = workspace.prepare(
        plan,
        "--thread-id", fields["thread_id"], "--turn-id", fields["turn_id"],
        "--model", fields["model"], "--effort", fields["effort"],
    )["invocation_id"]
    child_records = [
        *session_records("child", "child-turn", parent="root-thread", agent_path="synthetic-worker", second=2),
        usage_record("included", thread="child", turn="child-turn"),
        task_complete("child-turn", 5),
        *session_records("child", "other-turn", parent="root-thread", agent_path="synthetic-worker", second=7)[1:],
        usage_record("excluded", thread="child", turn="other-turn", input_tokens=1000, second=8),
        task_complete("other-turn", 9),
    ]
    # Both starts are inside the invocation window. Only one turn matches the native ID.
    started_at = workspace.journal()[0]["timestamp"]
    append_records(source_path(sessions, "child"), *(dict(record, timestamp=started_at) for record in child_records))
    assert workspace.complete(ident, "completed", "--outcome", "ok")["action"] == "done"

    sealed = workspace.report("finish", "--status", "completed")

    invoke = workspace.journal()[0]
    assert {key: invoke[key] for key in fields} == fields
    requested = resolve_profile(workspace.root, "plan", "planner", "codex")
    for key in ("pipeline", "runtime", "requested_mode", "effective_mode", "profile", "model", "effort"):
        assert requested[key] in invoke["summary"], f"Missing requested {key} in invoke summary"
    report = json.loads(Path(sealed["snapshot_path"]).read_text())
    row = next(item for item in report["invocations"] if item["id"] == ident)
    assert row["coverage"]["state"] == "measured"
    assert row["tokens"]["total_tokens"] == 14
    assert (row["model"], row["effort"]) == (fields["model"], fields["effort"])


@pytest.mark.parametrize("role", ["reviewer", "security-reviewer", "validator", "coverage"])
def test_runtime_standalone_review_rejects_source_drift_after_inventory(workspace, role):
    workspace.start("review")
    workspace.initialize("review", "--subtype", "full")
    workspace.step("inventory")
    for earlier in ("reviewer", "security-reviewer", "validator"):
        if earlier == role:
            break
        plan = plan_file(workspace.scratch, role=earlier)
        ident = workspace.prepare(plan)["invocation_id"]
        workspace.complete(ident, "completed", "--outcome", "ok")
    before = workspace.journal()
    write(workspace.root, "src/tool.py", "value = 2\n")

    if role == "coverage":
        workspace.runtime("step", "--event-json", json.dumps(receipt("coverage")), exit_codes=(1, 2))
    else:
        plan = plan_file(workspace.scratch, role=role)
        workspace.prepare(plan, exit_codes=(1, 2))

    assert workspace.runtime("step")["action"] == role
    assert workspace.journal() == before


@pytest.mark.parametrize("gate", ["red", "baseline"])
def test_runtime_implementation_prepare_rejects_source_drift_after_check(workspace, gate):
    workspace.start("fix")
    workspace.initialize("fix")
    if gate == "red":
        workspace.step("plan")
        plan = plan_file(workspace.scratch, role="test-writer")
        ident = workspace.prepare(plan)["invocation_id"]
        workspace.complete(ident, "completed", "--outcome", "ok")
    else:
        workspace.step("plan", reuse="Existing check covers the defect")
    assert workspace.step(gate, "pass")["role"] == "developer"
    plan = plan_file(workspace.scratch, role="developer", allowed=[entry("src/tool.py")])
    before = workspace.journal()
    write(workspace.root, "src/tool.py", "value = 2\n")

    workspace.prepare(plan, exit_codes=(1, 2))

    assert workspace.runtime("step")["role"] == "developer"
    assert workspace.journal() == before


def test_runtime_actionable_init_and_completion_offer_next_role_profile(workspace):
    workspace.start("plan")
    first = workspace.initialize("plan")
    plan = plan_file(workspace.scratch, role="planner")
    ident = workspace.prepare(plan)["invocation_id"]

    next_step = workspace.complete(ident, "completed", "--outcome", "escalate")

    for decision, role in [(first, "planner"), (next_step, "architect")]:
        assert decision["role"] == role
        assert decision.get("next_profile") == resolve_profile(workspace.root, "plan", role, "codex")
    assert first["profile"] == resolve_profile(workspace.root, "plan", "coordinator", "codex")


def test_runtime_confirmed_nonlaunch_audits_then_retries_same_role_after_resume(workspace):
    workspace.start("fix")
    workspace.initialize("fix")
    workspace.step("plan", direct="Clarify a maintained command example")
    workspace.step("documentation")
    plan = plan_file(workspace.scratch, role="reviewer")
    first = workspace.prepare(plan)["invocation_id"]

    paused = workspace.complete(first, "not-launched")

    assert paused["action"] == "paused"
    assert paused["audit"]["allowed"] is True
    assert (paused["reviews"], paused["corrections"]) == (0, 0)
    assert [(event["type"], event["invocation_id"]) for event in workspace.journal()] == [
        ("invoke", first), ("complete", first),
    ]
    assert workspace.journal()[-1]["status"] == "interrupted"
    assert workspace.complete(first, "not-launched")["audit"] == paused["audit"]
    assert len(workspace.journal()) == 2
    workspace.prepare(plan, exit_codes=(1, 2))
    workspace.report("finish", "--status", "paused")
    workspace.report("event", "--event-json", json.dumps({"type": "resume", "event_id": "resume-after-nonlaunch"}))
    assert workspace.step("resume")["role"] == "reviewer"
    second = workspace.prepare(plan)["invocation_id"]
    assert second != first
    completed = workspace.complete(second, "completed", "--outcome", "approve")
    assert (completed["action"], completed["reviews"]) == ("final", 1)


def test_runtime_rollout_rejects_write_plan_allowed_for_deployment_preparation(workspace):
    workspace.start("full")
    workspace.initialize("deploy-only")
    evidence = {"source": "reviewed-source", "target": "disposable-target", "risk": "R1"}
    planner = plan_file(workspace.scratch, role="planner", chain="deploy-only")
    ident = workspace.prepare(planner)["invocation_id"]
    workspace.complete(ident, "completed", "--outcome", "ok", "--details-json",
                       json.dumps({"rollout": True, "target": evidence["target"], "risk": evidence["risk"]}))
    path = "deploy/settings.yml"
    plan = plan_file(workspace.scratch, role="devops", chain="deploy-only",
                     allowed=[entry(path, "deployment_iac", "deployment")])
    ident = workspace.prepare(plan)["invocation_id"]
    write(workspace.root, path, "replicas: 2\n")
    assert workspace.complete(ident, "completed", "--outcome", "ok")["audit"]["allowed"] is True
    reviewer = plan_file(workspace.scratch, role="reviewer", chain="deploy-only")
    ident = workspace.prepare(reviewer)["invocation_id"]
    workspace.complete(ident, "completed", "--outcome", "approve", "--details-json", json.dumps(evidence))
    authorization = {**evidence, "operation": "rollout", "approval": "verified-rollout"}
    assert workspace.step("authorization", **authorization)["role"] == "devops"
    before = workspace.journal()
    plan = plan_file(workspace.scratch, role="devops", chain="deploy-only",
                     allowed=[entry(path, "deployment_iac", "deployment")])

    workspace.prepare(plan, exit_codes=(1, 2))

    assert workspace.journal() == before
    readonly = plan_file(workspace.scratch, role="devops", chain="deploy-only")
    ident = workspace.prepare(readonly)["invocation_id"]
    result = workspace.complete(ident, "completed", "--outcome", "ok",
                                "--details-json", json.dumps(authorization))
    assert result["role"] == "validator"


@pytest.mark.parametrize(("gate", "first_role", "handoff"), [
    ("baseline", "developer-junior", "senior"),
    ("red", "developer", "scope"),
])
@pytest.mark.parametrize("drift", [False, True], ids=["audited-state", "source-drift"])
def test_runtime_developer_handoff_requires_the_audited_source(workspace, gate, first_role, handoff, drift):
    workspace.start("fix")
    workspace.initialize("fix")
    if gate == "baseline":
        workspace.step("plan", reuse="Existing check covers the defect", developer_level="junior")
    else:
        workspace.step("plan")
        path = "tests/test_tool.py"
        plan = plan_file(workspace.scratch, role="test-writer", allowed=[entry(path, "tests")])
        ident = workspace.prepare(plan)["invocation_id"]
        write(workspace.root, path, "def test_required_result():\n    assert False\n")
        workspace.complete(ident, "completed", "--outcome", "ok")
    assert workspace.step(gate, "pass")["role"] == first_role
    path = "src/tool.py"
    prior = plan_file(workspace.scratch, role=first_role, allowed=[entry(path)])
    ident = workspace.prepare(prior)["invocation_id"]
    write(workspace.root, path, "value = 2\n")
    result = workspace.complete(ident, "completed", "--outcome", handoff)
    assert result["audit"]["allowed"] is True
    assert path in {change["path"] for change in result["audit"]["changes"]}
    if handoff == "scope":
        assert result["action"] == "scope"
        assert workspace.step("scope")["role"] == "developer"
    before = workspace.journal()
    plan = plan_file(workspace.scratch, role="developer", allowed=[entry(path)])

    if drift:
        drift_path = "tests/test_tool.py" if handoff == "senior" else "src/tool.py"
        write(workspace.root, drift_path, "# outside the audited developer interval\n")
        workspace.prepare(plan, exit_codes=(1, 2))
        assert workspace.journal() == before
    else:
        prepared = workspace.prepare(plan)
        assert prepared["action"] == "wait"
        assert prepared["invocation_id"] != ident
        assert workspace.complete(prepared["invocation_id"], "completed", "--outcome", "ok")["action"] == "targeted"


def test_runtime_confirmed_nonlaunch_with_allowed_developer_delta_blocks_retry(workspace):
    workspace.start("fix")
    workspace.initialize("fix")
    workspace.step("plan", reuse="Existing check covers the defect")
    workspace.step("baseline", "pass")
    path = "src/tool.py"
    plan = plan_file(workspace.scratch, allowed=[entry(path)])
    ident = workspace.prepare(plan)["invocation_id"]
    changed = "value = 2\n"
    source = write(workspace.root, path, changed)

    result = workspace.complete(ident, "not-launched", exit_codes=(1,))

    assert result["action"] == "blocked"
    assert result["audit"]["allowed"] is False
    assert source.read_text() == changed
    invocation, completion = workspace.journal()
    assert invocation["invocation_id"] == completion["invocation_id"] == ident
    assert completion["type"] == "complete" and completion["status"] == "interrupted"
    workspace.prepare(plan, exit_codes=(1, 2))
    assert workspace.journal() == [invocation, completion]


def verified_assignment(workspace, prepared, plan, role, brief):
    assert prepared["action"] == "wait"
    assert {"assignment_path", "assignment_sha256"} <= prepared.keys()
    path = Path(prepared["assignment_path"])
    assert path.is_absolute() and path.is_file() and not path.is_symlink()
    assert path.resolve().is_relative_to(workspace.state.resolve())
    assert workspace.state.stat().st_mode & 0o077 == 0
    data = path.read_bytes()
    assert prepared["assignment_sha256"] == hashlib.sha256(data).hexdigest()
    body = data.decode("utf-8")
    for identity in (
        str(workspace.root.resolve()), prepared["invocation_id"], role,
        hashlib.sha256(plan.read_bytes()).hexdigest(),
    ):
        assert identity in body, f"Assignment omits verified identity {identity}"
    assert body.count(brief) == 1
    assert brief not in json.dumps(prepared)
    assert brief not in json.dumps(workspace.journal())
    return body


def prepare_assignment(workspace, role, brief, *options, allowed=(), chain="code-only"):
    plan = plan_file(workspace.scratch, role=role, chain=chain, allowed=allowed)
    prepared = workspace.prepare(plan, "--brief", brief, *options)
    return prepared, verified_assignment(workspace, prepared, plan, role, brief)


def complete_assignment(workspace, prepared, outcome="ok", **details):
    result = workspace.complete(prepared["invocation_id"], "completed", "--outcome", outcome,
                                "--details-json", json.dumps(details))
    assert result["audit"]["allowed"] is True
    return result


def test_runtime_assignment_plan_and_architecture_keep_legacy_preparation(workspace):
    report = workspace.start("plan")
    workspace.initialize("plan")
    brief = "Architecture case facts for the approved disposable example."
    planner, body = prepare_assignment(workspace, "planner", brief)
    assert report["run_id"] in body
    recovery = workspace.runtime("step")
    for key in ("invocation_id", "assignment_path", "assignment_sha256"):
        assert recovery[key] == planner[key]
    assert complete_assignment(workspace, planner, "escalate")["role"] == "architect"
    assert complete_assignment(workspace, planner, "escalate")["role"] == "architect"
    assert len(workspace.journal()) == 2
    architect, _ = prepare_assignment(workspace, "architect", "Evaluate the two approved design choices.",
                                      allowed=[entry("docs/llm/decisions/0022-choice.md", "documentation")])
    assert architect["assignment_path"] != planner["assignment_path"]
    assert complete_assignment(workspace, architect, "approve")["action"] == "done"

    manual = Workspace(workspace.root, workspace.scratch, name="manual")
    manual.start("plan")
    manual.initialize("plan")
    plan = plan_file(manual.scratch, role="planner")
    prepared = manual.prepare(plan)
    assert prepared["action"] == "wait"
    assert {"assignment_path", "assignment_sha256"}.isdisjoint(prepared)
    assert complete_assignment(manual, prepared)["action"] == "done"


@pytest.mark.parametrize("runtime", ["codex", "claude", "opencode"])
def test_runtime_assignment_includes_installed_role_when_requested(workspace, runtime):
    workspace.start("plan", runtime=runtime)
    workspace.initialize("plan")
    brief = "Analyze the agreed inventory for this case."
    marker = "Instruction unique to the installed planner for this test."
    if runtime == "codex":
        write(workspace.root, ".codex/agents/planner.toml", f'developer_instructions = """{marker}"""\n')
    else:
        write(workspace.root, f".{runtime}/agents/planner.md", f"---\nname: planner\n---\n{marker}\n")

    prepared, body = prepare_assignment(workspace, "planner", brief, "--include-role")

    assert body.index(marker) < body.index(brief)
    assert complete_assignment(workspace, prepared)["action"] == "done"


@pytest.mark.parametrize("runtime", ["claude", "opencode"])
@pytest.mark.parametrize("frontmatter", [
    pytest.param('description: "Analyze the approved scope', id="unterminated-quoted-scalar"),
    pytest.param("permission:\n    read: allow\n  edit: deny", id="inconsistent-nested-indentation"),
    pytest.param(r'description: "\U00110000"', id="out_of_range"),
])
def test_runtime_assignment_revision_rejects_malformed_frontmatter_before_invoke(workspace, runtime, frontmatter):
    workspace.start("plan", runtime=runtime)
    workspace.initialize("plan")
    plan = plan_file(workspace.scratch, role="planner")
    write(workspace.root, f".{runtime}/agents/planner.md",
          f"---\nname: planner\n{frontmatter}\n---\nAnalyze the approved scope.\n")

    rejected = workspace.prepare(plan, "--brief", "Analyze the approved inventory.", "--include-role",
                                 exit_codes=(1, 2))

    assert rejected.get("action") != "wait", "Malformed installed role instructions must block dispatch"
    assert workspace.journal() == [], "Malformed installed role instructions must never record an invocation"


@pytest.mark.parametrize("subtype", ["code", "sec", "full"])
def test_runtime_assignment_standalone_review_selects_project_protocol(workspace, subtype):
    workspace.start("review")
    workspace.initialize("review", "--subtype", subtype)
    workspace.step("inventory")
    reviewer_docs = workspace.root / "docs/llm/reviewer"
    project = (reviewer_docs / "project.md").read_text().strip()
    implementation = (reviewer_docs / "implementation.md").read_text().strip()
    roles = {
        "code": ("reviewer",),
        "sec": ("security-reviewer",),
        "full": ("reviewer", "security-reviewer", "validator"),
    }

    for role in roles[subtype]:
        brief = f"Approved standalone {subtype} scope includes src/tool.py."
        prepared, body = prepare_assignment(workspace, role, brief)
        if role == "reviewer":
            assert body.count(project) == 1 and body.index(project) < body.index(brief)
        else:
            assert project not in body
        assert implementation not in body
        next_step = complete_assignment(workspace, prepared)

    if subtype == "full":
        next_step = workspace.step("coverage")
    assert next_step["action"] == "done"


def test_runtime_assignment_auditor_preserves_project_documentation_scope(workspace):
    workspace.start("audit")
    workspace.initialize("audit")
    path = "docs/llm/audit/codebase.md"

    prepared, body = prepare_assignment(workspace, "auditor", "Record the approved inventory evidence.",
                                        allowed=[entry(path, "documentation")])

    assert path in body and "documentation" in body and "application" in body
    write(workspace.root, path, "# Verified disposable inventory\n")
    assert complete_assignment(workspace, prepared)["action"] == "done"


def test_runtime_assignment_iac_keeps_disposable_target_and_apply_authorization_gate(workspace):
    workspace.start("iac")
    workspace.initialize("iac")
    candidate = {"target": "disposable-target", "source": "reviewed-source", "artifact": "validated-bytes"}
    planner, _ = prepare_assignment(workspace, "planner", "Use disposable-target.", chain="iac")
    complete_assignment(workspace, planner, target=candidate["target"], risk="R1", providers=1,
                        backend_change=False, apply=True)
    path = "tests/iac/test_resource.py"
    tester, body = prepare_assignment(workspace, "iac-test-writer", "Use disposable-target for failing checks.",
                                      chain="iac", allowed=[entry(path, "tests", "iac")])
    assert path in body
    write(workspace.root, path, "def test_resource_contract():\n    assert False\n")
    complete_assignment(workspace, tester)
    workspace.step("red", "pass")
    path = "infra/resource.tf"
    developer, body = prepare_assignment(workspace, "iac-developer", "Converge only against disposable-target.",
                                         chain="iac", allowed=[entry(path, "deployment_iac", "iac")])
    assert path in body
    write(workspace.root, path, 'output "disposable" { value = true }\n')
    complete_assignment(workspace, developer)
    workspace.step("targeted", "pass")
    reviewer, body = prepare_assignment(workspace, "reviewer", "Disposable fixture checks completed.", chain="iac")
    assert "test_resource_contract" in body and "infra/resource.tf" in body
    complete_assignment(workspace, reviewer, "approve", source=candidate["source"])
    workspace.step("artifact", **candidate)
    validator, _ = prepare_assignment(workspace, "validator", "Verify validated-bytes on disposable-target.", chain="iac")
    assert complete_assignment(workspace, validator, "pass", **candidate)["action"] == "authorization"

    plan = plan_file(workspace.scratch, role="devops", chain="iac")
    before = workspace.journal()
    workspace.prepare(plan, "--brief", "Use the reviewed candidate.", exit_codes=(1, 2))
    assert workspace.journal() == before
    authorization = {**candidate, "approval": "approved-apply", "operation": "apply", "risk": "R1"}
    workspace.step("authorization", **authorization)
    devops, body = prepare_assignment(workspace, "devops", "Use validated-bytes on disposable-target.", chain="iac")
    assert "apply" in body and "approved-apply" in body
    assert complete_assignment(workspace, devops, **authorization)["action"] == "done"


def test_runtime_assignment_mixed_review_uses_dirty_baseline_and_phase_corrections(workspace):
    source = write(workspace.root, "src/tool.py", "value = preexisting_dirty_value")
    write(workspace.root, "src/unrelated.py", "preexisting_unrelated_work = True\n")
    workspace.start("full")
    workspace.initialize("mixed")
    planner, _ = prepare_assignment(workspace, "planner", "Approved application and deployment phases.")
    complete_assignment(workspace, planner, test_level="junior", developer_level="junior")
    path = "tests/test_tool.py"
    junior, body = prepare_assignment(workspace, "test-writer-junior", "Try the narrow test plan.",
                                      allowed=[entry(path, "tests")])
    assert path in body and "junior" in body
    test_source = write(workspace.root, path, "# partial_junior_test\n")
    assert complete_assignment(workspace, junior, "senior")["role"] == "test-writer"
    tester, _ = prepare_assignment(workspace, "test-writer", "Finish the regression contract.",
                                   allowed=[entry(path, "tests")])
    test_source.write_text("def test_completed_regression():\n    assert False\n")
    assert complete_assignment(workspace, tester)["action"] == "red"
    assert workspace.step("red", "pass")["role"] == "developer-junior"

    allowed = [entry("src/tool.py")]
    junior, _ = prepare_assignment(workspace, "developer-junior", "Try the narrow source plan.", allowed=allowed)
    source.write_text("value = partial_junior_source\n")
    assert complete_assignment(workspace, junior, "senior")["role"] == "developer"
    developer, _ = prepare_assignment(workspace, "developer", "Finish the implementation.", allowed=allowed)
    source.write_text("value = senior_implementation\n")
    assert complete_assignment(workspace, developer)["action"] == "targeted"
    workspace.step("targeted", "pass")
    brief = "The targeted regression reproduced and then passed."
    reviewer, body = prepare_assignment(workspace, "reviewer", brief)
    reviewer_docs = workspace.root / "docs/llm/reviewer"
    implementation = (reviewer_docs / "implementation.md").read_text().strip()
    project = (reviewer_docs / "project.md").read_text().strip()
    assert body.count(implementation) == 1 and body.index(implementation) < body.index(brief)
    assert project not in body
    for line in (
        "-value = preexisting_dirty_value", "+value = partial_junior_source",
        "+value = senior_implementation", "+# partial_junior_test", "+def test_completed_regression():",
    ):
        assert line in body, f"Application review misses attributed patch line {line}"
    assert "preexisting_unrelated_work" not in body and "-value = 1\n" not in body
    assert "\\ No newline at end of file" in body
    assert complete_assignment(workspace, reviewer, "changes")["role"] == "fixer"

    fixer, body = prepare_assignment(workspace, "fixer", "Address finding F-09 only.", allowed=allowed)
    assert "+value = senior_implementation" in body and implementation not in body
    source.write_text("value = corrected_implementation\n")
    complete_assignment(workspace, fixer)
    workspace.step("targeted", "pass")
    followup, body = prepare_assignment(workspace, "reviewer", "F-09 addressed and the regression passed.")
    assert followup["assignment_path"] != reviewer["assignment_path"]
    assert "-value = senior_implementation" in body and "+value = corrected_implementation" in body
    assert "preexisting_dirty_value" not in body and "test_completed_regression" not in body
    assert complete_assignment(workspace, followup, "approve")["role"] == "validator"

    validator, _ = prepare_assignment(workspace, "validator", "Validate the application candidate.")
    assert complete_assignment(workspace, validator, "pass")["role"] == "devops"
    deploy_path = "deploy/settings.yml"
    devops, _ = prepare_assignment(workspace, "devops", "Prepare only the deployment configuration.",
                                   chain="deploy-only", allowed=[entry(deploy_path, "deployment_iac", "deployment")])
    write(workspace.root, deploy_path, "service: deployment_phase_only\n")
    assert complete_assignment(workspace, devops)["role"] == "reviewer"
    review, body = prepare_assignment(workspace, "reviewer", "Review the complete deployment phase.",
                                      chain="deploy-only")
    assert "Review round: 3\nReview scope: complete phase\n" in body
    assert "+service: deployment_phase_only" in body
    assert "corrected_implementation" not in body and "test_completed_regression" not in body
    assert complete_assignment(workspace, review, "approve")["role"] == "validator"
    validator, _ = prepare_assignment(workspace, "validator", "Validate the deployment candidate.", chain="deploy-only")
    assert complete_assignment(workspace, validator, "pass")["action"] == "done"


def fix_assignment_author(workspace):
    workspace.start("fix")
    workspace.initialize("fix")
    workspace.step("plan", reuse="Existing check covers the defect")
    workspace.step("baseline", "pass")
    return prepare_assignment(workspace, "developer", "Implement the approved focused correction.",
                              allowed=[entry("src/tool.py")])[0]


def test_runtime_assignment_revision_preserves_utf8_writer_path_in_git_patch(workspace):
    path = "src/λ.py"
    workspace.start("fix")
    workspace.initialize("fix")
    workspace.step("plan", reuse="Existing check covers the defect")
    workspace.step("baseline", "pass")
    author, _ = prepare_assignment(workspace, "developer", "Implement the approved focused correction.",
                                   allowed=[entry(path)])
    write(workspace.root, path, "value = 2\n")
    complete_assignment(workspace, author)
    workspace.step("targeted", "pass")
    _, body = prepare_assignment(workspace, "reviewer", "The focused regression check passed.")
    _, header, delta = body.partition("\ndiff --git ")
    assert header, "Reviewer assignment must contain the writer's Git patch"
    patch = write(workspace.scratch, "attributed.diff", header.lstrip("\n") + delta)

    numstat = git(workspace.root, "apply", "--numstat", "-z", str(patch))

    assert numstat == f"1\t0\t{path}\0", "Git must read the exact UTF-8 path from the writer's patch"


def test_runtime_assignment_large_multibyte_delta_is_complete_and_verified(workspace):
    author = fix_assignment_author(workspace)
    correction = "λ" * 3200 + "end-of-complete-patch"
    write(workspace.root, "src/tool.py", f"value = '{correction}'\n")
    complete_assignment(workspace, author)
    workspace.step("targeted", "pass")
    review, body = prepare_assignment(workspace, "reviewer", "The focused regression check passed.")
    assert correction not in body
    referenced = [path for path in workspace.state.rglob("*")
                  if path.is_file() and str(path) in body and correction.encode() in path.read_bytes()]
    assert len(referenced) == 1, "The complete patch must have one explicit reference"
    delta = referenced[0].read_bytes()
    assert hashlib.sha256(delta).hexdigest() in body
    assert b"-value = 1\n" in delta and f"+value = '{correction}'\n".encode() in delta
    referenced[0].write_bytes(delta + b"unexpected extra bytes")

    denied = workspace.complete(review["invocation_id"], "completed", "--outcome", "approve", exit_codes=(1, 2))

    assert denied["action"] != "final"
    assert denied["audit"]["changes"] == []


def test_runtime_assignment_index_change_requires_safe_frozen_coordinator_delta(workspace):
    author = fix_assignment_author(workspace)
    source = write(workspace.root, "src/tool.py", "value = 2\n")
    git(workspace.root, "add", "src/tool.py")
    assert complete_assignment(workspace, author)["action"] == "targeted"
    assert workspace.step("targeted", "pass")["role"] == "reviewer"
    brief = "The staged and worktree candidate passed the focused regression."
    plan = plan_file(workspace.scratch, role="reviewer")
    before = workspace.journal()

    denied = workspace.prepare(plan, "--brief", brief, exit_codes=(1, 2))

    assert denied.get("action") != "wait"
    assert workspace.journal() == before
    delta_text = "Verified index and worktree change by the authorized developer.\n" + git(
        workspace.root, "diff", "--cached", "--", "src/tool.py"
    ) + "\n"
    inside = write(workspace.root / ".git", "manual-evidence.diff", delta_text)
    original = write(workspace.scratch, "manual-evidence.diff", delta_text)
    original.chmod(0o600)
    link = workspace.scratch / "symlink-evidence.diff"
    link.symlink_to(original)
    for unsafe in (inside, link):
        rejected = workspace.prepare(plan, "--brief", brief, "--delta", unsafe, exit_codes=(1, 2))
        assert rejected.get("action") != "wait"
    assert workspace.journal() == before

    review, body = prepare_assignment(workspace, "reviewer", brief, "--delta", original)
    original.write_text("Changed original after prepare.\n")
    assert delta_text.strip() in body
    assert source.read_text() == "value = 2\n"
    assert complete_assignment(workspace, review, "approve")["action"] == "final"


def test_runtime_assignment_tampering_blocks_completion_and_retains_original_audit(workspace):
    prepared = fix_assignment_author(workspace)
    source = write(workspace.root, "src/tool.py", "value = 2\n")
    path = Path(prepared["assignment_path"])
    path.write_text("Different assignment content.\n")

    denied = workspace.complete(prepared["invocation_id"], "completed", "--outcome", "ok", exit_codes=(1, 2))

    assert denied["action"] != "targeted"
    assert "src/tool.py" in {change["path"] for change in denied["audit"]["changes"]}
    assert source.read_text() == "value = 2\n"


def test_runtime_assignment_confirmed_nonlaunch_requires_fresh_identity_after_resume(workspace):
    workspace.start("review")
    workspace.initialize("review", "--subtype", "code")
    workspace.step("inventory")
    brief = "Review the approved project inventory."
    reviewer, _ = prepare_assignment(workspace, "reviewer", brief)

    paused = workspace.complete(reviewer["invocation_id"], "not-launched")

    assert paused["action"] == "paused" and paused["audit"]["allowed"] is True
    assert paused["reviews"] == 0
    workspace.report("finish", "--status", "paused")
    workspace.report("event", "--event-json", json.dumps({"type": "resume", "event_id": "resume-assignment"}))
    assert workspace.step("resume")["role"] == "reviewer"
    retried, _ = prepare_assignment(workspace, "reviewer", brief)
    for key in ("invocation_id", "assignment_path", "assignment_sha256"):
        assert retried[key] != reviewer[key]
    assert complete_assignment(workspace, retried)["action"] == "done"


def test_runtime_assignment_rejects_empty_brief_and_unusable_role_prompt_before_invoke(workspace):
    workspace.start("plan")
    workspace.initialize("plan")
    plan = plan_file(workspace.scratch, role="planner")
    prompt = workspace.root / ".codex/agents/planner.toml"
    prompt.write_text('developer_instructions = ""\n')
    attempts = [
        ("--brief", " \n"),
        ("--include-role",),
        ("--brief", "Confirmed brief.", "--include-role"),
    ]

    for options in attempts:
        rejected = workspace.prepare(plan, *options, exit_codes=(1, 2))
        assert rejected.get("action") != "wait"
        assert workspace.journal() == []

    prepare_assignment(workspace, "planner", "The native host supplied its registered prompt.")
