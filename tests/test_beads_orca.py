"""Exercise the local Beads queue through the shipped Enki terminal CLI."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from threading import Barrier
import tomllib

import pytest
from boundary_support import REPO_ROOT, git
from test_worktree import assert_success, execute, helper
from test_worktree import approved_source as approved_source


VERIFICATION = "Unit checks passed and independent review approved"


def installed_codex_profile(worktree, profile):
    catalog = tomllib.loads((worktree / "docs/llm/model-profiles.toml").read_text())
    return catalog["roles"]["coordinator"]["profiles"][profile]["codex"]


class LocalQueue:
    def __init__(self, directory):
        self.directory = directory
        self.tracker = directory / "tracker"
        self.tracker.mkdir()
        (self.tracker / ".beads").mkdir()
        self.state_path = directory / "native-state.json"
        self.save({"tracker": str(self.tracker), "cards": {}, "repos": {},
                   "worktrees": {}, "launches": [], "faults": {}, "receipts": {},
                   "dolt": {"backend": "dolt", "embedded": False, "host": "127.0.0.1",
                            "connection_ok": True}})
        worker = (Path(__file__).parent / "support/beads_orca_cli.py").read_text()
        for name in ("bd", "orca"):
            path = directory / name
            path.write_text(f"#!{sys.executable}\n{worker}")
            path.chmod(0o700)

    def load(self):
        return json.loads(self.state_path.read_text())

    def save(self, data):
        self.state_path.write_text(json.dumps(data, sort_keys=True))

    def project(self, name, *, source=REPO_ROOT):
        root = self.directory / name
        root.mkdir()
        git(root, "init", "--quiet", "--initial-branch=main")
        git(root, "commit", "--quiet", "--allow-empty", "-m", "disposable component")
        assert_success(execute(root, "-m enki.cli", "install", root, "--source-dir", source))
        state = self.load()
        repo_id = f"repo-{name}"
        state["repos"][repo_id] = {"id": repo_id, "path": str(root), "kind": "git"}
        self.save(state)
        return root

    def command(self, root, command, *args):
        return execute(root, "-m enki.cli", "beads-orca", command, "--root", root, *args)

    def configure(self, root, component=None, *, base="main", expected=0):
        result = self.command(root, "configure", "--tracker", self.tracker,
                              "--component", component or root.name, "--base-branch", base,
                              "--bd", self.directory / "bd", "--orca", self.directory / "orca")
        assert result.returncode == expected, f"{result.stdout}\n{result.stderr}"
        return result

    def card(self, issue_id, component, *, ready=True, blockers=(), acceptance="Tests stay green", extra_labels=()):
        state = self.load()
        labels = [f"component:{component}", *extra_labels]
        if ready:
            labels.append("agent-ready")
        state["cards"][issue_id] = {"id": issue_id, "title": f"Improve {component} {issue_id}",
                                   "description": "Adjust application behavior within the recorded scope.",
                                   "acceptance_criteria": acceptance, "issue_type": "bug", "priority": 2,
                                   "labels": labels, "blockers": list(blockers), "status": "open", "assignee": ""}
        self.save(state)

    def fault(self, name):
        state = self.load()
        state["faults"][name] = True
        self.save(state)


@pytest.fixture
def queue(tmp_path, monkeypatch):
    local = LocalQueue(tmp_path.resolve())
    monkeypatch.setenv("ENKI_TEST_BEADS_ORCA_STATE", str(local.state_path))
    return local


def current_tasks(root):
    return helper(root, "tasks", "list")["tasks"]


def worktree_for(queue, component):
    rows = [row for row in queue.load()["worktrees"].values() if row["repoId"] == f"repo-{component}"]
    assert len(rows) == 1, f"Expected one prepared worktree for {component}, found {rows}"
    return Path(rows[0]["path"])


def attest(root, queue, *, command="code", outcome="done", seal=True, paused_report=None):
    """Use actual Enki record and report commands, with a disposable test outcome."""
    worktree = worktree_for(queue, root.name)
    task, = current_tasks(root)
    reporter = "-I .enki/run_report.py"
    sessions = queue.directory / "sessions"
    sessions.mkdir(exist_ok=True)
    result = execute(worktree, reporter, "start", "--root", worktree, "--command", command,
                     "--runtime", "codex", "--sessions-dir", sessions)
    assert_success(result)
    started = json.loads(result.stdout)
    run = Path(started["run_dir"])
    run_id = started["run_id"]
    task_args = ("--id", task["id"], "--flow", "code", "--run-id", run_id)
    helper(worktree, "tasks", "transition", *task_args, "--status", "in_progress")
    if paused_report is not None:
        for event_type in ("pause", "resume"):
            event = {"event_id": event_type, "type": event_type}
            assert_success(execute(worktree, reporter, "event", "--run-dir", run,
                                   "--event-json", json.dumps(event)))
            if event_type == "pause":
                assert_success(execute(worktree, reporter, "finish", "--run-dir", run, "--status", "paused"))
                paused_report.write_bytes((run / "report.html").read_bytes())
    if outcome == "blocked":
        helper(worktree, "tasks", "transition", *task_args, "--status", "blocked",
               "--reason", "Dependency owner approval is required")
    else:
        helper(worktree, "tasks", "transition", *task_args, "--status", "done", "--verification", VERIFICATION)
    if seal:
        events = [{"event_id": "review-start", "type": "invoke", "role": "reviewer", "invocation_id": "review-1"},
                  {"event_id": "review-complete", "type": "complete", "invocation_id": "review-1",
                   "status": "completed", "summary": "APPROVE. Independent review passed."}]
        for event in events:
            assert_success(execute(worktree, reporter, "event", "--run-dir", run,
                                   "--event-json", json.dumps(event)))
        report_status = "failed" if outcome == "blocked" else "completed"
        assert_success(execute(worktree, reporter, "finish", "--run-dir", run, "--status", report_status))
    return run_id


def test_configuration_survives_enki_update_and_checks_the_orca_registration(queue):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")

    assert_success(execute(root, "-m enki.cli", "update", root, "--source-dir", REPO_ROOT))
    assert_success(queue.command(root, "status"))
    assert_success(queue.command(root, "precheck"))

    state = queue.load()
    del state["repos"]["repo-catalog"]
    queue.save(state)
    queue.configure(root, expected=2)


def test_configuration_rejects_unresolvable_base_ref(queue):
    root = queue.project("catalog")
    queue.configure(root, base="missing-base", expected=2)
    result = queue.command(root, "precheck")
    assert result.returncode == 2, "An invalid base ref must leave the clone unconfigured"
    assert queue.load()["launches"] == [], "Configuration may not start an agent"
    queue.configure(root)


def test_configure_rejects_external_dolt_despite_local_tracker_directory(queue):
    root = queue.project("catalog")
    state = queue.load()
    state["dolt"]["host"] = "tracker.example.invalid"
    queue.save(state)

    queue.configure(root, expected=2)

    assert queue.command(root, "precheck").returncode == 2, "A rejected tracker must leave no active binding"


@pytest.mark.parametrize("command", ["precheck", "run"])
def test_queue_rejects_dolt_host_changed_after_binding(queue, command):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    state = queue.load()
    state["dolt"]["host"] = "tracker.example.invalid"
    queue.save(state)

    result = queue.command(root, command)

    assert queue.load() == state, "An external Dolt must receive no claim or downstream effects"
    assert current_tasks(root) == [], "An external Dolt must not trigger task import"
    assert result.returncode == 2, f"{command} accepted an external Dolt host: {result.stdout}"


def test_configuration_accepts_embedded_dolt_with_local_data_directory(queue):
    root = queue.project("catalog")
    database = queue.tracker / ".beads" / "embeddeddolt"
    database.mkdir()
    state = queue.load()
    state["dolt"] = {"backend": "dolt", "database": "fixture", "data_dir": str(database),
                     "embedded": True, "schema_version": 1}
    queue.save(state)
    queue.card("team-one", "catalog")

    queue.configure(root)

    assert_success(queue.command(root, "precheck"))
    assert queue.load()["cards"]["team-one"]["status"] == "open", "Precheck must leave the ready card unchanged"


def test_empty_or_dependency_blocked_queue_does_not_dispatch(queue):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-base", "catalog", ready=False)
    queue.card("team-followup", "catalog", blockers=("team-base",))
    queue.card("team-other", "gateway")
    before = queue.state_path.read_bytes()

    result = queue.command(root, "precheck")
    assert result.returncode == 1, f"A queue without eligible cards must be idle: {result.stdout} {result.stderr}"
    assert queue.state_path.read_bytes() == before, "Precheck must not claim or modify Beads cards"
    assert_success(queue.command(root, "run"))
    assert not current_tasks(root), "Manual Run now must also enforce the ready filters"
    assert queue.load()["launches"] == [], "An unresolved prerequisite may not trigger a launch"


def test_component_routes_start_code_in_two_prepared_worktrees(queue):
    catalog = queue.project("catalog")
    gateway = queue.project("gateway")
    queue.configure(catalog)
    queue.configure(gateway)
    queue.card("team-one", "catalog")
    queue.card("team-two", "gateway")
    queue.card("team-unapproved", "catalog", ready=False)
    before = queue.state_path.read_bytes()
    assert_success(queue.command(catalog, "precheck"))
    assert queue.state_path.read_bytes() == before, "An actionable precheck may not reserve the card"

    for root, issue_id in ((catalog, "team-one"), (gateway, "team-two")):
        result = queue.command(root, "run")
        assert_success(result)
        assert isinstance(json.loads(result.stdout)["status"], str)
        task, = current_tasks(root)
        assert task["title"].endswith(issue_id)
        assert task["acceptance_criteria"] == ["Tests stay green"]
        assert issue_id in task["description"], "Record the source card in the Enki contract"
        state = queue.load()
        assert state["cards"][issue_id]["status"] == "in_progress"
        assert state["cards"][issue_id]["assignee"], "A dispatched card needs a durable Beads owner"
        worktree = worktree_for(queue, root.name)
        assert helper(worktree, "tasks", "get", "--id", task["id"])["task"] == task
        launch = state["launches"][-1]
        assert launch == {"agent": "codex", "worktree": f"repo-{root.name}::{worktree}",
                          "prompt": f"enki code {task['id']}", "prepared": True,
                          **installed_codex_profile(worktree, "balanced")}
    assert queue.load()["cards"]["team-unapproved"]["status"] == "open"


def test_agent_launch_uses_the_installed_code_mode_profile_override(queue, approved_source):
    catalog = Path("docs/llm/pipeline-profiles.toml")
    profiles = approved_source / "flows/agent-pipeline/templates" / catalog
    with profiles.open("a") as stream:
        stream.write('\n[pipelines.code.mode_overrides.balanced]\ncoordinator = "efficient"\n')
    root = queue.project("catalog", source=approved_source)
    queue.configure(root)
    queue.card("team-one", "catalog")

    assert_success(queue.command(root, "run"))

    worktree = worktree_for(queue, "catalog")
    assert (worktree / catalog).read_bytes() == (root / catalog).read_bytes()
    launch, = queue.load()["launches"]
    assert {"model": launch["model"], "effort": launch["effort"]} == installed_codex_profile(worktree, "efficient"), (
        "Orca must launch using the installed code pipeline's balanced mode override"
    )


@pytest.mark.parametrize("acceptance,extra_labels", [("", ()), ("Tests stay green", ("component:gateway",))])
def test_malformed_contract_becomes_visible_block_without_launch(queue, acceptance, extra_labels):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-invalid", "catalog", acceptance=acceptance, extra_labels=extra_labels)

    queue.command(root, "run")

    card = queue.load()["cards"]["team-invalid"]
    assert card["status"] == "blocked", "An invalid card must be blocked on the board"
    assert card.get("notes") or card.get("close_reason"), "The board must disclose the block reason"
    assert not current_tasks(root), "Do not save an invalid contract as an Enki task"
    assert queue.load()["launches"] == []


def test_parallel_runs_claim_at_most_one_card_for_the_binding(queue):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-first", "catalog")
    queue.card("team-second", "catalog")
    barrier = Barrier(2)

    def run():
        barrier.wait(timeout=5)
        return queue.command(root, "run")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(run)
        second = pool.submit(run)
        results = [first.result(), second.result()]

    assert any(result.returncode == 0 for result in results)
    assert len(current_tasks(root)) == 1, "Concurrent intake must produce exactly one saved contract"
    assert worktree_for(queue, "catalog").is_dir()
    state = queue.load()
    assert len(state["launches"]) == 1, "Exactly one agent may own the reservation"
    assert sorted(card["status"] for card in state["cards"].values()) == ["in_progress", "open"]


@pytest.mark.parametrize("effect", ["claim", "create", "launch"])
def test_restart_after_lost_external_reply_reuses_the_existing_effect(queue, effect):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    queue.fault(f"lose_{effect}")

    queue.command(root, "run")
    for _ in range(2):
        queue.command(root, "run")

    assert len(current_tasks(root)) == 1, "Recover the reserved card without duplicate imports"
    assert worktree_for(queue, "catalog").is_dir()
    state = queue.load()
    assert "lose_" + effect not in state["faults"], "The external effect must actually lose its reply"
    assert len(state["launches"]) == 1, "A recovered worktree needs one launch and an uncertain launch cannot be repeated"
    assert state["cards"]["team-one"]["status"] == "in_progress"


@pytest.mark.parametrize("effect", ["create", "launch"])
@pytest.mark.parametrize("expired", [False, True], ids=["replayable", "expired"])
def test_restart_honors_native_orca_retry_receipt_without_fresh_effect(queue, effect, expired):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    queue.fault(f"receipt_{effect}")
    if expired:
        queue.fault(f"expire_{effect}")

    for _ in range(3):
        queue.command(root, "run")

    state = queue.load()
    receipt = state["receipts"][effect]
    assert receipt["replays"] == [{"id": receipt["id"], **receipt["invocation"]}], (
        "Retry must use the original Orca receipt, arguments and working directory"
    )
    assert len(current_tasks(root)) == 1, "Receipt recovery must reuse the imported task"
    assert len(state["worktrees"]) == (0 if expired and effect == "create" else 1)
    assert len(state["launches"]) == (0 if expired else 1), "Expiry must leave the attempt unresolved"
    assert state["cards"]["team-one"]["status"] == "in_progress"
    assert not state["cards"]["team-one"].get("notes")


def test_reconfigure_active_binding_leaves_original_attempt_owned(queue):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    assert_success(queue.command(root, "run"))
    original = queue.load()["cards"]["team-one"]

    queue.configure(root, "gateway", expected=2)

    assert queue.load()["cards"]["team-one"] == original
    assert len(current_tasks(root)) == 1
    assert len(queue.load()["launches"]) == 1


@pytest.mark.parametrize("scenario", ["without-seal", "wrong-command", "reassigned"])
def test_completed_task_requires_matching_report_and_current_beads_owner(queue, scenario):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    assert_success(queue.command(root, "run"))
    attest(root, queue, command="fix" if scenario == "wrong-command" else "code",
           seal=scenario != "without-seal")
    if scenario == "reassigned":
        queue.fault("reassign_on_update")

    queue.command(root, "run")

    card = queue.load()["cards"]["team-one"]
    assert card["status"] == "in_progress", f"Unsafe completion closed or changed a card: {scenario}"
    assert not card.get("notes"), "Unverified results or lost ownership cannot publish writeback"
    assert len(queue.load()["launches"]) == 1
    if scenario == "reassigned":
        assert card["assignee"] == "different-owner"


@pytest.mark.parametrize("artifact_kind", ["stale-paused", "unrelated"])
def test_completed_task_waits_for_published_report_from_current_seal(queue, artifact_kind):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    assert_success(queue.command(root, "run"))
    paused_report = queue.directory / "paused.html"
    run_id = attest(root, queue, paused_report=paused_report if artifact_kind == "stale-paused" else None)
    artifact = worktree_for(queue, "catalog") / ".enki" / "runs" / run_id / "report.html"
    completed_html = artifact.read_bytes()
    other_html = (paused_report.read_bytes() if artifact_kind == "stale-paused"
                  else b"<!doctype html><html><title>Unrelated document</title></html>")
    assert completed_html != other_html
    artifact.write_bytes(other_html)

    queue.command(root, "run")

    card = queue.load()["cards"]["team-one"]
    assert card["status"] == "in_progress", f"Published {artifact_kind} HTML must never close this card"
    assert not card.get("notes"), "Unverified HTML must not publish board results"
    artifact.write_bytes(completed_html)
    assert_success(queue.command(root, "run"))
    closed = queue.load()["cards"]["team-one"]
    assert closed["status"] == "closed", "The matching rendered report must allow writeback"
    assert run_id in closed["notes"]


def test_verified_completion_with_lost_writeback_receipt_closes_once(queue):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    assert_success(queue.command(root, "run"))
    run_id = attest(root, queue)
    queue.fault("lose_update")

    queue.command(root, "run")
    assert_success(queue.command(root, "run"))

    card = queue.load()["cards"]["team-one"]
    assert card["status"] == "closed"
    assert run_id in card["notes"], "Include the verified attempt on the card"
    assert VERIFICATION in card["notes"], "Include Enki's verification on the card"
    assert "report.html" in card["notes"], "Include the report location on the card"
    assert card["notes"].count(VERIFICATION) == 1, "A lost writeback reply cannot duplicate the result"
    assert len(current_tasks(root)) == 1
    assert len(queue.load()["launches"]) == 1


def test_explicitly_reopened_and_unassigned_card_launches_a_fresh_attempt(queue):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    assert_success(queue.command(root, "run"))
    attest(root, queue)
    assert_success(queue.command(root, "run"))
    completed = queue.load()
    original_card = completed["cards"]["team-one"]
    assert original_card["status"] == "closed" and original_card["metadata"]["enki_result"]
    assert_success(queue.command(root, "run"))
    assert queue.load() == completed, "A terminal card must remain idle until explicitly requeued"

    original_card.update(status="open", assignee=None)
    queue.save(completed)
    assert_success(queue.command(root, "run"))
    assert_success(queue.command(root, "run"))

    state = queue.load()
    assert state["cards"]["team-one"]["status"] == "in_progress"
    assert len(current_tasks(root)) == 2, "An explicit reopen needs a new saved task"
    first, second = state["launches"]
    assert second["worktree"] != first["worktree"], "An explicit reopen needs a fresh worktree"
    assert second["prompt"] != first["prompt"], "The fresh launch must select the new task"


def test_blocked_enki_attempt_returns_its_reason_to_beads(queue):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("team-one", "catalog")
    assert_success(queue.command(root, "run"))
    attest(root, queue, outcome="blocked")

    queue.command(root, "run")

    card = queue.load()["cards"]["team-one"]
    assert card["status"] == "blocked"
    assert "Dependency owner approval is required" in card["notes"]
