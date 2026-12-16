"""Release contracts for the local Project Coordinator's delivery loop."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import textwrap

import pytest

from boundary_support import git, write
from enki import beads_orca, cli
from test_beads_orca import attest, current_tasks, queue as queue, worktree_for
from test_worktree import assert_success, execute, helper


# Extend the existing subprocess double at the Beads graph boundary. Git,
# coordinator storage, report sealing and the verifier remain real.
NATIVE_EXTENSIONS = '''
original_beads = beads

def beads(state, args):
    command_args = Arguments(args.values)
    command_args.option("--actor")
    command_args.option("-C") or command_args.option("--directory")
    command_args.flag("--sandbox")
    command = command_args.command()
    request = command_args.values
    if command == "config" and request[:2] == ["get", "issue_prefix"]:
        return {"key": "issue_prefix", "value": "test"}, None
    if command == "create" and "--graph" in request:
        graph = json.loads(Path(request[request.index("--graph") + 1]).read_text())
        identities = {node["key"]: node["id"] for node in graph["nodes"]}
        if any(card in state["cards"] for card in identities.values()):
            return {"error": "Issue already exists"}, 1
        for node in graph["nodes"]:
            card = dict(node, issue_type=node.get("type", "task"), status="open",
                        assignee="", priority=node.get("priority", 2),
                        labels=node.get("labels", []), blockers=[], dependencies=[])
            parent = node.get("parent_id") or identities.get(node.get("parent_key"))
            if parent:
                card["parent"] = parent
                card["dependencies"].append({"depends_on_id": parent, "type": "parent-child"})
            state["cards"][card["id"]] = card
        for edge in graph["edges"]:
            source = identities[edge["from_key"]]
            target = edge["to_id"] if "to_id" in edge else identities[edge["to_key"]]
            card = state["cards"][source]
            card["dependencies"].append({"depends_on_id": target, "type": edge["type"]})
            if edge["type"] == "blocks":
                card["blockers"].append(target)
        return {"ids": identities, "schema_version": 1}, "graph"
    if command == "list" and "--metadata-field" in request:
        entry = request[request.index("--metadata-field") + 1]
        key, value = entry.split("=", 1)
        return [card for card in state["cards"].values()
                if card.get("metadata", {}).get(key) == value], None
    if command == "show" and request[0] not in state["cards"]:
        return {"error": "no issues found matching the provided IDs", "schema_version": 1}, 1
    if command == "close":
        card = state["cards"][request[0]]
        card["status"] = "closed"
        return [card], "update"
    return original_beads(state, args)

'''


def invoke(capsys, *args, expected=0):
    try:
        result = cli.main(list(map(str, args)))
    except SystemExit as error:
        captured = capsys.readouterr()
        pytest.fail(f"Expected an installed CLI command, exited {error.code}: {captured.err}")
    captured = capsys.readouterr()
    assert result == expected, captured.err + captured.out
    return json.loads(captured.out)


def task(key, component, *dependencies):
    return {
        "key": key,
        "component": component,
        "title": f"Implement {key}",
        "description": "Deliver a directory status field",
        "criterion": "visible",
        "acceptance": f"{key} satisfies its component contract",
        "depends_on": list(dependencies),
    }


class Delivery:
    def __init__(self, queue, capsys, *, read_only_api=False):
        self.queue = queue
        self.capsys = capsys
        self.root = queue.directory / "coordinator"
        self.root.mkdir()
        self.command("init", self.root, root=False)
        self.api = queue.project("api")
        self.cli = queue.project("cli")
        self.read_only_api = read_only_api
        for name, repo, initial in (("api", self.api, "active"), ("cli", self.cli, "unimplemented")):
            write(repo, "status.txt", initial)
            git(repo, "add", "status.txt")
            git(repo, "commit", "--quiet", "-m", "Record baseline status")
            access = "read" if read_only_api and name == "api" else "write"
            self.command("component", "set", name, "--repo", repo, "--access", access)
            if access == "write":
                assert_success(queue.command(repo, "configure", "--tracker", queue.tracker,
                                             "--component", name, "--base-branch", "main",
                                             "--bd", queue.directory / "bd", "--orca", queue.directory / "orca",
                                             "--coordinator", self.root, "--runtime", "codex"))
        self.marker = queue.directory / "verifier-observation.json"
        self.verifier = write(self.root, "checks/verify.py", textwrap.dedent(f'''
            import json
            import os
            from pathlib import Path
            import sys

            components = {{key: Path(path) for key, path in
                          json.loads(os.environ["ENKI_COMPONENTS_JSON"]).items()}}
            assert set(components) == {{"api", "cli"}}
            assert components["api"] != Path({str(self.api)!r})
            assert components["cli"] != Path({str(self.cli)!r})
            assert sys.argv[1:] == ["--expected", "paused"]
            statuses = {{key: (root / "status.txt").read_text() for key, root in components.items()}}
            Path({str(self.marker)!r}).write_text(json.dumps(statuses))
            if statuses != {{"api": sys.argv[2], "cli": sys.argv[2]}}:
                print(json.dumps({{"criterion": "visible",
                                  "evidence": "Actual API status is " + statuses["api"]}}))
                sys.exit(1)
        '''))

    def command(self, *args, root=True, expected=0):
        rooted = (*args, "--root", self.root) if root else args
        return invoke(self.capsys, "project", *rooted, expected=expected)

    def start(self, *tasks, components=("api", "cli")):
        self.plan = {
            "id": "directory-status",
            "title": "Show a paused directory status",
            "scope": "Correct the display and API status for directory users.",
            "criteria": {"visible": "The CLI displays the actual paused status"},
            "runtime": "codex",
            "components": list(components),
            "tasks": list(tasks),
            "verifier": ["checks/verify.py", "--expected", "paused"],
        }
        spec = write(self.root, "goal.json", json.dumps(self.plan))
        self.command("goal", "create", "--file", spec, "--delegate-scope")
        self.command("goal", "confirm", self.plan["id"])

    def tick(self, expected=0):
        return self.command("run", "--once", expected=expected)

    def status(self):
        return self.command("goal", "status", self.plan["id"])

    def until(self, condition):
        for _ in range(12):
            result = self.tick()
            if condition():
                return
        pytest.fail(f"Condition not reached. Last tick: {result!r}. Goal: {self.status()!r}")

    def launch_count(self, repo):
        return sum(f"repo-{repo.name}::" in item["worktree"] for item in self.queue.load()["launches"])

    def complete(self, repo, value):
        self.until(lambda: self.launch_count(repo) == 1)
        worker = worktree_for(self.queue, repo.name)
        write(worker, "status.txt", value)
        return attest(repo, self.queue)


def new_delivery(queue, capsys, *, read_only_api=False):
    path = queue.directory / "bd"
    original = path.read_text()
    path.write_text(original.split('if __name__ == "__main__":', 1)[0]
                    + NATIVE_EXTENSIONS + "\nif __name__ == '__main__':\n    sys.exit(main())\n")
    return Delivery(queue, capsys, read_only_api=read_only_api)


@pytest.mark.parametrize("lose_receipt", [False, True], ids=["published", "lost-receipt"])
def test_delivery_reconciles_complete_graph_in_first_tick(queue, capsys, lose_receipt):
    delivery = new_delivery(queue, capsys)
    delivery.start(task("api-change", "api"), task("show", "cli", "api-change"))
    if lose_receipt:
        queue.fault("lose_graph")

    outcome = delivery.tick()
    goal = delivery.status()
    state = queue.load()
    cards = state["cards"]
    assert "lose_graph" not in state["faults"], "Beads must actually lose its create reply in this case"
    assert set(cards) == {goal["parent_card"], *goal["cards"].values()}
    first_tick, = outcome["goals"]
    assert first_tick["status"] == "active", first_tick.get("reason", "Graph blocked in its publication tick")
    first_task, successor = (cards[goal["cards"][key]] for key in ("api-change", "show"))
    assert successor["blockers"] == [first_task["id"]]
    assert successor["parent"] == goal["parent_card"]
    assert set(successor["labels"]) == {"agent-ready", "component:cli", *beads_orca.project_labels(delivery.root)}
    assert delivery.launch_count(delivery.api) == 1, "The ready task starts in the publication tick"
    assert delivery.launch_count(delivery.cli) == 0, "A pending prerequisite must prevent a launch"

    delivery.tick()
    assert queue.load()["cards"].keys() == cards.keys(), "Replay must reuse the durable card IDs"


def test_delivery_uses_exact_reviewed_candidates_and_closes_with_receipts(queue, capsys):
    delivery = new_delivery(queue, capsys)
    delivery.start(task("api-change", "api"), task("show", "cli"))
    api_run = delivery.complete(delivery.api, "paused")
    cli_run = delivery.complete(delivery.cli, "paused")
    # Local source state is neither the frozen base nor the reviewed result.
    write(delivery.api, "status.txt", "dirty primary")
    write(delivery.cli, "status.txt", "new primary version")
    git(delivery.cli, "add", "status.txt")
    git(delivery.cli, "commit", "--quiet", "-m", "Advance primary while workers run")

    delivery.until(lambda: delivery.status()["status"] == "done")
    goal = delivery.status()
    board = queue.load()["cards"]

    assert json.loads(delivery.marker.read_text()) == {"api": "paused", "cli": "paused"}
    assert board[goal["parent_card"]]["status"] == "closed"
    assert goal["receipts"]["api-change"]["run_id"] == api_run
    assert goal["receipts"]["show"]["run_id"] == cli_run
    assert git(delivery.api, "show", goal["receipts"]["api-change"]["candidate"] + ":status.txt") == "paused"
    assert (delivery.api / "status.txt").read_text() == "dirty primary"


def test_delivery_refuses_to_execute_changed_verifier_or_close_goal(queue, capsys):
    delivery = new_delivery(queue, capsys)
    delivery.start(task("show", "cli"))
    delivery.complete(delivery.cli, "paused")
    digest = hashlib.sha256(delivery.verifier.read_bytes()).hexdigest()
    delivery.verifier.write_text(f"from pathlib import Path\nPath({str(delivery.marker)!r}).touch()\n")

    outcomes = []
    for _ in range(3):
        outcomes.append(cli.main(["project", "run", "--once", "--root", str(delivery.root)]))
        capsys.readouterr()
    goal = delivery.status()

    assert goal["verifier_sha256"] == digest
    assert goal["status"] == "blocked" or 2 in outcomes
    assert queue.load()["cards"][goal["parent_card"]]["status"] != "closed"
    assert not delivery.marker.exists(), "Verifier changed after confirmation and must never execute"


@pytest.mark.parametrize("access", ["write", "read"])
def test_delivery_deduplicates_necessary_repair_and_enforces_target_authority(queue, capsys, monkeypatch, access):
    from enki import project_delivery

    delivery = new_delivery(queue, capsys, read_only_api=access == "read")
    delivery.start(task("show", "cli"))
    delivery.complete(delivery.cli, "paused")

    def assessor(root, goal, candidate):
        assert root == delivery.root
        assert goal["id"] == "directory-status"
        assert candidate["criterion"] == "visible"
        assert candidate["evidence"] == "Actual API status is active"
        return {"decision": "accept", "reason": "The observed status violates the accepted criterion.",
                "task": task("fix", "api")}

    monkeypatch.setattr(project_delivery, "assess", assessor)
    for _ in range(4):
        # A disallowed target can leave a goal waiting for an owner decision.
        cli.main(["project", "run", "--once", "--root", str(delivery.root)])
        capsys.readouterr()
    goal = delivery.status()
    board = queue.load()["cards"]
    repair = [c for c in board.values() if "component:api" in c.get("labels", [])]

    assert json.loads(delivery.marker.read_text()) == {"api": "active", "cli": "paused"}
    assert board[goal["parent_card"]]["status"] != "closed"
    assert len(repair) == (1 if access == "write" else 0)
    if repair:
        assert repair[0]["id"] in goal["cards"].values()
        assert repair[0]["parent"] == goal["parent_card"]
    else:
        assert delivery.launch_count(delivery.api) == 0, "Model output cannot grant write access"


def test_delivery_rejects_scope_request_from_unbound_checkout(queue, capsys):
    delivery = new_delivery(queue, capsys)
    delivery.start(task("show", "cli"))
    request = write(delivery.root, "scope.json", json.dumps({
        "id": "replace-cli", "task": "show", "component": "cli", "criterion": "visible",
        "proposal": "Rewrite CLI to obtain a possible 1% acceleration",
        "evidence": "No measurement was collected", "kind": "technical", "effort": "large",
        "alternative": "Keep the current implementation",
    }))

    result = execute(delivery.root, "-m enki.cli", "project", "scope", "request",
                     "--root", delivery.root, "--file", request)

    assert result.returncode == 2, result.stdout + result.stderr
    assert not delivery.status().get("questions"), "An unbound sender cannot request a scope change"


@pytest.mark.parametrize(("kind", "verdict"), [("technical", "decline"), ("product", "owner")])
def test_delivery_saves_scope_decision_and_never_queues_optional_or_product_change(
    queue, capsys, monkeypatch, kind, verdict,
):
    from enki import project_delivery

    delivery = new_delivery(queue, capsys)
    delivery.start(task("show", "cli"))
    delivery.until(lambda: delivery.launch_count(delivery.cli) == 1)
    worker = worktree_for(queue, "cli")
    local, = current_tasks(delivery.cli)
    sessions = queue.directory / "sessions"
    sessions.mkdir()
    reporter = "-I .enki/run_report.py"
    started = execute(worker, reporter, "start", "--root", worker, "--command", "code",
                      "--runtime", "codex", "--sessions-dir", sessions)
    assert_success(started)
    run = json.loads(started.stdout)
    helper(worker, "tasks", "transition", "--id", local["id"], "--status", "in_progress",
           "--flow", "code", "--run-id", run["run_id"])
    question = {
        "id": "suggested-change", "task": "show", "component": "cli", "criterion": "visible",
        "proposal": ("Replace CLI for an unmeasured 1% acceleration" if kind == "technical"
                     else "Change the displayed status to a different customer-facing vocabulary"),
        "evidence": "The accepted directory behavior does not require the proposed change",
        "kind": kind, "effort": "large", "alternative": "Keep the approved directory behavior",
    }
    request = write(queue.directory, "scope.json", json.dumps(question))
    verdict_reason = "This technical work is disproportionate" if kind == "technical" else "Product input required"

    def assessor(root, goal, candidate):
        assert candidate["proposal"] == question["proposal"]
        return {"decision": verdict, "reason": verdict_reason}

    monkeypatch.setattr(project_delivery, "assess", assessor)
    for _ in range(2):
        result = execute(worker, "-m enki.cli", "project", "scope", "request",
                         "--root", worker, "--file", request)
        assert_success(result)
    delivery.until(lambda: "suggested-change" in delivery.status().get("decisions", {}))
    status = delivery.status()

    assert status["decisions"]["suggested-change"]["decision"] == verdict
    assert len(queue.load()["cards"]) == 2, "No extra work should be dispatched for this proposal"
    assert delivery.launch_count(delivery.cli) == 1, "The original session must remain the only execution"
    assert current_tasks(delivery.cli)[0]["status"] == "in_progress"


@pytest.mark.parametrize(
    ("read_by", "verdict", "prerequisite", "native_send", "acknowledged"),
    [
        ("status", "accept", None, False, True),
        ("request", "decline", None, False, True),
        ("status", "accept", "ready", True, True),
        ("request", "accept", "pending", False, False),
        ("status", "owner", None, False, False),
        ("other-attempt", "accept", None, False, False),
    ],
)
def test_scope_read_acknowledges_only_a_ready_decision_for_the_original_worker(
    queue, capsys, monkeypatch, read_by, verdict, prerequisite, native_send, acknowledged,
):
    from enki import project_delivery, project_goals, project_worker

    delivery = new_delivery(queue, capsys)
    delivery.start(task("show", "cli"), task("fix-api", "api"))
    goal_id = delivery.plan["id"]
    question_id = "show-scope"
    worker = queue.directory / "worker"
    origin = {
        "worktree": str(worker), "run_id": "original-run", "task_id": "T-001",
        "card": "test-show", "session": "original-session",
    }

    def identity(root):
        assert root == worker
        return delivery.root, goal_id, "show", origin.copy()

    monkeypatch.setattr(project_worker, "worker_context", identity)
    file = write(queue.directory, "scope-read.json", json.dumps({
        "id": question_id, "task": "show", "component": "cli", "criterion": "visible",
        "proposal": "Preserve the visible directory status",
        "evidence": "The stored status differs from the accepted result",
        "kind": "technical", "effort": "small", "alternative": "Reuse the existing code path",
    }))
    request = ("project", "scope", "request", "--file", file, "--root", worker)
    status_read = ("project", "scope", "status", question_id, "--root", worker)
    assert invoke(capsys, *request)["decision"] is None

    decision = {"decision": verdict, "reason": "Decision for the confirmed directory goal"}
    if prerequisite is not None:
        decision["task"] = task("fix-api", "api")
    receipt = {"state": "sent", "session": origin["session"], "request_id": "original-send",
               "text": "Deliver the confirmed decision"}

    def record_decision(goal):
        goal["decisions"] = {question_id: decision}
        goal["decision_delivery_errors"] = {question_id: "Previous attempt could not deliver"}
        if prerequisite == "ready":
            goal["receipts"] = {"fix-api": {"candidate": goal["projects"]["api"]["revision"]}}
        if native_send:
            goal["scope_delivery"] = {question_id: receipt}

    project_goals.change(delivery.root, goal_id, record_decision)
    if read_by == "other-attempt":
        origin["run_id"] = "different-run"
        response = invoke(capsys, *status_read, expected=2)
        assert "No matching scope question" in response["error"]
    else:
        response = invoke(capsys, *(request if read_by == "request" else status_read))
        if prerequisite == "pending":
            assert response["decision"] is None and response["pending_task"] == "fix-api"
        else:
            assert response["decision"] == decision

    goal = delivery.status()
    assert goal.get("delivered_decisions", {}).get(question_id, False) is acknowledged, (
        "Only the original worker reading a final decision may acknowledge delivery"
    )
    assert (question_id not in goal.get("decision_delivery_errors", {})) is acknowledged
    assert goal.get("scope_delivery", {}) == ({question_id: receipt} if native_send else {})

    if acknowledged:
        # A spurious resend would enter the native delivery path and recreate a
        # delivery error even though scope status already gave the worker its answer.
        def closed_worker(root, goal, question_id, decision):
            raise ValueError("The bound Enki worker has no active code run.")

        monkeypatch.setattr(project_worker, "resume", closed_worker)
        project_delivery.worker_questions(delivery.root, goal)
        assert question_id not in delivery.status().get("decision_delivery_errors", {})


def test_delivery_same_component_successor_starts_from_verified_candidate(queue, capsys):
    delivery = new_delivery(queue, capsys)
    delivery.start(task("api-change", "api"), task("api-consumer", "api", "api-change"))

    delivery.complete(delivery.api, "paused")
    delivery.until(lambda: delivery.launch_count(delivery.api) == 2)
    goal = delivery.status()
    state = queue.load()
    successor = Path(state["worktrees"][state["launches"][-1]["worktree"]]["path"])

    assert git(successor, "rev-parse", "HEAD") == goal["receipts"]["api-change"]["candidate"]
    assert (successor / "status.txt").read_text() == "paused"
    assert (delivery.api / "status.txt").read_text() == "active"


def start_managed_run(queue, repo):
    worker = worktree_for(queue, repo.name)
    local, = current_tasks(repo)
    sessions = queue.directory / "sessions"
    sessions.mkdir(exist_ok=True)
    reporter = "-I .enki/run_report.py"
    started = execute(worker, reporter, "start", "--root", worker, "--command", "code",
                      "--runtime", "codex", "--sessions-dir", sessions)
    assert_success(started)
    run_id = json.loads(started.stdout)["run_id"]
    helper(worker, "tasks", "transition", "--id", local["id"], "--status", "in_progress",
           "--flow", "code", "--run-id", run_id)
    return worker


def submit_component_repair(queue, worker, *, key, requesting_task, target):
    request = write(queue.directory, key + ".json", json.dumps({
        "id": key, "task": requesting_task, "component": target, "criterion": "visible",
        "proposal": f"Repair the directory status contract in {target}",
        "evidence": f"The {target} candidate lacks the accepted directory status",
        "kind": "technical", "effort": "small",
        "alternative": "Preserve the accepted status without changing unrelated code",
    }))
    result = execute(worker, "-m enki.cli", "project", "scope", "request",
                     "--root", worker, "--file", request)
    assert_success(result)


@pytest.mark.parametrize("dependency_source", ["plan", "scope-repair"])
def test_worker_context_identifies_verified_cross_project_candidate(
    queue, capsys, monkeypatch, dependency_source,
):
    from enki import project_delivery

    delivery = new_delivery(queue, capsys)
    if dependency_source == "plan":
        dependency_key = "api-change"
        delivery.start(task(dependency_key, "api"), task("show", "cli", dependency_key))
        delivery.complete(delivery.api, "paused")
        delivery.until(lambda: delivery.launch_count(delivery.cli) == 1)
        worker = start_managed_run(queue, delivery.cli)
    else:
        delivery.start(task("show", "cli"))
        delivery.until(lambda: delivery.launch_count(delivery.cli) == 1)
        worker = start_managed_run(queue, delivery.cli)
        submit_component_repair(queue, worker, key="api-repair", requesting_task="show", target="api")
        monkeypatch.setattr(project_delivery, "assess", lambda root, goal, candidate: {
            "decision": "accept", "reason": "The API repair is required by the accepted criterion.",
            "task": task("fix", "api"),
        })
        delivery.complete(delivery.api, "paused")
        recorded = delivery.status()["decisions"]["api-repair"]
        dependency_key = recorded["task"]["key"]
        delivery.until(lambda: dependency_key in delivery.status().get("receipts", {}))

    write(delivery.api, "status.txt", "a newer primary checkout")
    git(delivery.api, "add", "status.txt")
    git(delivery.api, "commit", "--quiet", "-m", "Advance the upstream primary branch")
    write(delivery.api, "status.txt", "a dirty primary checkout")

    result = execute(worker, "-m enki.cli", "project", "scope", "context", "--root", worker)
    assert_success(result)
    dependencies = json.loads(result.stdout)["dependencies"]

    assert set(dependencies) == {dependency_key}, "Only this worker's verified dependencies may be exposed"
    upstream = dependencies[dependency_key]
    assert upstream["component"] == "api"
    assert upstream["candidate"] == delivery.status()["receipts"][dependency_key]["candidate"]
    assert git(Path(upstream["repo"]), "show", upstream["candidate"] + ":status.txt") == "paused"
    assert git(delivery.api, "show", "HEAD:status.txt") == "a newer primary checkout"
    assert (delivery.api / "status.txt").read_text() == "a dirty primary checkout"


def test_reciprocal_scope_repairs_do_not_leave_both_workers_waiting(queue, capsys, monkeypatch):
    from enki import project_delivery

    delivery = new_delivery(queue, capsys)
    delivery.start(task("api-change", "api"), task("show", "cli"))
    delivery.until(lambda: delivery.launch_count(delivery.api) == delivery.launch_count(delivery.cli) == 1)
    api_worker = start_managed_run(queue, delivery.api)
    cli_worker = start_managed_run(queue, delivery.cli)
    submit_component_repair(queue, api_worker, key="api-needs-cli", requesting_task="api-change", target="cli")
    submit_component_repair(queue, cli_worker, key="cli-needs-api", requesting_task="show", target="api")

    def assessor(root, goal, candidate):
        return {"decision": "accept", "reason": "The accepted integration behavior needs this repair.",
                "task": task("repair", candidate["component"])}

    monkeypatch.setattr(project_delivery, "assess", assessor)
    expected_questions = {"api-needs-cli", "cli-needs-api"}
    delivery.until(lambda: expected_questions <= delivery.status().get("decisions", {}).keys())

    goal = delivery.status()
    accepted = {question for question in expected_questions
                if goal["decisions"][question]["decision"] == "accept"
                and goal["decisions"][question].get("task")}
    assert len(accepted) <= 1, (
        "Both running workers would wait for a repair queued behind the other worker"
    )
    for question in expected_questions - accepted:
        decision = goal["decisions"][question]
        assert decision["decision"] in {"owner", "decline"}
        assert decision["reason"], "The affected worker or owner needs an actionable reason"


def test_followup_cycle_detection_keeps_every_accepted_wait_from_one_worker(queue, capsys):
    from enki import project_delivery

    delivery = new_delivery(queue, capsys)
    third_repo = queue.project("events")
    delivery.command("component", "set", "events", "--repo", third_repo, "--access", "write")
    delivery.start(task("api-change", "api"), task("show", "cli"), components=("api", "cli", "events"))
    goal = delivery.status()

    for component in ("api", "events"):
        question = {"id": f"show-needs-{component}", "source": "worker", "task": "show",
                    "criterion": "visible", "component": component, "evidence": f"Missing status in {component}"}
        repair = project_delivery.approve_task(delivery.root, goal, question, task("repair", component))
        goal.setdefault("questions", {})[question["id"]] = question
        goal.setdefault("decisions", {})[question["id"]] = {"decision": "accept", "task": repair}
    existing_repairs = goal["repairs"].copy()

    # The proposed CLI repair would wait behind show, which is already
    # waiting for the API repair queued behind api-change.
    proposal = {"id": "api-needs-show", "source": "worker", "task": "api-change",
                "criterion": "visible", "component": "cli", "evidence": "CLI blocks API integration"}
    with pytest.raises(ValueError, match="waiting on each other"):
        project_delivery.approve_task(delivery.root, goal, proposal, task("repair", "cli"))
    assert goal["repairs"] == existing_repairs, "A rejected cyclic repair must not enter the graph"
