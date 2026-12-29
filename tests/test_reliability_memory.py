import fcntl
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event, current_thread

import pytest

from boundary_support import REPO_ROOT, write
from enki import memory as api
from enki.outbox import Outbox
from test_memory import memory, memory_api as memory_api, payload, repository as repository, use_external
from test_worktree import assert_success, create_task, execute, new_worktree, prepare


@pytest.mark.parametrize("source_tree", [False, True])
def test_export_filters_only_shipped_decisions_in_installed_project(repository, source_tree):
    approved = "docs/llm/decisions/0007-coordinator.md"
    user = "docs/llm/decisions/0042-project.md"
    assert_success(execute(repository, "-m enki.cli", "install", repository, "--source-dir", REPO_ROOT))
    payload(use_external(repository))
    write(repository, user, "# Local decision\n")
    if source_tree:
        write(repository, "src/enki/cli.py", "# Source checkout marker\n")
        write(repository, "flows/agent-pipeline/templates/AGENTS.md", "# Source checkout marker\n")
    assert (repository / approved).is_file()
    result = payload(memory(repository, "export", "--dry-run"))

    entries = {entry["source"] for entry in result["entries"]}
    assert user in entries
    assert (approved in entries) is source_tree


def test_import_linked_checkout_includes_shared_task_and_parent_milestone(repository):
    assert_success(execute(repository, "-m enki.cli", "install", repository, "--source-dir", REPO_ROOT))
    child = new_worktree(repository, "importer")
    assert_success(prepare(repository, child))
    write(repository, "docs/llm/milestones/42-shared.md", "# Shared milestone\n")
    create_task(repository, "Shared task", "--milestone", "42")
    assert not (child / "docs/llm/milestones/42-shared.md").exists()
    payload(use_external(repository))
    primary_entries = payload(memory(repository, "import", "--dry-run"))["entries"]

    linked_entries = payload(memory(child, "import", "--dry-run"))["entries"]

    selected = {"task-create", "milestone"}
    assert selected <= {entry["kind"] for entry in primary_entries}
    assert [entry for entry in linked_entries if entry["kind"] in selected] == [
        entry for entry in primary_entries if entry["kind"] in selected
    ]


def test_autosync_flushes_operation_enqueued_during_worker_handoff(tmp_path, monkeypatch):
    outbox = Outbox(tmp_path / "outbox.sqlite", "http://isolated.invalid", "project")
    first_drained = Event()
    successor_saw_lock = Event()
    flush = api.flush_outbox
    lock = fcntl.flock

    def pause_after_empty_result(active_outbox, settings):
        result = flush(active_outbox, settings)
        if current_thread().name.startswith("departing") and not first_drained.is_set():
            assert result["ready"] == 0
            first_drained.set()
            assert successor_saw_lock.wait(timeout=5), "Successor never attempted to own the worker handoff"
        return result

    def signal_successor_attempt(file, mode):
        if not current_thread().name.startswith("successor"):
            return lock(file, mode)
        if not (mode & fcntl.LOCK_NB):
            successor_saw_lock.set()
            return lock(file, mode)
        try:
            return lock(file, mode)
        finally:
            successor_saw_lock.set()

    monkeypatch.setattr(api, "flush_outbox", pause_after_empty_result)
    monkeypatch.setattr(fcntl, "flock", signal_successor_attempt)
    monkeypatch.setattr(api, "call_rpc", lambda _, operation, **data: {"accepted": data["value"]})
    with (
        ThreadPoolExecutor(max_workers=1, thread_name_prefix="departing") as first,
        ThreadPoolExecutor(max_workers=1, thread_name_prefix="successor") as second,
    ):
        departing = first.submit(api.watch_outbox, outbox, {})
        assert first_drained.wait(timeout=5), "Worker never reached the empty-queue handoff"
        key = outbox.enqueue("synthetic-resource", "synthetic", {"value": "record"})
        successor = second.submit(api.watch_outbox, outbox, {})
        successor.result(timeout=10)
        departing.result(timeout=10)

    receipt = outbox.get(key)
    assert receipt["result"] == {"accepted": "record"}, receipt
    assert outbox.summary()["pending"] == 0


def test_repeated_export_reports_existing_blocking_conflict(repository, memory_api, monkeypatch):
    monkeypatch.setenv("ENKI_MEMORY_AUTOSYNC", "0")
    url, responses, seen = memory_api
    document = "docs/llm/decisions/0042-project.md"
    write(repository, document, "# Proposed project decision\n")
    payload(use_external(repository, url=url))
    responses.extend([(409, {"code": "PT409"}), (200, [])])
    first = memory(repository, "export", "--file", document)
    assert first.returncode == 2, first.stderr + first.stdout
    conflict, = json.loads(first.stdout)["entries"]
    assert conflict["status"] == "conflict"
    prior_requests = seen.copy()

    retry = memory(repository, "export", "--file", document)

    assert retry.returncode == 2, retry.stdout + retry.stderr
    receipt, = json.loads(retry.stdout)["entries"]
    assert receipt["id"] == conflict["id"]
    assert receipt.get("error")
    assert seen == prior_requests, "A known unresolved conflict must block network retry"


@pytest.mark.parametrize("receipt_version", [1, 2])
def test_offline_snapshot_keeps_confirmed_alias_without_replacing_current_body(
    tmp_path, monkeypatch, receipt_version
):
    outbox = Outbox(tmp_path / "outbox.sqlite", "http://isolated.invalid", "project")
    current = {"key": "T-1", "id": "T-1", "kind": "task", "version": 2,
               "aliases": ["T-1"], "data": {"title": "Current task body"}}
    outbox.remember({"data": {"tasks": [current], "documents": []}}, name="repository_read:{}")
    data = {"action": "task-create", "key": "T-9", "data": {"record": {}}, "expected": 0}
    outbox.enqueue("task:T-9", "repository_apply", data)
    receipt = {**current, "key": "T-9", "version": receipt_version, "aliases": ["T-1", "T-9"]}
    if receipt_version < current["version"]:
        receipt["data"] = {"title": "Earlier task body"}
    outbox.flush(lambda *_: receipt, lambda _: "failed")

    def unavailable(*a, **k):
        raise api.MemoryUnavailable("offline fixture")

    monkeypatch.setattr(api, "call_rpc", unavailable)
    task, = api.repository_snapshot(outbox, {})["tasks"]

    assert set(task["aliases"]) == {"T-1", "T-9"}
    assert task["data"] == current["data"] and task["version"] == current["version"]
