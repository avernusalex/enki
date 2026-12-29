"""Prepare real linked Git worktrees for Enki's two memory modes."""

from __future__ import annotations

import json
import os
import shutil
import socket
import stat
import subprocess
import sys
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zipfile import ZipFile

import pytest
from boundary_support import GO_POLICY, REPO_ROOT, git, write

from enki import cli


def execute(root: Path, entrypoint: str, *args: str | Path):
    environment = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                       GIT_ALLOW_PROTOCOL="file")
    for name in ("ORCA_ROOT_PATH", "ORCA_WORKTREE_PATH"):
        environment.pop(name, None)
    return subprocess.run(
        [sys.executable, "-B", *entrypoint.split(), *map(str, args)],
        cwd=root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )


def prepare(primary: Path, child: Path):
    return execute(
        child, "-m enki.cli", "worktree", "prepare", child,
        "--from", primary, "--source-dir", REPO_ROOT,
    )


def assert_success(result):
    assert result.returncode == 0, result.stderr + result.stdout


def helper(root: Path, name: str, *args: str):
    result = execute(root, f"-I .enki/{name}.py", *args, "--root", root)
    assert_success(result)
    return json.loads(result.stdout)


def create_task(root: Path, title: str, *args: str):
    return helper(root, "tasks", "create", "--title", title,
                  "--description", "Verify worktree integration", "--acceptance", "Task is shared", *args)


def new_worktree(primary: Path, branch: str) -> Path:
    child = primary.parent / f"worktree {branch}"
    git(primary, "worktree", "add", "--quiet", "-b", branch, str(child))
    return child


@pytest.fixture
def project(tmp_path):
    root = tmp_path / "primary"
    root.mkdir()
    git(root, "init", "--quiet", "--initial-branch=main")
    git(root, "commit", "--quiet", "--allow-empty", "-m", "initial")
    return root


@pytest.fixture
def primary(project):
    root = project
    assert_success(execute(root, "-m enki.cli", "install", root, "--source-dir", REPO_ROOT))
    return root


@pytest.fixture
def approved_source(tmp_path):
    source = tmp_path / "approved source"
    for path in ("flows", "scripts", "src/enki"):
        shutil.copytree(REPO_ROOT / path, source / path,
                        ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
    instructions = source / "flows/agent-pipeline/templates/AGENTS.md"
    instructions.write_text(instructions.read_text() + "\n# Approved source fixture\n")
    git(source, "init", "--quiet", "--initial-branch=main")
    git(source, "add", ".")
    git(source, "commit", "--quiet", "-m", "Approved Enki source")
    return source


def test_prepare_initializes_ignored_install_and_preserves_owned_context(primary):
    copied = {
        "docs/llm/ownership.toml": GO_POLICY,
        "docs/llm/tech-debt.md": "# Service debt\n",
        "docs/llm/audit/codebase.md": "# Audited project\n\nTemplate-Version: 1\n",
        "docs/llm/ops/iac.md": "# Service IaC\n\nTemplate-Version: 3\n",
        "docs/llm/decisions/001-storage.md": "# Storage decision\n",
        "docs/llm/milestones/01-demo.md": "# Demo milestone\n",
    }
    for path, content in copied.items():
        write(primary, path, content)
    tracked = "docs/llm/decisions/0003-task-records.md"
    write(primary, tracked, "# Main checkout's ignored copy\n")
    primary_state = write(primary, "docs/llm/STATE.md", "# Primary run in progress\n")
    scratch = write(primary, ".enki/runs/do-not-copy.json", '{"run": "primary"}\n')
    child = new_worktree(primary, "feature")
    assert not (child / "AGENTS.md").exists()
    assert not (child / ".enki/tasks.py").exists()
    branch_doc = write(child, tracked, "# Branch-owned decision\n")
    git(child, "add", "-f", tracked)
    git(child, "commit", "--quiet", "-m", "Branch-specific decision")

    assert_success(prepare(primary, child))

    for path, content in copied.items():
        assert (child / path).read_text() == content, f"Missing or altered project context: {path}"
    assert branch_doc.read_text() == "# Branch-owned decision\n", "Setup overwrote a tracked decision"
    assert primary_state.read_text() != (child / "docs/llm/STATE.md").read_text()
    assert not (child / scratch.relative_to(primary)).exists()
    for path in (
        "AGENTS.md", "CLAUDE.md", ".codex/agents/developer.toml", ".claude/agents/developer.md",
        ".opencode/agents/developer.md", ".enki/boundary_guard.py", ".enki/tasks.py", ".enki/memory.py",
    ):
        assert (child / path).is_file(), f"Enki runtime is missing {path}"
        assert git(child, "check-ignore", path) == path
    updated = write(child, "docs/llm/ops/iac.md", "# Worktree ops\n\nTemplate-Version: 3\n")
    assert_success(prepare(primary, child))
    assert updated.read_text() == "# Worktree ops\n\nTemplate-Version: 3\n"
    assert (primary / "docs/llm/ops/iac.md").read_text() == copied["docs/llm/ops/iac.md"]
    assert git(child, "status", "--porcelain", "--untracked-files=all") == ""
    assert git(primary, "status", "--porcelain", "--untracked-files=all") == ""


def test_prepare_local_worktree_uses_existing_task_and_persists_transitions(primary):
    milestone = "docs/llm/milestones/01-feature.md"
    write(primary, milestone, "# Main milestone\n")
    original = create_task(primary, "Already selected in Orca", "--milestone", milestone)["task"]
    ident = original["id"]
    child = new_worktree(primary, "selected-task")
    assert_success(prepare(primary, child))

    assert helper(child, "tasks", "get", "--id", ident)["task"] == original
    assert (child / original["milestone"]).read_text() == "# Main milestone\n"
    helper(child, "tasks", "transition", "--id", ident, "--status", "in_progress",
           "--flow", "code", "--run-id", "orca-selected-task")
    finished = helper(child, "tasks", "transition", "--id", ident, "--status", "done",
                      "--flow", "code", "--run-id", "orca-selected-task", "--verification", "Passed checks")

    assert helper(primary, "tasks", "get", "--id", ident)["task"] == finished["task"]
    assert finished["task"]["status"] == "done"
    assert [event["to"] for event in finished["task"]["history"]] == ["todo", "in_progress", "done"]
    assert not (child / "docs/llm/tasks" / f"{ident}.json").exists()
    assert git(child, "status", "--porcelain", "--untracked-files=all") == ""


def test_prepare_local_worktrees_allocate_one_shared_task_sequence(primary):
    roots = [primary, new_worktree(primary, "first"), new_worktree(primary, "second")]
    for child in roots[1:]:
        assert_success(prepare(primary, child))

    def create(index):
        return create_task(roots[index % len(roots)], f"Independent task {index}")["task"]

    count = 15
    with ThreadPoolExecutor(max_workers=count) as executor:
        records = list(executor.map(create, range(count)))

    assert {record["id"] for record in records} == {f"T-{index:03d}" for index in range(1, count + 1)}
    expected = sorted(records, key=lambda record: record["id"])
    for root in roots:
        assert helper(root, "tasks", "list")["tasks"] == expected
        assert git(root, "status", "--porcelain", "--untracked-files=all") == ""


def test_prepare_external_worktree_succeeds_when_memory_endpoint_is_offline(primary):
    with socket.socket() as endpoint:
        endpoint.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{endpoint.getsockname()[1]}"
        project = "team.orca-test"
        assert helper(primary, "memory", "use", "external", "--url", url, "--project", project) == {
            "mode": "external", "project": project, "url": url,
        }
        child = new_worktree(primary, "offline-memory")

        assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))

        assert helper(child, "memory", "status") == {"mode": "external", "url": url, "project": project}
        assert git(child, "branch", "--show-current") == "offline-memory"
        assert git(child, "status", "--porcelain", "--untracked-files=all") == ""


def test_prepare_rejects_unrelated_checkout_before_installing(primary, tmp_path):
    unrelated = tmp_path / "unrelated"
    unrelated.mkdir()
    git(unrelated, "init", "--quiet")
    git(unrelated, "commit", "--quiet", "--allow-empty", "-m", "unrelated initial")
    original = git(unrelated, "rev-parse", "HEAD")

    result = prepare(primary, unrelated)

    assert result.returncode != 0, "An unrelated checkout must not be initialized from the primary"
    assert git(unrelated, "rev-parse", "HEAD") == original
    assert list(unrelated.iterdir()) == [unrelated / ".git"]
    assert git(unrelated, "status", "--porcelain", "--untracked-files=all") == ""


@pytest.mark.parametrize("source_type, invocation", [
    ("checkout", ()),
    ("git_url", ("worktree", "prepare")),
])
def test_implicit_prepare_uses_approved_assets_after_source_is_moved(
    project, approved_source, tmp_path, source_type, invocation,
):
    if source_type == "git_url":
        remote = tmp_path / "approved.git"
        # Use Git's object transfer so the clone is safe during an automatic repack.
        git(project, "clone", "--quiet", "--bare", "--no-local", str(approved_source), str(remote))
        source_args = ("--repo-url", remote.as_uri())
        remote_to_move = remote
    else:
        source_args = ("--source-dir", approved_source)
        remote_to_move = approved_source
    assert_success(execute(project, "-m enki.cli", "install", project, *source_args))
    original = create_task(project, "Saved before creating a worktree")["task"]
    remote_to_move.rename(tmp_path / "source now inaccessible")
    child = new_worktree(project, "implicit")

    assert_success(execute(child, "-m enki.cli", *invocation))

    assert "# Approved source fixture" in (child / "AGENTS.md").read_text()
    assert helper(child, "tasks", "get", "--id", original["id"])["task"] == original
    assert not (child / "docs/llm/tasks" / f"{original['id']}.json").exists()
    assert git(child, "status", "--porcelain", "--untracked-files=all") == ""


def test_update_legacy_install_enables_implicit_prepare_and_preserves_owned_data(
    project, approved_source, tmp_path,
):
    legacy_flags = Namespace(flow=cli.DEFAULT_FLOW, repo_url=cli.ENKI_REPO_URL,
                             ref=cli.DEFAULT_REF, dry_run=False, no_backup=False)
    assert cli.sync_from_source(legacy_flags, REPO_ROOT, project) == 0
    ownership = write(project, "docs/llm/ownership.toml", GO_POLICY)
    task = create_task(project, "Legacy task")["task"]

    assert_success(execute(project, "-m enki.cli", "update", project,
                           "--source-dir", approved_source))

    assert ownership.read_text() == GO_POLICY
    assert helper(project, "tasks", "get", "--id", task["id"])["task"] == task
    approved_source.rename(tmp_path / "retired source")
    child = new_worktree(project, "from-updated-primary")
    assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))
    assert (child / "docs/llm/ownership.toml").read_text() == GO_POLICY
    assert "# Approved source fixture" in (child / "AGENTS.md").read_text()
    assert helper(child, "tasks", "get", "--id", task["id"])["task"] == task


@pytest.mark.parametrize("missing", [
    None, ".enki/tasks.py", ".codex/agents/developer.toml", "docs/llm/commands.md",
], ids=["marker", "helper", "adapter", "commands"])
def test_implicit_prepare_is_idempotent_and_recovers_partial_setup(
    project, approved_source, tmp_path, missing,
):
    assert_success(execute(project, "-m enki.cli", "install", project,
                           "--source-dir", approved_source))
    task = create_task(project, "Preserved across worktree recovery")["task"]
    child = new_worktree(project, "recover")
    assert_success(execute(child, "-m enki.cli", "worktree", "prepare", child,
                           "--from", project, "--source-dir", approved_source))
    approved_source.rename(tmp_path / "retired source")
    git_dir = Path(git(child, "rev-parse", "--absolute-git-dir"))
    marker = git_dir / "enki-worktree.json"
    missing_file = marker if missing is None else child / missing
    original_content = missing_file.read_bytes()
    lock_content = (child / ".enki/flow.lock").read_bytes()
    state = write(child, "docs/llm/STATE.md", "# Existing worktree handoff\n")

    missing_file.unlink()
    assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))

    assert marker.is_file()
    assert missing_file.is_file(), f"Preparation reported success without restoring {missing_file.name}"
    assert missing_file.read_bytes() == original_content
    assert state.read_text() == "# Existing worktree handoff\n"
    assert helper(child, "tasks", "get", "--id", task["id"])["task"] == task
    assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))
    assert (child / ".enki/flow.lock").read_bytes() == lock_content


def test_help_and_dry_run_do_not_materialize_worktree_or_approve_source(project, approved_source):
    assert_success(execute(project, "-m enki.cli", "install", project,
                           "--source-dir", approved_source, "--dry-run"))
    child = new_worktree(project, "dry-run")

    assert_success(execute(child, "-m enki.cli", "--help"))
    assert_success(execute(child, "-m enki.cli", "worktree", "prepare", "--help"))

    result = execute(child, "-m enki.cli", "worktree", "prepare")
    assert result.returncode != 0, "Dry run must not approve or persist the source"
    for root in (project, child):
        assert not (root / "AGENTS.md").exists()
        assert not (root / ".enki").exists()


def test_explicit_prepare_rejects_source_without_worktree_aware_tasks_before_installing(
    primary, approved_source,
):
    tasks = approved_source / "src/enki/tasks.py"
    source = tasks.read_text()
    assert "enki-worktree.json" in source
    tasks.write_text(source.replace("enki-worktree.json", "legacy-tasks.json"))
    git(approved_source, "add", "src/enki/tasks.py")
    git(approved_source, "commit", "--quiet", "-m", "Legacy task helper")
    child = new_worktree(primary, "incompatible-source")

    result = execute(child, "-m enki.cli", "worktree", "prepare", child,
                     "--from", primary, "--source-dir", approved_source)

    assert result.returncode != 0, "Preparation accepted a task helper that cannot use the worktree marker"
    assert not (child / "AGENTS.md").exists()
    assert not (child / ".enki").exists()
    assert git(child, "status", "--porcelain", "--untracked-files=all") == ""


@pytest.mark.parametrize("flow", ["custom-flow", "Flow tools Ω"])
def test_implicit_prepare_preserves_custom_flow_identity_and_executable_mode(
    project, approved_source, tmp_path, flow,
):
    flow_dir = approved_source / "flows" / flow
    shutil.copytree(approved_source / "flows/agent-pipeline", flow_dir)
    executable = ".codex/verify-flow.sh"
    script = write(flow_dir / "templates", executable, "#!/bin/sh\nexit 0\n")
    script.chmod(0o751)
    git(approved_source, "add", "--", f"flows/{flow}")
    git(approved_source, "commit", "--quiet", "-m", "Custom approved flow")
    revision = git(approved_source, "rev-parse", "HEAD")
    assert_success(execute(project, "-m enki.cli", "install", project,
                           "--source-dir", approved_source, "--flow", flow))
    assert stat.S_IMODE((project / executable).stat().st_mode) == 0o751
    approved_source.rename(tmp_path / "retired source")
    child = new_worktree(project, "custom-flow")

    assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))

    identity = json.loads((child / ".enki/flow.lock").read_text())
    assert identity["flow"] == flow
    assert identity["commit"] == revision
    installed = child / executable
    assert installed.read_text() == "#!/bin/sh\nexit 0\n"
    assert stat.S_IMODE(installed.stat().st_mode) == 0o751, "Cached install changed template permissions"
    assert git(child, "check-ignore", executable) == executable


def test_prepare_cached_candidate_restores_both_coordinator_helpers(project, approved_source, tmp_path):
    assert_success(execute(project, "-m enki.cli", "install", project,
                           "--source-dir", approved_source))
    helpers = (".enki/runtime.py", ".enki/process_context.py")
    for relative in helpers:
        assert (project / relative).is_file(), f"Primary install is missing {relative}"
    original = {relative: (project / relative).read_bytes() for relative in helpers}
    approved_source.rename(tmp_path / "retired coordinator source")
    child = new_worktree(project, "cached-coordinator")

    assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))
    for relative in helpers:
        assert (child / relative).read_bytes() == original[relative]
        assert git(child, "check-ignore", relative) == relative
    (child / helpers[0]).unlink()

    assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))
    assert (child / helpers[0]).read_bytes() == original[helpers[0]]
    assert (child / helpers[1]).read_bytes() == original[helpers[1]]
    assert git(child, "status", "--porcelain", "--untracked-files=all") == ""


def test_prepare_previous_release_archive_preserves_its_runtime_and_identity(project, approved_source):
    revision = git(approved_source, "rev-parse", "HEAD")
    git_dir = Path(git(project, "rev-parse", "--absolute-git-dir"))
    archive = git_dir / "enki-worktree-source.zip"
    template = Path("flows/agent-pipeline/templates")
    legacy_members = [
        "scripts/sync_agent_flow.py",
        "src/enki/boundaries.py",
        "src/enki/run_report.py",
        "src/enki/tasks.py",
        "src/enki/memory.py",
        "src/enki/outbox.py",
        "src/enki/worktree_source.py",
    ]
    identity = {"source": "enki", "repo_url": cli.ENKI_REPO_URL,
                "ref": cli.DEFAULT_REF, "commit": revision, "flow": "agent-pipeline"}
    with ZipFile(archive, "w") as saved:
        saved.writestr("manifest.json", json.dumps({"version": 1, "identity": identity}))
        for relative in legacy_members:
            saved.write(approved_source / relative, relative)
        for file in (approved_source / template).rglob("*"):
            if file.is_file():
                saved.write(file, file.relative_to(approved_source))
    original_runtime = (approved_source / "src/enki/run_report.py").read_bytes()
    child = new_worktree(project, "cached-previous-release")

    assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))

    assert json.loads((child / ".enki/flow.lock").read_text())["commit"] == revision
    assert (child / ".enki/run_report.py").read_bytes() == original_runtime
    assert not (child / ".enki/runtime.py").exists()
    assert not (child / ".enki/process_context.py").exists()
    assert git(child, "status", "--porcelain", "--untracked-files=all") == ""
