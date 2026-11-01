"""Role inventory, metadata and editorial layout contracts."""
from __future__ import annotations

import shutil
import tomllib

import pytest

from boundary_support import REPO_ROOT
from support.agent_structure_support import (
    assert_invalid, change_field, checker_project, outer_headings, registry_rows, run_checker,
)


ADAPTERS = ((".claude", "md"), (".opencode", "md"), (".codex", "toml"))
SECTIONS = [
    "Purpose", "Inputs and prerequisites", "Scope and prohibitions", "Workflow",
    "Quality checks", "Stop and escalation", "Output format",
]
ROLES = (
    "architect", "auditor", "developer-junior", "developer", "devops", "fixer",
    "iac-developer", "iac-test-writer", "planner", "reviewer", "security-reviewer", "test-writer-junior",
    "test-writer", "validator",
)


def test_checker_current_registry_and_intentional_provider_metadata_pass(checker_project):
    result = run_checker(checker_project)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "developer" in result.stdout
    assert "validator" in result.stdout


@pytest.mark.parametrize("adapter,extension", ADAPTERS)
def test_checker_missing_role_reports_adapter_path(checker_project, adapter, extension):
    _, templates = checker_project
    (templates / adapter / "agents" / f"developer.{extension}").unlink()
    assert_invalid(run_checker(checker_project), adapter, "developer")


@pytest.mark.parametrize("adapter,extension", ADAPTERS)
def test_checker_extra_role_reports_adapter_path(checker_project, adapter, extension):
    _, templates = checker_project
    directory = templates / adapter / "agents"
    shutil.copy2(directory / f"developer.{extension}", directory / f"unexpected.{extension}")
    assert_invalid(run_checker(checker_project), adapter, "unexpected")


@pytest.mark.parametrize("adapter,extension", ADAPTERS)
@pytest.mark.parametrize("remove_directory", [False, True])
def test_checker_empty_or_absent_adapter_fails(checker_project, adapter, extension, remove_directory):
    _, templates = checker_project
    directory = templates / adapter / "agents"
    for path in directory.glob(f"*.{extension}"):
        path.unlink()
    if remove_directory:
        directory.rmdir()
    assert_invalid(run_checker(checker_project), adapter)


@pytest.mark.parametrize("mutation", ["missing", "empty", "missing_adapter", "mismatched_stem", "duplicate", "unknown_row"])
def test_checker_invalid_registry_fails_cleanly(checker_project, mutation):
    _, templates = checker_project
    path, lines = registry_rows(templates)
    if mutation == "missing":
        path.unlink()
    elif mutation == "empty":
        path.write_text("# Agent Registry\n\n## Role registry\n\n| Role | Level | Chains | System prompt files |\n|------|-------|--------|---------------------|\n")
    else:
        index = next(i for i, line in enumerate(lines) if line.startswith("| Developer (senior) |"))
        row = lines[index]
        if mutation == "missing_adapter":
            lines[index] = row.replace(", `.opencode/agents/developer.md`", "")
        elif mutation == "mismatched_stem":
            lines[index] = row.replace(".opencode/agents/developer.md", ".opencode/agents/different.md")
        elif mutation == "duplicate":
            lines.insert(index, row)
        else:
            lines.insert(index, "| Unknown | single-tier | all | — |")
        path.write_text("\n".join(lines) + "\n")
    assert_invalid(run_checker(checker_project), "registry")


def test_checker_registry_is_read_from_selected_flow(checker_project):
    root, templates = checker_project
    alternate = root / "flows/selected/templates"
    shutil.copytree(templates, alternate)
    (alternate / "docs/llm/agents.md").write_text("# Invalid selected registry\n")
    assert_invalid(run_checker(checker_project, "--flow", "selected"), "registry")


@pytest.mark.parametrize("adapter,field,value", [
    (".claude", "name", "wrong-name"),
    (".claude", "description", None),
    (".claude", "description", '""'),
    (".claude", "description", "[]"),
    (".claude", "model", None),
    (".claude", "model", "false"),
    (".claude", "effort", None),
    (".claude", "effort", '""'),
    (".claude", "tools", None),
    (".claude", "tools", "[]"),
    (".claude", "tools", '""'),
    (".opencode", "description", None),
    (".opencode", "model", None),
    (".opencode", "model", "42"),
    (".opencode", "effort", None),
    (".opencode", "mode", "primary"),
    (".opencode", "mode", None),
])
def test_checker_invalid_yaml_metadata_names_field(checker_project, adapter, field, value):
    _, templates = checker_project
    change_field(templates / adapter / "agents/developer.md", field, value)
    assert_invalid(run_checker(checker_project), adapter, "developer", field)


@pytest.mark.parametrize("old,new,field", [
    ("thinking:\n  type: adaptive", "thinking: []", "thinking"),
    ("thinking:\n  type: adaptive", "thinking:\n  type: invalid", "thinking"),
    ("thinking:\n  type: adaptive", "thinking:\n  type: []", "thinking"),
    ("permission:\n  edit: allow", "permission: []", "permission"),
    ("permission:\n  edit: allow", "permission:\n  edit: invalid", "permission"),
    ("permission:\n  edit: allow", "permission:\n  edit: true", "permission"),
])
def test_checker_invalid_nested_opencode_metadata_fails(checker_project, old, new, field):
    _, templates = checker_project
    path = templates / ".opencode/agents/developer.md"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))
    assert_invalid(run_checker(checker_project), ".opencode", "developer", field)


@pytest.mark.parametrize("field,value", [
    ("name", '"wrong-name"'),
    ("description", None),
    ("description", '""'),
    ("description", "[]"),
    ("model", None),
    ("model", "false"),
    ("model_reasoning_effort", None),
    ("model_reasoning_effort", '""'),
    ("developer_instructions", '""'),
])
def test_checker_invalid_codex_metadata_names_field(checker_project, field, value):
    _, templates = checker_project
    path = templates / ".codex/agents/developer.toml"
    text = path.read_text()
    if field == "developer_instructions":
        head = text.split("developer_instructions", 1)[0]
        path.write_text(head + f"developer_instructions = {value}\n")
    else:
        lines = text.splitlines()
        index = next(i for i, line in enumerate(lines) if line.startswith(field + " ="))
        lines[index] = "" if value is None else f"{field} = {value}"
        path.write_text("\n".join(lines) + "\n")
    assert_invalid(run_checker(checker_project), ".codex", "developer", field)


@pytest.mark.parametrize("adapter", [".claude", ".opencode"])
def test_checker_mismatched_description_fails(checker_project, adapter):
    _, templates = checker_project
    change_field(templates / adapter / "agents/developer.md", "description", '"Different role description"')
    assert_invalid(run_checker(checker_project), "developer", "description")


@pytest.mark.parametrize("adapter", [".claude", ".opencode"])
def test_checker_duplicate_yaml_metadata_fails(checker_project, adapter):
    _, templates = checker_project
    path = templates / adapter / "agents/developer.md"
    text = path.read_text()
    path.write_text(text.replace("---\n", "---\nmodel: duplicate\n", 1))
    assert_invalid(run_checker(checker_project), adapter, "developer", "model")


@pytest.mark.parametrize("adapter,extension,mutation", [
    (".claude", "md", "frontmatter"),
    (".claude", "md", "yaml"),
    (".opencode", "md", "yaml"),
    (".claude", "md", "unsafe_yaml"),
    (".codex", "toml", "toml"),
])
def test_checker_malformed_metadata_has_clean_diagnostic(checker_project, adapter, extension, mutation):
    _, templates = checker_project
    path = templates / adapter / "agents" / f"developer.{extension}"
    if mutation == "frontmatter":
        path.write_text(path.read_text().removeprefix("---\n"))
    elif mutation == "yaml":
        change_field(path, "model", "[unterminated")
    elif mutation == "unsafe_yaml":
        change_field(path, "model", "!!python/object/apply:builtins.str []")
    else:
        path.write_text('model = "unterminated\n')
    assert_invalid(run_checker(checker_project), adapter, "developer")


def test_checker_body_mismatch_diff_remains_available(checker_project):
    _, templates = checker_project
    path = templates / ".claude/agents/developer.md"
    path.write_text(path.read_text() + "\nA changed instruction.\n")
    result = run_checker(checker_project, "--diff")
    assert_invalid(result, "developer")
    assert "--- developer:claude" in result.stdout
    assert "+++ developer:opencode" in result.stdout
    assert "A changed instruction." in result.stdout


def test_checker_missing_yaml_dependency_has_setup_guidance(checker_project):
    result = run_checker(checker_project, without_site=True)
    assert_invalid(result, "PyYAML", "uv")


@pytest.mark.parametrize("adapter,extension", ADAPTERS)
@pytest.mark.parametrize("role", ROLES)
def test_role_prompt_has_uniform_outer_sections(adapter, extension, role):
    path = REPO_ROOT / "flows/agent-pipeline/templates" / adapter / "agents" / f"{role}.{extension}"
    if extension == "toml":
        body = tomllib.loads(path.read_text())["developer_instructions"]
    else:
        body = path.read_text().split("---", 2)[2]
    assert outer_headings(body) == SECTIONS, f"{path}: expected the common seven-section order"
