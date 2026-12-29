import hashlib
import json

import pytest

from boundary_support import git, write
from enki import project_acceptance, project_delivery, project_goals
from test_beads_orca import queue as queue
from test_project_worker import GOAL, active_worktree, attest_worker, create_managed_queue, task_contract
from test_worktree import assert_success, execute


def test_managed_precheck_recovers_lost_launch_for_in_progress_task(queue):
    root, _ = create_managed_queue(queue)
    queue.fault("lose_launch")
    queue.command(root, "run")
    worktree = active_worktree(queue, root)
    run_id, _ = attest_worker(queue, worktree, root, "codex", outcome="running")
    assert len(queue.load()["launches"]) == 1

    state_path = root / ".git/enki-beads-orca.json"
    before = state_path.read_bytes()
    check = queue.command(root, "precheck")

    assert state_path.read_bytes() == before
    assert_success(check)
    assert json.loads(check.stdout)["actionable"] is True
    resumed = queue.command(root, "run")
    assert_success(resumed)
    result = json.loads(resumed.stdout)
    assert result["status"] == "running" and result["run_id"] == run_id
    assert len(queue.load()["launches"]) == 1


def test_repair_reuses_a_decision_and_distinguishes_new_observation(queue):
    _, coordinator = create_managed_queue(queue)
    goal = project_goals.load(coordinator, GOAL)
    first_question = {"id": "acceptance-first-revision", "source": "acceptance",
                      "criterion": "visible-status", "evidence": "Status still differs"}
    first = task_contract("repair-first")
    approved = project_delivery.approve_task(coordinator, goal, first_question, first)
    first_key = approved["key"]
    replay = project_delivery.approve_task(coordinator, goal, first_question, first)
    assert replay["key"] == first_key
    second_question = {**first_question, "id": "acceptance-different-revision"}
    second = {**first, "description": "Use the corrected status from the second contract."}

    next_repair = project_delivery.approve_task(coordinator, goal, second_question, second)

    assert next_repair["key"] != first_key
    assert next_repair["description"] == second["description"]
    assert len(goal["tasks"]) == 3


def test_same_repair_decision_rejects_conflicting_contract(queue):
    _, coordinator = create_managed_queue(queue)
    goal = project_goals.load(coordinator, GOAL)
    question = {"id": "acceptance-first-revision", "source": "acceptance",
                "criterion": "visible-status", "evidence": "Status still differs"}
    first = task_contract("repair-first")
    project_delivery.approve_task(coordinator, goal, question, first)
    changed = {**first, "acceptance": "An unrelated outcome now passes."}

    with pytest.raises(ValueError):
        project_delivery.approve_task(coordinator, goal, question, changed)

    assert len(goal["tasks"]) == 2


@pytest.mark.parametrize("replay", ["key", "dependency-order", "changed-acceptance", "omit-file"])
def test_scope_answer_replays_only_equivalent_repair_contracts(queue, replay):
    root, coordinator = create_managed_queue(queue, second=True)
    question_id = "acceptance-first-revision"
    reason = "Restore the confirmed status"
    question = {"id": question_id, "source": "acceptance",
                "criterion": "visible-status", "evidence": "Status still differs"}

    def pending(goal):
        goal.setdefault("questions", {})[question_id] = question
        goal.setdefault("decisions", {})[question_id] = {"decision": "owner"}

    project_goals.change(coordinator, GOAL, pending)
    task = task_contract("proposed-repair", ("show-status", "audit-status"))
    proposal = write(queue.directory, "repair.json", json.dumps(task))
    command = ("project", "scope", "answer", "--root", coordinator, "--goal", GOAL,
               "--question", question_id, "--decision", "approve", "--reason", reason,
               "--file", proposal)
    first = execute(coordinator, "-m enki.cli", *command)
    assert_success(first)
    decision = json.loads(first.stdout)["decision"]
    assert decision.get("proposal_digest")
    key = decision["task"]["key"]
    receipt = {"candidate": git(root, "rev-parse", "HEAD")}
    project_goals.change(coordinator, GOAL, lambda goal: goal.setdefault("receipts", {}).update({key: receipt}))
    amendments = {
        "key": {"key": "another-generated-key"},
        "dependency-order": {"depends_on": list(reversed(task["depends_on"]))},
        "changed-acceptance": {"acceptance": "Display a different customer-facing status."},
    }
    if replay == "omit-file":
        command = command[:-2]
    else:
        proposal.write_text(json.dumps({**task, **amendments[replay]}))

    result = execute(coordinator, "-m enki.cli", *command)

    if replay in {"changed-acceptance", "omit-file"}:
        assert result.returncode != 0, f"{replay} unexpectedly reused the file-backed approval"
    else:
        assert_success(result)
        assert json.loads(result.stdout)["decision"] == decision
    stored = project_goals.load(coordinator, GOAL)
    assert stored["decisions"][question_id] == decision
    assert [item["key"] for item in stored["tasks"]] == ["show-status", "audit-status", key]
    assert stored["receipts"][key] == receipt


def test_scope_answer_replays_retained_task_without_file(queue):
    root, coordinator = create_managed_queue(queue)
    question_id = "acceptance-first-revision"
    question = {"id": question_id, "source": "acceptance",
                "criterion": "visible-status", "evidence": "Status still differs"}
    task = task_contract("retained-repair")

    def pending(goal):
        goal.setdefault("questions", {})[question_id] = question
        goal.setdefault("decisions", {})[question_id] = {"decision": "owner", "task": task}

    project_goals.change(coordinator, GOAL, pending)
    command = ("project", "scope", "answer", "--root", coordinator, "--goal", GOAL,
               "--question", question_id, "--decision", "approve", "--reason", "Restore status")
    first = execute(coordinator, "-m enki.cli", *command)
    assert_success(first)
    answer = json.loads(first.stdout)
    decision = answer["decision"]
    assert "proposal_digest" not in decision
    key = decision["task"]["key"]
    receipt = {"candidate": git(root, "rev-parse", "HEAD")}
    project_goals.change(coordinator, GOAL, lambda goal: goal.setdefault("receipts", {}).update({key: receipt}))

    replay = execute(coordinator, "-m enki.cli", *command)

    assert_success(replay)
    assert json.loads(replay.stdout) == answer
    stored = project_goals.load(coordinator, GOAL)
    assert stored["decisions"][question_id] == decision
    assert len(stored["tasks"]) == 2 and stored["tasks"][-1] == decision["task"]
    assert stored["receipts"][key] == receipt


def test_scope_answer_replays_existing_no_file_decision_with_original_receipt(queue):
    root, coordinator = create_managed_queue(queue)
    question_id = "acceptance-first-revision"
    reason = "Restore status"
    question = {"id": question_id, "source": "acceptance",
                "criterion": "visible-status", "evidence": "Status still differs"}
    receipt = {"candidate": git(root, "rev-parse", "HEAD")}

    def accepted(goal):
        task = project_delivery.approve_task(coordinator, goal, question, task_contract("retained-repair"))
        goal.setdefault("questions", {})[question_id] = question
        goal.setdefault("decisions", {})[question_id] = {
            "decision": "accept", "reason": reason, "by": "owner", "task": task,
        }
        goal.setdefault("receipts", {})[task["key"]] = receipt

    before = project_goals.change(coordinator, GOAL, accepted)
    decision = before["decisions"][question_id]
    key = decision["task"]["key"]

    replay = execute(
        coordinator, "-m enki.cli", "project", "scope", "answer", "--root", coordinator,
        "--goal", GOAL, "--question", question_id, "--decision", "approve", "--reason", reason,
    )

    assert_success(replay)
    assert json.loads(replay.stdout)["decision"] == decision
    stored = project_goals.load(coordinator, GOAL)
    assert stored["decisions"][question_id] == decision
    assert stored["tasks"] == before["tasks"]
    assert stored["receipts"][key] == receipt


def test_verification_supports_component_named_verifier(queue):
    root = queue.project("verifier")
    write(root, "identity.txt", "expected revision")
    git(root, "add", "identity.txt")
    git(root, "commit", "-qm", "verifier component")
    coordinator = queue.directory / "coordinator"
    assert_success(execute(root, "-m enki.cli", "project", "init", coordinator))
    write(coordinator, "working-directory.txt", "coordinator root")
    verifier = write(coordinator, "checks/check.py", """import json
import os
from pathlib import Path

components = json.loads(os.environ["ENKI_COMPONENTS_JSON"])
assert Path("working-directory.txt").read_text() == "coordinator root"
assert Path(components["verifier"], "identity.txt").read_text() == "expected revision"
print("component verified")
""")
    revision = git(root, "rev-parse", "HEAD")
    goal = {"projects": {"verifier": {"repo": str(root)}}, "verifier": ["checks/check.py"],
            "verifier_sha256": hashlib.sha256(verifier.read_bytes()).hexdigest()}

    result = project_acceptance.verification(coordinator, goal, {"verifier": revision})

    assert result["passed"] and result["output"] == "component verified"
    assert result["revisions"] == {"verifier": revision}


@pytest.mark.parametrize("confirmation", ["missing", "stale", "valid"])
def test_claim_recovery_requires_attestation_for_exact_held_attempt(queue, confirmation):
    root = queue.project("catalog")
    queue.configure(root)
    queue.card("ready-next", "catalog")
    state_path = root / ".git/enki-beads-orca.json"
    durable = json.loads(state_path.read_text())
    token = "c0ffeec0ffeec0ffeec0ffeec0ffeec0"
    durable["attempt"] = {"phase": "claim", "token": token}
    state_path.write_text(json.dumps(durable))
    before = queue.load()

    status = queue.command(root, "status")
    assert_success(status)
    assert json.loads(status.stdout).get("attempt_token") == token
    extra = ["--confirm-not-submitted", "--evidence", "Supervisor stopped before spawn"]
    selected = token
    if confirmation == "missing":
        extra = []
    elif confirmation == "stale":
        selected = "0" * len(token)

    recovery = queue.command(root, "recover-claim", "--attempt", selected, *extra)

    if confirmation == "valid":
        assert_success(recovery)
        assert json.loads(recovery.stdout)["status"] == "idle"
        assert json.loads(state_path.read_text())["attempt"] is None
    else:
        assert recovery.returncode != 0
        assert json.loads(state_path.read_text())["attempt"] == durable["attempt"]
    assert queue.load() == before, "Recovery must not modify the external queue"
