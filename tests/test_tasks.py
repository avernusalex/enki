"""Persistent task contracts through the standalone helper's public CLI."""
from __future__ import annotations

import copy
from datetime import datetime
import importlib
import json
from pathlib import Path

import pytest


@pytest.fixture
def task_cli(capsys, tmp_path):
    root = tmp_path / "project"
    root.mkdir()

    def call(operation, *args, expected=0, project=root):
        main = importlib.import_module("enki.tasks").main
        code = main([operation, "--root", str(project), *map(str, args)])
        output = capsys.readouterr()
        assert code == expected, output.out + output.err
        result = json.loads(output.out)
        assert isinstance(result, dict), "Task operations emit a single JSON object"
        if expected:
            assert isinstance(result.get("error"), str) and result["error"]
        elif operation == "list":
            assert set(result) == {"schema_version", "tasks"}
            assert result["schema_version"] == 1
        else:
            assert set(result) == {"schema_version", "task", "path", "changed"}
            assert result["schema_version"] == 1
            assert type(result["changed"]) is bool
            assert Path(result["path"]).is_absolute()
        return result

    return root, call


def create(call, *args):
    return call("create", "--title", "Фильтр 🐍", "--description", "Показывать выбранный статус",
                "--acceptance", "Видны только выбранные записи", *args)


def transition(call, status, *args, ident="T-001", flow="fix", run="run-1", expected=0):
    return call("transition", "--id", ident, "--status", status,
                "--flow", flow, "--run-id", run, *args, expected=expected)


def milestone(root, name="01-search.md"):
    path = root / "docs/llm/milestones" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("# Search\n\n## Constraints\nKeep existing ordering.\n")
    return path


def test_create_persists_unicode_contract_and_only_task_record(task_cli):
    root, call = task_cli
    result = create(call, "--acceptance", "Сброс возвращает все записи")
    record = result["task"]

    assert result["changed"] is True
    assert record["id"] == "T-001"
    assert record["title"] == "Фильтр 🐍"
    assert record["description"] == "Показывать выбранный статус"
    assert record["acceptance_criteria"] == ["Видны только выбранные записи", "Сброс возвращает все записи"]
    assert record["milestone"] is None
    assert record["status"] == "todo"
    assert record["verification"] == []
    assert set(record) == {"schema_version", "id", "title", "description", "acceptance_criteria",
                           "milestone", "status", "created_at", "updated_at", "verification", "history"}
    assert record["created_at"] == record["updated_at"]
    assert record["created_at"].endswith("Z")
    assert datetime.fromisoformat(record["created_at"].replace("Z", "+00:00")).utcoffset().total_seconds() == 0
    assert record["history"] == [{"timestamp": record["created_at"], "from": None, "to": "todo",
                                   "flow": None, "run_id": None, "reason": "", "verification": []}]
    path = root / "docs/llm/tasks/T-001.json"
    assert Path(result["path"]) == path
    assert json.loads(path.read_text()) == record
    assert [p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()] == ["docs/llm/tasks/T-001.json"]
    assert call("get", "--id", "T-001")["task"] == record
    assert call("get", "--id", "T-001")["changed"] is False


def test_empty_list_does_not_create_store(task_cli):
    root, call = task_cli
    assert call("list")["tasks"] == []
    assert list(root.iterdir()) == []


@pytest.mark.parametrize("operation,args", [
    ("get", ["--id", "T-001"]), ("delete", ["--id", "T-001"]),
    ("transition", ["--id", "T-001", "--status", "in_progress", "--flow", "fix", "--run-id", "r"]),
    ("create", ["--title", "", "--description", "Goal", "--acceptance", "Result"]),
    ("create", ["--title", "Title", "--description", " ", "--acceptance", "Result"]),
    ("create", ["--title", "Title", "--description", "Goal", "--acceptance", "\t"]),
    ("create", ["--title", "Title", "--description", "Goal"]),
    ("run", []),
])
def test_missing_or_invalid_input_rejects_without_creating_store(task_cli, operation, args):
    root, call = task_cli
    call(operation, *args, expected=2)
    assert list(root.iterdir()) == []


def test_id_allocation_uses_maximum_including_deleted_without_filling_gaps(task_cli):
    root, call = task_cli
    first = create(call)
    second = create(call)
    call("delete", "--id", second["task"]["id"])
    first_path = Path(first["path"])
    record = json.loads(first_path.read_text())
    record["id"] = "T-1000"
    renamed = first_path.with_name("T-1000.json")
    renamed.write_text(json.dumps(record))
    first_path.unlink()

    result = create(call)

    assert result["task"]["id"] == "T-1001"
    assert [r["id"] for r in call("list", "--include-deleted")["tasks"]] == ["T-002", "T-1000", "T-1001"]
    assert (root / "docs/llm/tasks/T-002.json").is_file()


@pytest.mark.parametrize("selector", ["1", "01", "01-search", "01-search.md", "docs/llm/milestones/01-search.md"])
def test_milestone_selector_stores_canonical_parent_and_filters(task_cli, selector):
    root, call = task_cli
    parent = milestone(root)
    before = parent.read_bytes()
    standalone = create(call)
    linked = create(call, "--milestone", selector)

    assert linked["task"]["milestone"] == "docs/llm/milestones/01-search.md"
    assert call("list", "--milestone", selector)["tasks"] == [linked["task"]]
    assert call("get", "--id", standalone["task"]["id"])["task"]["milestone"] is None
    assert parent.read_bytes() == before, "Task creation/filtering must not alter parent scope or status"


@pytest.mark.parametrize("selector", ["99", "search", "00-template.md", "../01-search.md",
                                       "/etc/passwd", "docs/llm/milestones/../01-search.md",
                                       "docs/llm/milestones/nested/01-search.md", "docs\\llm\\milestones\\01-search.md"])
def test_invalid_milestone_rejects_without_task_writes(task_cli, selector):
    root, call = task_cli
    milestone(root)
    milestone(root, "00-template.md")
    call(
        "create", "--title", "Title", "--description", "Goal", "--acceptance", "Result",
        "--milestone", selector, expected=2)
    assert not (root / "docs/llm/tasks").exists()
    call("list", "--milestone", selector, expected=2)
    assert not (root / "docs/llm/tasks").exists()


def test_ambiguous_numeric_parent_rejects_and_exact_name_disambiguates(task_cli):
    root, call = task_cli
    milestone(root)
    milestone(root, "01-other.md")
    call("create", "--title", "Title", "--description", "Goal", "--acceptance", "Result",
         "--milestone", "01", expected=2)
    assert not (root / "docs/llm/tasks").exists()
    assert create(call, "--milestone", "01-search")["task"]["milestone"].endswith("01-search.md")


def test_orphaned_parent_does_not_hide_or_prevent_task_deletion(task_cli):
    root, call = task_cli
    parent = milestone(root)
    result = create(call, "--milestone", "01")
    parent.unlink()

    assert call("get", "--id", "T-001")["task"] == result["task"]
    assert call("list")["tasks"] == [result["task"]]
    assert call("delete", "--id", "T-001")["task"]["status"] == "deleted"


def test_soft_delete_retains_content_history_and_is_byte_idempotent(task_cli):
    _, call = task_cli
    created = create(call)
    deleted = call("delete", "--id", "T-001")
    path = Path(deleted["path"])
    before = path.read_bytes()

    repeat = call("delete", "--id", "T-001")

    assert deleted["changed"] is True and repeat["changed"] is False
    assert deleted["task"]["status"] == "deleted"
    for field in ("title", "description", "acceptance_criteria", "milestone", "created_at"):
        assert deleted["task"][field] == created["task"][field]
    assert deleted["task"]["history"][:-1] == created["task"]["history"]
    assert deleted["task"]["history"][-1]["from"] == "todo"
    assert path.read_bytes() == before
    assert call("list")["tasks"] == []
    assert call("list", "--include-deleted")["tasks"] == [deleted["task"]]
    assert call("get", "--id", "T-001")["task"] == deleted["task"]


@pytest.mark.parametrize("start_flow,resume_flow", [("fix", "full"), ("code", "code")])
def test_lifecycle_keeps_attempt_binding_and_old_evidence_across_resume(task_cli, start_flow, resume_flow):
    _, call = task_cli
    created = create(call)
    transition(call, "in_progress", flow=start_flow)
    blocked = transition(call, "blocked", "--reason", "Need contract clarification", "--verification", "Regression still fails", flow=start_flow)
    resumed = transition(call, "in_progress", flow=resume_flow, run="run-2")
    done = transition(call, "done", "--verification", "Regression PASS; review APPROVE", flow=resume_flow, run="run-2")

    assert blocked["task"]["verification"] == ["Regression still fails"]
    assert resumed["task"]["verification"] == []
    assert resumed["task"]["history"][-2]["verification"] == ["Regression still fails"]
    assert [e["to"] for e in done["task"]["history"]] == ["todo", "in_progress", "blocked", "in_progress", "done"]
    assert done["task"]["verification"] == ["Regression PASS; review APPROVE"]
    assert [(e["flow"], e["run_id"]) for e in done["task"]["history"][1:]] == [
        (start_flow, "run-1"), (start_flow, "run-1"), (resume_flow, "run-2"), (resume_flow, "run-2")]
    assert done["task"]["created_at"] == created["task"]["created_at"]
    assert call("get", "--id", "T-001")["task"] == done["task"]
    assert call("list")["tasks"] == [done["task"]]
    deleted = call("delete", "--id", "T-001")
    assert deleted["task"]["verification"] == done["task"]["verification"]
    assert deleted["task"]["history"][-1]["flow"] is None
    assert deleted["task"]["history"][-1]["run_id"] is None


@pytest.mark.parametrize("flow", ["fix", "code"])
@pytest.mark.parametrize("state,operation,args", [
    ("todo", "transition", ["--status", "done", "--verification", "PASS"]),
    ("todo", "transition", ["--status", "blocked", "--reason", "Missing contract"]),
    ("in_progress", "delete", []),
    ("in_progress", "transition", ["--status", "in_progress"]),
    ("in_progress", "transition", ["--status", "done"]),
    ("in_progress", "transition", ["--status", "blocked"]),
    ("done", "transition", ["--status", "in_progress"]),
    ("deleted", "transition", ["--status", "in_progress"]),
])
def test_illegal_lifecycle_operation_preserves_record_bytes(task_cli, state, operation, args, flow):
    _, call = task_cli
    result = create(call)
    if state in {"in_progress", "done"}:
        transition(call, "in_progress", flow=flow)
    if state == "done":
        transition(call, "done", "--verification", "PASS", flow=flow)
    if state == "deleted":
        call("delete", "--id", "T-001")
    path = Path(result["path"])
    before = path.read_bytes()
    extra = ["--flow", flow, "--run-id", "run-1"] if operation == "transition" else []

    call(operation, "--id", "T-001", *args, *extra, expected=2)

    assert path.read_bytes() == before


@pytest.mark.parametrize("active_flow", ["fix", "code"])
@pytest.mark.parametrize("status,outcome_flow,outcome_run,args", [
    ("done", "full", "run-1", ["--verification", "PASS"]),
    ("done", None, "different-run", ["--verification", "PASS"]),
    ("blocked", "iac", "run-1", ["--reason", "Failure"]),
    ("done", "plan", "run-1", ["--verification", "PASS"]),
])
def test_outcome_requires_same_active_flow_and_run(task_cli, status, outcome_flow, outcome_run, args, active_flow):
    _, call = task_cli
    result = create(call)
    transition(call, "in_progress", flow=active_flow)
    path = Path(result["path"])
    before = path.read_bytes()

    transition(call, status, *args, flow=outcome_flow or active_flow, run=outcome_run, expected=2)

    assert path.read_bytes() == before


@pytest.mark.parametrize("args", [
    ["--flow", "fix", "--run-id", ""],
    ["--flow", "plan", "--run-id", "r"],
    ["--flow", "fix", "--run-id", "r", "--verification", "Cannot attach evidence before execution"],
])
def test_start_rejects_invalid_attempt_without_mutation(task_cli, args):
    _, call = task_cli
    result = create(call)
    path = Path(result["path"])
    before = path.read_bytes()
    call("transition", "--id", "T-001", "--status", "in_progress", *args, expected=2)
    assert path.read_bytes() == before


@pytest.mark.parametrize("ident", ["T-1", "T-0001", "T-000", "../T-001", "/T-001", "T-001/other"])
def test_invalid_task_id_cannot_access_or_mutate_store(task_cli, ident):
    _, call = task_cli
    result = create(call)
    path = Path(result["path"])
    before = path.read_bytes()
    call("get", "--id", ident, expected=2)
    call("delete", "--id", ident, expected=2)
    assert path.read_bytes() == before


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(schema_version=True),
    lambda r: r.update(schema_version=2),
    lambda r: r.update(extra="unknown"),
    lambda r: r.pop("description"),
    lambda r: r.update(acceptance_criteria=[]),
    lambda r: r.update(milestone="../escape.md"),
    lambda r: r.update(id="T-002"),
    lambda r: r.update(status="done"),
    lambda r: r.update(verification=["Unrecorded success"]),
    lambda r: r.update(history=[]),
    lambda r: r["history"][0].update(extra=True),
    lambda r: r["history"][0].update(flow="fix", run_id="unearned"),
    lambda r: r.update(created_at="2026-10-28T12:00:00"),
    lambda r: r.update(updated_at="2026-10-28T12:00:00+02:00"),
])
def test_invalid_record_schema_or_history_rejects_all_store_operations(task_cli, mutation):
    _, call = task_cli
    result = create(call)
    path = Path(result["path"])
    record = copy.deepcopy(result["task"])
    mutation(record)
    path.write_text(json.dumps(record))
    before = path.read_bytes()

    call("list", expected=2)
    call("get", "--id", "T-001", expected=2)
    call("delete", "--id", "T-001", expected=2)
    call("create", "--title", "Another", "--description", "Goal", "--acceptance", "Result", expected=2)

    assert path.read_bytes() == before
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("kind", ["malformed", "duplicate-key"])
def test_malformed_json_and_duplicate_keys_fail_without_overwrite(task_cli, kind):
    _, call = task_cli
    created = create(call)
    path = Path(created["path"])
    content = "{not JSON" if kind == "malformed" else '{"title":"duplicate",' + json.dumps(created["task"])[1:]
    path.write_text(content)
    call("list", expected=2)
    call("delete", "--id", "T-001", expected=2)
    assert path.read_text() == content


def test_noncanonical_record_filename_is_not_silently_omitted(task_cli):
    _, call = task_cli
    result = create(call)
    path = Path(result["path"])
    noncanonical = path.with_name("T-1.json")
    path.rename(noncanonical)
    before = noncanonical.read_bytes()
    call("list", expected=2)
    assert noncanonical.read_bytes() == before


@pytest.mark.parametrize("kind", ["root", "store", "record", "parent"])
def test_symlink_paths_reject_without_following_or_mutating_target(task_cli, tmp_path, kind):
    root, call = task_cli
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel.txt"
    sentinel.write_text("preserve")
    if kind == "root":
        link = tmp_path / "project-link"
        link.symlink_to(root, target_is_directory=True)
        call("list", project=link, expected=2)
    elif kind == "store":
        store = root / "docs/llm/tasks"
        store.parent.mkdir(parents=True)
        store.symlink_to(outside, target_is_directory=True)
        call("create", "--title", "Title", "--description", "Goal", "--acceptance", "Result", expected=2)
    elif kind == "record":
        store = root / "docs/llm/tasks"
        store.mkdir(parents=True)
        (store / "T-001.json").symlink_to(sentinel)
        call("list", expected=2)
    else:
        parents = root / "docs/llm/milestones"
        parents.mkdir(parents=True)
        (parents / "01-search.md").symlink_to(sentinel)
        call("create", "--title", "Title", "--description", "Goal", "--acceptance", "Result",
             "--milestone", "01", expected=2)
    assert sentinel.read_text() == "preserve"
    assert list(outside.iterdir()) == [sentinel]


def test_nondirectory_store_ancestor_rejects_without_mutation(task_cli):
    root, call = task_cli
    ancestor = root / "docs"
    ancestor.write_text("not a directory")
    call("list", expected=2)
    call("create", "--title", "Title", "--description", "Goal", "--acceptance", "Result", expected=2)
    assert ancestor.read_text() == "not a directory"


def test_task_write_fsync_failure_preserves_previous_record_and_cleans_temporary(task_cli, monkeypatch):
    import os

    _, call = task_cli
    created = create(call)
    path = Path(created["path"])
    before = path.read_bytes()

    def fail_fsync(descriptor):
        raise OSError("Injected task durability failure")

    with monkeypatch.context() as fault:
        fault.setattr(os, "fsync", fail_fsync)
        call("delete", "--id", "T-001", expected=2)

    assert path.read_bytes() == before, "Failed write must preserve the prior valid task"
    assert list(path.parent.iterdir()) == [path], "Helper-owned temporary files must be cleaned after failure"
    assert call("delete", "--id", "T-001")["task"]["status"] == "deleted"
