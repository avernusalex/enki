"""Verify project delivery through the public queue using disposable repositories."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tomllib

import pytest

from boundary_support import git, write
from test_beads_orca import VERIFICATION, current_tasks, queue as queue
from test_worktree import assert_success, execute, helper


GOAL = "directory-status"
FIRST = "team-first"
SECOND = "team-second"


def project_command(root, *args):
    result = execute(root, "-m enki.cli", "project", *args, "--root", root)
    assert_success(result)
    return json.loads(result.stdout)


def task_contract(key, depends_on=()):
    return {
        "key": key,
        "component": "catalog",
        "title": f"Adjust user status ({key})",
        "description": "Use the status supplied by the existing directory contract.",
        "acceptance": f"The directory contract passes for {key}.",
        "criterion": "visible-status",
        "depends_on": list(depends_on),
    }


def managed_labels(coordinator):
    digest = hashlib.sha256(str(coordinator.resolve()).encode("utf-8")).hexdigest()
    return "enki-project", "enki-project-" + digest[:20]


def create_managed_queue(queue, *, runtime="codex", binding_runtime=None, second=False):
    root = queue.project("catalog")
    write(root, "src/app.py", "STATUS = 'active'\n")
    git(root, "add", "src/app.py")
    git(root, "commit", "-m", "Record application baseline")
    coordinator = queue.directory / "coordinator"
    assert_success(execute(root, "-m enki.cli", "project", "init", coordinator))

    configure = queue.command(root, "configure", "--tracker", queue.tracker,
                              "--component", "catalog", "--base-branch", "main",
                              "--bd", queue.directory / "bd", "--orca", queue.directory / "orca",
                              "--coordinator", coordinator, "--runtime", binding_runtime or runtime)
    assert_success(configure)
    project_command(coordinator, "component", "set", "catalog", "--repo", root, "--access", "write")
    write(coordinator, "checks/check.py", "raise SystemExit(0)\n")
    initial = task_contract("show-status")
    cards = {initial["key"]: FIRST}
    tasks = [initial]
    if second:
        follow_up = task_contract("audit-status", ("show-status",))
        tasks.append(follow_up)
        cards[follow_up["key"]] = SECOND
    spec = write(coordinator, "spec.json", json.dumps({
        "id": GOAL, "title": "Show status in directory", "scope": "Catalog application",
        "criteria": {"visible-status": "Display a supported status"}, "components": ["catalog"],
        "runtime": runtime, "tasks": tasks, "verifier": ["checks/check.py"],
    }))
    project_command(coordinator, "goal", "create", "--file", spec, "--delegate-scope")
    project_command(coordinator, "goal", "confirm", GOAL)

    # Emulate graph publication from the trusted controller. Exercise the
    # actual queue with the exact IDs reserved in the same project database.
    from enki import project_goals

    project_goals.change(coordinator, GOAL, lambda goal: goal.update(cards=cards))
    for task in tasks:
        issue_id = cards[task["key"]]
        blockers = tuple(cards[key] for key in task["depends_on"])
        queue.card(issue_id, "catalog", acceptance=task["acceptance"], blockers=blockers,
                   extra_labels=managed_labels(coordinator))
        state = queue.load()
        state["cards"][issue_id].update(title=task["title"], description=task["description"],
                                        metadata={"enki_goal": GOAL, "enki_key": task["key"]})
        queue.save(state)
    return root, coordinator


def active_worktree(queue, root):
    result = queue.command(root, "status")
    assert_success(result)
    return Path(json.loads(result.stdout)["worktree_path"])


def attest_worker(queue, worktree, root, runtime, *, outcome="completed"):
    task = current_tasks(root)[-1]
    reporter = "-I .enki/run_report.py"
    result = execute(worktree, reporter, "start", "--root", worktree, "--command", "code",
                     "--runtime", runtime, "--sessions-dir", queue.directory / "sessions")
    assert_success(result)
    start = json.loads(result.stdout)
    run = Path(start["run_dir"])
    args = ("--id", task["id"], "--flow", "code", "--run-id", start["run_id"])
    helper(worktree, "tasks", "transition", *args, "--status", "in_progress")
    if outcome == "running":
        return start["run_id"], run / "report.html"
    if outcome == "paused":
        event = {"event_id": "scope-pause", "type": "pause", "summary": "Await scope decision"}
        assert_success(execute(worktree, reporter, "event", "--run-dir", run,
                               "--event-json", json.dumps(event)))
        assert_success(execute(worktree, reporter, "finish", "--run-dir", run, "--status", "paused"))
        return start["run_id"], run / "report.html"
    events = [
        {"event_id": "review-start", "type": "invoke", "role": "reviewer", "invocation_id": "review"},
        {"event_id": "review-end", "type": "complete", "invocation_id": "review",
         "status": "completed", "summary": "APPROVE. Independent review passed."},
    ]
    for event in events:
        assert_success(execute(worktree, reporter, "event", "--run-dir", run,
                               "--event-json", json.dumps(event)))
    helper(worktree, "tasks", "transition", *args, "--status", "done", "--verification", VERIFICATION)
    assert_success(execute(worktree, reporter, "finish", "--run-dir", run, "--status", "completed"))
    return start["run_id"], run / "report.html"


def goal_receipts(coordinator):
    from enki import project_goals

    return project_goals.load(coordinator, GOAL).get("receipts", {})


@pytest.mark.parametrize("runtime", ["codex", "claude"])
def test_managed_queue_launches_native_chat_and_accepts_matching_report(queue, runtime):
    root, coordinator = create_managed_queue(queue, runtime=runtime)

    assert_success(queue.command(root, "run"))
    worktree = active_worktree(queue, root)
    launch, = queue.load()["launches"]
    profiles = tomllib.loads((worktree / "docs/llm/model-profiles.toml").read_text())
    coordinator_profile = profiles["roles"]["coordinator"]["profiles"]["balanced"][runtime]
    assert launch["agent"] == runtime, "The selected provider must launch without provider fallback"
    assert launch["surface"] == "chat", "Managed workers require Orca chat for scope replies"
    assert {key: launch[key] for key in coordinator_profile} == coordinator_profile
    write(worktree, "src/app.py", "STATUS = 'paused'\n")
    run_id, report = attest_worker(queue, worktree, root, runtime)

    assert_success(queue.command(root, "run"))

    assert queue.load()["cards"][FIRST]["status"] == "closed", "The matching native report must close this card"
    result = goal_receipts(coordinator)["show-status"]
    assert result["run_id"] == run_id
    assert Path(result["report"]) == report


@pytest.mark.parametrize("invalid", ["task-key", "issue-id", "description", "acceptance", "runtime"])
def test_managed_queue_rejects_card_outside_frozen_contract(queue, invalid):
    binding_runtime = "claude" if invalid == "runtime" else "codex"
    root, coordinator = create_managed_queue(queue, binding_runtime=binding_runtime)
    state = queue.load()
    card = state["cards"][FIRST]
    if invalid == "task-key":
        card["metadata"]["enki_key"] = "unregistered"
    elif invalid == "issue-id":
        card["id"] = "team-forged"
        state["cards"] = {card["id"]: card}
    elif invalid == "description":
        card["description"] = "Rewrite the directory product entirely."
    elif invalid == "acceptance":
        card["acceptance_criteria"] = "Pass without tests."
    queue.save(state)

    queue.command(root, "run")

    assert current_tasks(root) == [], "Unverified authority must be rejected before importing an Enki task"
    assert queue.load()["launches"] == [], "An unauthorized card must never launch a native worker"
    assert goal_receipts(coordinator) == {}


def test_managed_queue_rejects_report_from_a_different_runtime(queue):
    root, coordinator = create_managed_queue(queue, runtime="claude")
    assert_success(queue.command(root, "run"))
    worktree = active_worktree(queue, root)
    write(worktree, "src/app.py", "STATUS = 'paused'\n")
    attest_worker(queue, worktree, root, "codex")

    queue.command(root, "run")

    assert queue.load()["cards"][FIRST]["status"] != "closed"
    assert goal_receipts(coordinator) == {}, "A sealed report from a foreign runtime cannot produce a candidate"


def test_managed_queue_rejects_source_edit_after_successful_report_seal(queue):
    root, coordinator = create_managed_queue(queue)
    assert_success(queue.command(root, "run"))
    worktree = active_worktree(queue, root)
    write(worktree, "src/app.py", "STATUS = 'paused'\n")
    write(worktree, "src/settings.py", "ENABLED = True\n")
    _, report = attest_worker(queue, worktree, root, "codex")
    assert report.is_file()
    write(worktree, "src/settings.py", "ENABLED = False\n")

    queue.command(root, "run")

    assert queue.load()["cards"][FIRST]["status"] != "closed", "Post-seal edits cannot produce a verified closure"
    assert goal_receipts(coordinator) == {}, "The receipt must attest the files that passed review and verification"
    assert (worktree / "src/settings.py").read_text() == "ENABLED = False\n", "Keep post-seal edits intact"


@pytest.mark.parametrize("queue_kind", ["managed", "standalone"])
def test_queue_claims_only_cards_for_its_binding_on_a_shared_board(queue, queue_kind):
    foreign_id = "aaa-foreign-managed"
    legacy_id = "aab-legacy"
    queue.card(foreign_id, "catalog", extra_labels=managed_labels(queue.directory / "another-coordinator"))
    queue.card(legacy_id, "catalog")
    if queue_kind == "managed":
        root, _ = create_managed_queue(queue)
        selected, left_open = FIRST, (foreign_id, legacy_id)
    else:
        root = queue.project("catalog")
        queue.configure(root)
        selected, left_open = legacy_id, (foreign_id,)

    assert_success(queue.command(root, "run"))

    cards = queue.load()["cards"]
    assert cards[selected]["status"] == "in_progress", "Claim the ready card owned by this binding"
    assert all(cards[card_id]["status"] == "open" and not cards[card_id]["assignee"] for card_id in left_open), (
        "A queue must never claim or block another binding's ready card"
    )


def test_managed_queue_holds_terminal_fallback_without_native_chat_identity(queue):
    root, coordinator = create_managed_queue(queue)
    queue.fault("chat_fallback")

    queue.command(root, "run")
    queue.command(root, "run")

    status_result = queue.command(root, "status")
    assert_success(status_result)
    status = json.loads(status_result.stdout)
    assert status["status"] in {"held", "blocked"}, "Terminal fallback cannot bind a resumable chat"
    assert len(queue.load()["launches"]) == 1, "An uncertain or unsupported launch must not retry as new"
    assert goal_receipts(coordinator) == {}


@pytest.mark.parametrize("session_moved", [False, True])
def test_scope_answer_targets_the_original_paused_orca_chat_once(queue, session_moved):
    root, coordinator = create_managed_queue(queue)
    assert_success(queue.command(root, "run"))
    worktree = active_worktree(queue, root)
    run_id, report = attest_worker(queue, worktree, root, "codex", outcome="paused")
    question_id = "replace-status"
    request = write(queue.directory, "scope.json", json.dumps({
        "id": question_id, "task": "show-status", "component": "catalog",
        "criterion": "visible-status", "proposal": "Replace the status implementation for a possible 1% improvement",
        "evidence": "There are no performance measurements", "kind": "technical",
        "effort": "large", "alternative": "Keep the approved implementation",
    }))
    assert_success(execute(worktree, "-m enki.cli", "project", "scope", "request",
                           "--file", request, "--root", worktree))
    from enki import project_goals, project_worker

    answer = {"decision": "decline", "reason": "No measured gain or unmet criterion"}
    project_goals.change(coordinator, GOAL, lambda goal: goal.setdefault("decisions", {}).update({
        question_id: answer,
    }))
    state = queue.load()
    session, = state["agents"]
    original_id = session["orcaSessionId"]
    state["agents"].append({**session, "orcaSessionId": "unrelated-chat"})
    if session_moved:
        session["worktreeId"] = "unrelated-repository::unrelated-worktree"
    else:
        state["agents"][-1]["worktreeId"] = "unrelated-repository::unrelated-worktree"
    queue.save(state)

    for _ in range(2):
        goal = project_goals.load(coordinator, GOAL)
        if session_moved:
            try:
                project_worker.resume(coordinator, goal, question_id, answer)
            except (ValueError, OSError):
                pass
        else:
            project_worker.resume(coordinator, goal, question_id, answer)

    sends = queue.load().get("sends", [])
    if session_moved:
        assert not sends, "Neither a moved session nor a different chat may receive this saved answer"
    else:
        send, = sends
        assert send["recipient"] == original_id
        assert question_id in send["text"], "The worker must reconcile a duplicate by its durable question ID"
    task, = current_tasks(root)
    assert task["status"] == "in_progress"
    assert task["history"][-1]["run_id"] == run_id
    assert report.is_file(), "The original paused report remains associated with the same run"


@pytest.mark.parametrize(
    ("outcome", "restart_runtime"),
    [("running", "test-orca-runtime"), ("running", "new-orca-runtime"),
     ("paused", "new-orca-runtime"), ("completed", "new-orca-runtime")],
    ids=["process-changed", "runtime-and-process-changed", "awaiting-scope", "sealed"],
)
def test_managed_queue_reconciles_original_chat_after_orca_restart(queue, outcome, restart_runtime):
    root, coordinator = create_managed_queue(queue)
    assert_success(queue.command(root, "run"))
    worktree = active_worktree(queue, root)
    run_id, _ = attest_worker(queue, worktree, root, "codex", outcome=outcome)

    if outcome != "completed":
        assert_success(queue.command(root, "run"))
    state = queue.load()
    assert not state.get("sends"), "Polling the original Orca process must leave the active chat alone"
    original, = state["agents"]
    original["state"] = "done"
    state["orca_pid"] = 102
    state["orca_runtime_id"] = restart_runtime
    queue.save(state)

    for _ in range(2):
        assert_success(queue.command(root, "run"))

    state = queue.load()
    assert len(state["launches"]) == 1, "The existing chat must survive queue reconciliation"
    sends = state.get("sends", [])
    if outcome == "running":
        assert len(sends) == 1, "Restart recovery must deliver one wake to the interrupted chat"
        assert sends[0]["recipient"] == original["orcaSessionId"]
        assert run_id in sends[0]["text"], "The wake must name the original run"
    else:
        assert not sends, "An already sealed or paused run does not need a recovery wake"
    task, = current_tasks(root)
    assert task["history"][-1]["run_id"] == run_id
    if outcome == "completed":
        assert state["cards"][FIRST]["status"] == "closed"
        assert goal_receipts(coordinator)["show-status"]["run_id"] == run_id
    else:
        assert task["status"] == "in_progress"


def test_managed_candidate_replays_writeback_and_seeds_successive_task(queue):
    root, coordinator = create_managed_queue(queue, second=True)
    frozen_base = git(root, "rev-parse", "HEAD")
    write(root, "src/private.py", "LOCAL_ONLY = True\n")
    git(root, "add", "src/private.py")
    write(root, "src/app.py", "STATUS = 'draft'\n")
    initial_index = git(root, "write-tree")
    initial_status = git(root, "status", "--short", "--", "src")
    assert_success(queue.command(root, "run"))
    first_worktree = active_worktree(queue, root)
    write(first_worktree, "src/status.py", "VALID = {'active', 'paused'}\n")
    assert git(first_worktree, "ls-files", "src/status.py") == "", "The candidate must include unstaged new source"
    assert (first_worktree / ".enki/tasks.py").is_file(), "The fixture must exercise prepared worktree scaffolding"
    attest_worker(queue, first_worktree, root, "codex")
    queue.fault("lose_update")

    queue.command(root, "run")

    first = goal_receipts(coordinator)["show-status"]
    assert git(root, "rev-parse", first["candidate"] + "^") == frozen_base
    assert git(root, "ls-tree", "-r", "--name-only", first["candidate"]).splitlines() == [
        "src/app.py", "src/status.py",
    ], "Keep reviewed source and omit installed files and unpublished primary changes"
    assert_success(queue.command(root, "run"))
    assert goal_receipts(coordinator)["show-status"] == first, "A lost reply must preserve the already stored candidate"
    assert queue.load()["cards"][FIRST]["status"] == "closed"

    assert_success(queue.command(root, "run"))
    second_worktree = active_worktree(queue, root)
    assert second_worktree != first_worktree
    assert git(second_worktree, "rev-parse", "HEAD") == first["candidate"]
    assert (second_worktree / "src/status.py").read_text() == "VALID = {'active', 'paused'}\n"
    write(second_worktree, "src/app.py", "STATUS = 'paused'\n")
    attest_worker(queue, second_worktree, root, "codex")
    assert_success(queue.command(root, "run"))

    second = goal_receipts(coordinator)["audit-status"]
    assert second["base"] == first["candidate"]
    assert git(root, "rev-parse", second["candidate"] + "^") == first["candidate"]
    assert git(root, "show", second["candidate"] + ":src/app.py") == "STATUS = 'paused'"
    assert git(root, "rev-parse", "HEAD") == frozen_base
    assert git(root, "write-tree") == initial_index
    assert git(root, "status", "--short", "--", "src") == initial_status
