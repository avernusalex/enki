"""Real installer/update lifecycle and standalone guard behavior."""
from __future__ import annotations

import importlib.util
import json
import os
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
