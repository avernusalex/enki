"""Real installer/update lifecycle and standalone guard behavior."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
from pathlib import Path
import subprocess
import sys

import pytest

from boundary_support import GO_POLICY, REPO_ROOT, entry, git, plan_file, write
from enki import cli


@pytest.fixture(params=["cli", "standalone"])
def installer(request):
    def run(target: Path, command: str = "update", *extra: str):
        if request.param == "cli":
            result = cli.main([command, str(target), "--source-dir", str(REPO_ROOT), *extra])
            assert result == 0
        else:
            result = subprocess.run(
                [sys.executable, str(REPO_ROOT / "scripts/sync_agent_flow.py"), str(target), "--source-dir", str(REPO_ROOT), *extra],
                capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"),
            )
            assert result.returncode == 0, result.stderr + result.stdout
    return run


@pytest.fixture
def empty_target(tmp_path):
    root = tmp_path / "target"
    root.mkdir()
    git(root, "init", "--quiet")
    return root


def installed_check(root, plan, path):
    script = root / ".enki/boundary_guard.py"
    assert script.is_file(), "Install/update must ship the standalone boundary guard"
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(script), "check", "--root", str(root), "--plan", str(plan), "--path", path],
        cwd=root.parent, capture_output=True, text=True,
    )
    return result.returncode, json.loads(result.stdout)


def test_update_ownership_seed_preserves_custom_go_policy_byte_for_byte(installer, empty_target):
    local = GO_POLICY + "\n# Project owner decision; never replace during update.\n"
    policy = write(empty_target, "docs/llm/ownership.toml", local)

    installer(empty_target)
    installer(empty_target)

    assert policy.read_text() == local, "enki update must preserve the project-owned ownership seed"
    references = empty_target / ".enki/reference/agent-pipeline/docs/llm/ownership.toml"
    assert not references.exists(), "Ownership uses existing seed lifecycle, not versioned reference lifecycle"


def test_install_ownership_seed_and_guard_are_recreated_when_absent(installer, empty_target):
    installer(empty_target, "install")
    policy = empty_target / "docs/llm/ownership.toml"
    assert policy.is_file(), "Install must create the ownership seed"
    original = policy.read_bytes()
    policy.unlink()
    guard = empty_target / ".enki/boundary_guard.py"
    assert guard.is_file(), "Install must include the public checker"
    guard.unlink()

    installer(empty_target)

    assert policy.read_bytes() == original
    assert guard.read_bytes() == (REPO_ROOT / "src/enki/boundaries.py").read_bytes()
    assert b"Template-Version:" not in original


def test_install_guard_runs_without_package_and_respects_custom_colocated_ownership(installer, empty_target, tmp_path):
    write(empty_target, "docs/llm/ownership.toml", GO_POLICY)
    installer(empty_target)
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])

    code, result = installed_check(empty_target, plan, "internal/httpapi/handler.go")

    assert code == 0, result
    assert result["allowed"] is True
    denied_plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler_test.go", "tests")])
    code, result = installed_check(empty_target, denied_plan, "internal/httpapi/handler_test.go")
    assert code != 0, result
    assert result["allowed"] is False


@pytest.mark.parametrize("path,category,role,allowed", [
    ("src/server.py", "application_source", "developer", True),
    ("services/orders/src/server.py", "application_source", "developer", True),
    ("tests/test_server.py", "tests", "test-writer", True),
    ("src/widget.test.ts", "tests", "test-writer", True),
    ("src/widget.test.ts", "tests", "developer", False),
    ("src/fixtures/server.json", "test_support", "test-writer", True),
    ("src/fixtures/server.json", "test_support", "developer", False),
    ("tests/helpers/server.py", "test_support", "test-writer", True),
    ("tests/helpers/server.py", "test_support", "test-writer-junior", False),
])
def test_install_default_seed_preserves_legacy_layout_and_contract_isolation(installer, empty_target, tmp_path, path, category, role, allowed):
    installer(empty_target, "install")
    plan = plan_file(tmp_path, role=role, allowed=[entry(path, category)])

    code, result = installed_check(empty_target, plan, path)

    assert (code == 0) is allowed, result
    assert result["allowed"] is allowed


def test_update_dry_run_does_not_install_control_artifacts(installer, empty_target):
    installer(empty_target, "update", "--dry-run")

    assert not (empty_target / "docs/llm/ownership.toml").exists()
    assert not (empty_target / ".enki/boundary_guard.py").exists()


def test_update_replaces_managed_guard_but_preserves_local_ownership(installer, empty_target):
    installer(empty_target)
    guard = empty_target / ".enki/boundary_guard.py"
    write(empty_target, ".enki/boundary_guard.py", "# obsolete guard\n")
    policy = write(empty_target, "docs/llm/ownership.toml", GO_POLICY + "\n# custom\n")
    expected = policy.read_bytes()

    installer(empty_target)

    source = REPO_ROOT / "src/enki/boundaries.py"
    assert source.is_file(), "The common guard must have a single canonical implementation"
    assert guard.read_bytes() == source.read_bytes()
    assert policy.read_bytes() == expected


def test_ownership_seed_classification_is_shared_by_both_updaters():
    spec = importlib.util.spec_from_file_location("standalone_boundary_sync", REPO_ROOT / "scripts/sync_agent_flow.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    relative = Path("docs/llm/ownership.toml")

    assert cli.is_seed_template(relative), "CLI must register ownership in existing SEED_TEMPLATE_FILES"
    assert module.is_seed_template(relative), "Fallback updater must use the same seed registration"
    assert not cli.is_project_owned_template(relative)
    assert not module.is_project_owned_template(relative)


@pytest.mark.parametrize("adapter,extension", [(".claude", "md"), (".opencode", "md"), (".codex", "toml")])
def test_install_role_adapters_match_canonical_templates(installer, empty_target, adapter, extension):
    source = REPO_ROOT / "flows/agent-pipeline/templates" / adapter / "agents"
    installer(empty_target, "install")

    expected = {path.name: path.read_bytes() for path in source.glob(f"*.{extension}")}
    actual = {path.name: path.read_bytes() for path in (empty_target / adapter / "agents").glob(f"*.{extension}")}
    assert expected, f"Canonical {adapter} role templates must exist"
    assert actual == expected, f"Installed {adapter} roles must carry exactly the reviewed canonical contracts"


@pytest.mark.parametrize("path", ["src/package.json", "services/orders/src/package.json"])
def test_install_nested_manifest_senior_developer_has_dependency_ownership(installer, empty_target, tmp_path, path):
    installer(empty_target, "install")
    plan = plan_file(tmp_path, allowed=[entry(path, "manifests_build")])

    code, result = installed_check(empty_target, plan, path)

    assert code == 0, f"Senior Developer owns application manifests even inside implementation directories: {result}"
    assert result["allowed"] is True
    assert result["category"] == "manifests_build"


@pytest.mark.parametrize("path", ["src/package.json", "services/orders/src/package.json"])
@pytest.mark.parametrize("plan_category", ["manifests_build", "application_source"])
def test_install_nested_manifest_junior_cannot_gain_dependency_ownership(installer, empty_target, tmp_path, path, plan_category):
    installer(empty_target, "install")
    plan = plan_file(tmp_path, role="developer-junior", allowed=[entry(path, plan_category)])

    code, result = installed_check(empty_target, plan, path)

    assert code != 0, f"A nested manifest must remain outside junior grants, including a plan that relabels it as application source: {result}"
    assert result["allowed"] is False


@pytest.mark.parametrize("path", ["src/README.md", "services/orders/src/README.md"])
@pytest.mark.parametrize("role", ["developer", "developer-junior"])
def test_install_nested_readme_cannot_gain_application_source_grants(installer, empty_target, tmp_path, path, role):
    installer(empty_target, "install")
    plan = plan_file(tmp_path, role=role, allowed=[entry(path)])

    code, result = installed_check(empty_target, plan, path)

    assert code != 0, f"A nested README retains documentation ownership even when its plan claims application source: {result}"
    assert result["allowed"] is False


@pytest.mark.parametrize("command", ["sync", "fix", "code"])
def test_install_run_report_is_byte_identical_standalone_runtime(installer, empty_target, tmp_path, command):
    installer(empty_target, "install")
    for relative in ("docs/llm/commands.md", "docs/llm/pipeline.md"):
        assert (empty_target / relative).read_bytes() == (
            REPO_ROOT / "flows/agent-pipeline/templates" / relative
        ).read_bytes(), "Installed workflow docs must match their canonical templates"
    script = empty_target / ".enki/run_report.py"
    assert script.is_file(), "Both installers must ship the standalone reporting runtime"
    assert script.read_bytes() == (REPO_ROOT / "src/enki/run_report.py").read_bytes()
    help_result = subprocess.run(
        [sys.executable, "-I", "-B", str(script), "--help"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert help_result.returncode == 0, help_result.stderr
    assert all(command in help_result.stdout for command in ("start", "event", "finish", "report"))
    run = tmp_path / "external-run"
    started = subprocess.run(
        [sys.executable, "-I", "-B", str(script), "start", "--root", str(empty_target),
         "--run-dir", str(run), "--command", command, "--runtime", "claude"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert started.returncode == 0, started.stdout + started.stderr
    identity = json.loads(started.stdout)
    sealed = subprocess.run(
        [sys.executable, "-I", "-B", str(script), "finish", "--run-dir", str(run), "--status", "completed"],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert sealed.returncode == 0, sealed.stdout + sealed.stderr
    report = json.loads(sealed.stdout)
    assert report["run_id"] == identity["run_id"]
    snapshot = json.loads(Path(report["snapshot_path"]).read_text())
    assert snapshot["command"] == command
    assert snapshot["status"] == "completed"
    assert Path(report["report_path"]).is_file()
    assert Path(report["fragment_path"]).is_file()


def test_update_run_report_replaces_runtime_preserves_all_run_data(installer, empty_target):
    installer(empty_target)
    script = empty_target / ".enki/run_report.py"
    assert script.is_file(), "Reporting runtime must be managed by both updaters"
    script.write_text("# obsolete reporting runtime\n")
    originals = {
        ".enki/runs/existing/run.json": b'{"custom":"identity"}\n',
        ".enki/runs/existing/events.jsonl": b'{"custom":"event"}\n',
        ".enki/runs/existing/epoch-0001.json": b'{"custom":"sealed"}\n',
        ".enki/runs/existing/report.html": b"<p>Existing report</p>\n",
    }
    for relative, content in originals.items():
        path = empty_target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    installer(empty_target)

    assert script.read_bytes() == (REPO_ROOT / "src/enki/run_report.py").read_bytes()
    for relative, content in originals.items():
        assert (empty_target / relative).read_bytes() == content, "Updater must preserve live and sealed run data"


def test_update_run_report_dry_run_performs_no_writes(installer, empty_target):
    installer(empty_target)
    script = empty_target / ".enki/run_report.py"
    assert script.is_file(), "Need the installed reporting runtime before testing update dry-run"
    script.write_text("# local old runtime\n")
    run_data = write(empty_target, ".enki/runs/existing/report.html", "durable report\n")
    originals = {path.relative_to(empty_target): path.read_bytes()
                 for path in empty_target.rglob("*") if path.is_file() and ".git" not in path.parts}

    installer(empty_target, "update", "--dry-run")

    actual = {path.relative_to(empty_target): path.read_bytes()
              for path in empty_target.rglob("*") if path.is_file() and ".git" not in path.parts}
    assert actual == originals
    assert run_data.read_text() == "durable report\n"



def installed_tasks(root, operation, *args):
    script = root / ".enki/tasks.py"
    assert script.is_file(), "Both updaters must ship the standalone task helper"
    result = subprocess.run(
        [sys.executable, "-I", "-B", str(script), operation, "--root", str(root), *map(str, args)],
        cwd=root.parent, capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("flow", ["fix", "code"])
def test_install_task_helper_is_standalone_and_persists_records(installer, empty_target, flow):
    installer(empty_target, "install")
    script = empty_target / ".enki/tasks.py"
    assert script.is_file(), "Both installers must deliver task management without the package"
    assert script.read_bytes() == (REPO_ROOT / "src/enki/tasks.py").read_bytes()
    created = installed_tasks(empty_target, "create", "--title", "Local task", "--description", "Goal",
                              "--acceptance", "Observable result")
    path = Path(created["path"])
    assert path == empty_target / "docs/llm/tasks/T-001.json"
    assert json.loads(path.read_text()) == created["task"]
    assert installed_tasks(empty_target, "list")["tasks"] == [created["task"]]
    assert installed_tasks(empty_target, "get", "--id", "T-001")["task"] == created["task"]
    installed_tasks(empty_target, "transition", "--id", "T-001", "--status", "in_progress",
                    "--flow", flow, "--run-id", "installed-run")
    completed = installed_tasks(empty_target, "transition", "--id", "T-001", "--status", "done",
                                "--flow", flow, "--run-id", "installed-run", "--verification", "Review and checks PASS")
    persisted = installed_tasks(empty_target, "get", "--id", "T-001")["task"]
    assert persisted == completed["task"]
    assert persisted["status"] == "done"
    assert persisted["verification"] == ["Review and checks PASS"]
    assert [(e["flow"], e["run_id"]) for e in persisted["history"][1:]] == [(flow, "installed-run")] * 2
    assert installed_tasks(empty_target, "delete", "--id", "T-001")["task"]["status"] == "deleted"
    assert installed_tasks(empty_target, "list")["tasks"] == []


def test_update_replaces_task_helper_preserves_record_history(installer, empty_target):
    installer(empty_target)
    created = installed_tasks(empty_target, "create", "--title", "Task", "--description", "Goal", "--acceptance", "Result")
    installed_tasks(empty_target, "transition", "--id", "T-001", "--status", "in_progress", "--flow", "fix", "--run-id", "run-1")
    installed_tasks(empty_target, "transition", "--id", "T-001", "--status", "done", "--flow", "fix", "--run-id", "run-1",
                    "--verification", "Regression PASS and review APPROVE")
    installed_tasks(empty_target, "delete", "--id", "T-001")
    record = Path(created["path"])
    before = record.read_bytes()
    helper = empty_target / ".enki/tasks.py"
    helper.write_text("# obsolete helper\n")

    installer(empty_target)

    assert helper.read_bytes() == (REPO_ROOT / "src/enki/tasks.py").read_bytes()
    assert record.read_bytes() == before
    assert len(json.loads(before)["history"]) == 4


def test_update_task_helper_dry_run_preserves_all_existing_bytes(installer, empty_target):
    installer(empty_target)
    helper = empty_target / ".enki/tasks.py"
    assert helper.is_file(), "Need installed task helper before testing a replacement dry-run"
    helper.write_text("# local old task helper\n")
    write(empty_target, "docs/llm/tasks/T-001.json", '{"custom":"preserve record and history"}\n')
    before = {p.relative_to(empty_target): p.read_bytes() for p in empty_target.rglob("*")
              if p.is_file() and ".git" not in p.parts}

    installer(empty_target, "update", "--dry-run")

    after = {p.relative_to(empty_target): p.read_bytes() for p in empty_target.rglob("*")
             if p.is_file() and ".git" not in p.parts}
    assert after == before


def test_initial_dry_run_does_not_install_task_helper_or_modify_records(installer, empty_target):
    record = write(empty_target, "docs/llm/tasks/T-001.json", "existing living task\n")
    before = record.read_bytes()

    installer(empty_target, "update", "--dry-run")

    assert not (empty_target / ".enki/tasks.py").exists()
    assert record.read_bytes() == before


def test_install_never_copies_bundled_task_records_into_project(installer, empty_target, tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    git(source, "init", "--quiet")
    git(source, "commit", "--allow-empty", "--quiet", "-m", "Disposable installer source")
    shutil.copytree(REPO_ROOT / "flows", source / "flows")
    shutil.copytree(REPO_ROOT / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__"))
    (source / "scripts").mkdir()
    shutil.copy2(REPO_ROOT / "scripts/sync_agent_flow.py", source / "scripts/sync_agent_flow.py")
    write(source, "flows/agent-pipeline/templates/docs/llm/tasks/T-001.json", "bundled collision\n")
    write(source, "flows/agent-pipeline/templates/docs/llm/tasks/T-002.json", "bundled unwanted record\n")
    existing = write(empty_target, "docs/llm/tasks/T-001.json", "project-owned history\n")
    before = existing.read_bytes()

    installer(empty_target, "install", "--source-dir", str(source))

    assert existing.read_bytes() == before, "Installing instructions must not overwrite task history"
    assert not (empty_target / "docs/llm/tasks/T-002.json").exists(), "Bundled task records must never become project tasks"
    assert not (empty_target / ".enki/reference/agent-pipeline/docs/llm/tasks").exists()


def test_install_and_update_ship_the_standalone_coordinator_helpers(installer, empty_target, tmp_path):
    installer(empty_target, "install")
    helpers = [empty_target / ".enki" / f"{name}.py" for name in ("runtime", "process_context")]
    for script in helpers:
        assert script.is_file(), f"Both installers must ship {script.name}"
        assert script.read_bytes() == (REPO_ROOT / "src/enki" / script.name).read_bytes()
        script.write_text("# obsolete helper\n")
    policy = write(empty_target, "docs/llm/ownership.toml", GO_POLICY + "\n# existing project rules\n")
    original_policy = policy.read_bytes()

    installer(empty_target)

    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    for script in helpers:
        assert script.read_bytes() == (REPO_ROOT / "src/enki" / script.name).read_bytes()
    context = subprocess.run(
        [sys.executable, "-B", str(helpers[1]), "--root", str(empty_target),
         "--pipeline", "task", "--runtime", "codex"],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=15, check=False,
    )
    assert context.returncode == 0, context.stdout + context.stderr
    assert {"text", "sources", "profile"} <= set(json.loads(context.stdout))
    runtime = subprocess.run(
        [sys.executable, "-B", str(helpers[0]), "--help"],
        cwd=empty_target, env=env, capture_output=True, text=True, timeout=15, check=False,
    )
    assert runtime.returncode == 0, runtime.stderr
    assert all(command in runtime.stdout for command in ("init", "step", "prepare", "complete"))
    assert policy.read_bytes() == original_policy
