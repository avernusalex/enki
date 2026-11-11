"""Coordinator initialization and evidence freshness through the installed CLI."""

import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

from boundary_support import git, write
from enki import cli


DATABASE = Path(".enki/project.sqlite3")
CLAIM = "Статус пользователя берётся из API"


def project(*args, cwd=None):
    return subprocess.run(
        [sys.executable, "-B", "-m", "enki.cli", "project", *map(str, args)],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


def require_success(result):
    assert result.returncode == 0, result.stderr + result.stdout


def set_knowledge(root, repo, source="schema.txt", claim=CLAIM):
    return project("knowledge", "set", "user-status", "--root", root,
                   "--claim", claim, "--repo", repo, "--source", source)


def entries(root):
    result = project("knowledge", "list", "--root", root)
    require_success(result)
    return json.loads(result.stdout)["entries"]


@pytest.fixture
def component(tmp_path):
    root = tmp_path / "api"
    root.mkdir()
    git(root, "init", "--quiet")
    write(root, "schema.txt", "status: active\n")
    git(root, "add", "schema.txt")
    git(root, "commit", "--quiet", "-m", "Baseline schema")
    return root


@pytest.mark.parametrize("explicit", [True, False], ids=["path", "cwd"])
def test_init_creates_coordinator_workspace_without_git(tmp_path, explicit):
    root = tmp_path / "coordinator"
    root.mkdir()
    args = [root] if explicit else []

    require_success(project("init", *args, cwd=root))

    assert "coordinator" in (root / "AGENTS.md").read_text().lower()
    assert "AGENTS.md" in (root / "CLAUDE.md").read_text()
    assert (root / DATABASE).is_file()
    assert not (root / ".git").exists()
    assert entries(root) == []


def test_repeated_init_preserves_instructions_and_knowledge(tmp_path, component):
    root = tmp_path / "coordinator"
    root.mkdir()
    require_success(project("init", root))
    require_success(set_knowledge(root, component))
    instructions = {name: (root / name).read_bytes() for name in ("AGENTS.md", "CLAUDE.md")}
    previous = entries(root)

    require_success(project("init", root))

    assert {name: (root / name).read_bytes() for name in instructions} == instructions
    assert entries(root) == previous
    assert len(previous) == 1 and previous[0]["claim"] == CLAIM


@pytest.mark.parametrize("filename", ["AGENTS.md", "CLAUDE.md"])
def test_init_rejects_existing_foreign_instructions_without_creating_files(tmp_path, filename):
    original = write(tmp_path, filename, "Existing project rules\n")

    result = project("init", tmp_path)

    assert result.returncode != 0
    assert original.read_text() == "Existing project rules\n"
    assert list(tmp_path.iterdir()) == [original]


@pytest.mark.parametrize("managed_path", ["AGENTS.md", "CLAUDE.md", ".enki", str(DATABASE)])
def test_init_rejects_symlinked_managed_paths(tmp_path, managed_path):
    root = tmp_path / "coordinator"
    link = root / managed_path
    link.parent.mkdir(parents=True)
    target = tmp_path / "outside"
    link.symlink_to(target, target_is_directory=managed_path == ".enki")

    result = project("init", root)

    assert result.returncode != 0
    assert link.is_symlink()
    assert not target.exists()


def test_init_can_retry_after_database_creation_fails(tmp_path, monkeypatch):
    connect = sqlite3.connect

    def deny_schema_creation(*args, **kwargs):
        db = connect(*args, **kwargs)

        def authorize(action, *_):
            return sqlite3.SQLITE_DENY if action == sqlite3.SQLITE_CREATE_TABLE else sqlite3.SQLITE_OK

        db.set_authorizer(authorize)
        return db

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", deny_schema_creation)
        assert cli.main(["project", "init", str(tmp_path)]) != 0

    assert not (tmp_path / DATABASE).exists()
    require_success(project("init", tmp_path))
    assert entries(tmp_path) == []


def test_init_can_retry_after_partial_instruction_write(tmp_path, monkeypatch):
    open_file = io.open
    interrupted = []

    def fail_instruction_write(file, mode="r", *args, **kwargs):
        stream = open_file(file, mode, *args, **kwargs)
        if any(flag in mode for flag in "wax"):
            write_chunk = stream.write

            def write_prefix_then_fail(content):
                write_chunk(content[:8])
                interrupted.append(True)
                raise OSError("simulated interruption during instruction write")

            stream.write = write_prefix_then_fail
        return stream

    with monkeypatch.context() as patch:
        patch.setattr(io, "open", fail_instruction_write)
        assert cli.main(["project", "init", str(tmp_path)]) != 0

    assert interrupted == [True]
    assert not (tmp_path / "AGENTS.md").exists()
    require_success(project("init", tmp_path))
    assert (tmp_path / "AGENTS.md").is_file()
    assert (tmp_path / "CLAUDE.md").is_file()


@pytest.mark.parametrize("change", ["dirty", "revision", "missing"])
def test_knowledge_list_marks_changed_evidence_stale(tmp_path, component, change):
    root = tmp_path / "coordinator"
    root.mkdir()
    require_success(project("init", root))
    require_success(set_knowledge(root, component))
    original, = entries(root)
    assert original["key"] == "user-status"
    assert original["claim"] == CLAIM
    assert original["stale"] is False

    if change == "dirty":
        write(component, "schema.txt", "status: suspended\n")
    elif change == "revision":
        git(component, "commit", "--allow-empty", "--quiet", "-m", "Advance revision")
    else:
        (component / "schema.txt").unlink()

    current, = entries(root)
    assert current["key"] == "user-status"
    assert current["claim"] == CLAIM
    assert current["stale"] is True


def test_knowledge_set_refreshes_existing_key_from_current_evidence(tmp_path, component):
    root = tmp_path / "coordinator"
    root.mkdir()
    require_success(project("init", root))
    require_success(set_knowledge(root, component))
    write(component, "schema.txt", "state: suspended\n")

    require_success(set_knowledge(root, component, claim="Use state instead of status"))

    refreshed, = entries(root)
    assert refreshed["key"] == "user-status"
    assert refreshed["claim"] == "Use state instead of status"
    assert refreshed["stale"] is False


@pytest.mark.parametrize("invalid", ["escape", "absolute", "symlink", "not-git"])
def test_knowledge_set_rejects_invalid_evidence_without_storing_it(tmp_path, component, invalid):
    root = tmp_path / "coordinator"
    root.mkdir()
    require_success(project("init", root))
    outside = write(tmp_path, "outside.txt", "outside the component\n")
    (component / "link.txt").symlink_to(component / "schema.txt")
    repo, source = {
        "escape": (component, "../outside.txt"),
        "absolute": (component, outside),
        "symlink": (component, "link.txt"),
        "not-git": (tmp_path, "outside.txt"),
    }[invalid]

    result = set_knowledge(root, repo, source=source)

    assert result.returncode != 0
    assert entries(root) == []
