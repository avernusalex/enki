"""Security-reviewer registration, compute profiles and read-only guard contract."""
from __future__ import annotations

import runpy
import tomllib

import pytest
import yaml

from boundary_support import (
    GO_POLICY, REPO_ROOT, audit, check, entry, plan_file, snapshot, write,
)


TEMPLATES = REPO_ROOT / "flows/agent-pipeline/templates"
ROLE = "security-reviewer"
CHAINS = ("code-only", "deploy-only", "iac")
RUNTIMES = ("claude", "codex", "opencode")
PROFILE_NAMES = {"default", "efficient", "balanced", "quality", "max"}
READ_TOOLS = {"Read", "Grep", "Glob", "Bash", "WebFetch"}
DOCUMENT_POLICY = '''
[[rules]]
category = "documentation"
include = ["docs/security.md"]
[[rules]]
category = "agent_configuration"
include = [".codex/agents/security-reviewer.toml"]
'''


def native_metadata(runtime):
    extension = "toml" if runtime == "codex" else "md"
    path = TEMPLATES / f".{runtime}/agents/{ROLE}.{extension}"
    assert path.is_file(), f"Missing security-reviewer adapter: {path}"
    if runtime == "codex":
        return tomllib.loads(path.read_text())
    return yaml.safe_load(path.read_text().split("---", 2)[1])


@pytest.mark.parametrize("runtime", RUNTIMES)
def test_security_reviewer_native_adapter_uses_approved_read_only_configuration(runtime):
    metadata = native_metadata(runtime)

    assert isinstance(metadata["description"], str) and metadata["description"].strip()
    if runtime == "codex":
        assert metadata["name"] == ROLE
        assert metadata["model"] == "gpt-6.2-sol"
        assert metadata["model_reasoning_effort"] == "max"
        assert isinstance(metadata["developer_instructions"], str) and metadata["developer_instructions"].strip()
    else:
        expected = "claude-opus-5-5" if runtime == "claude" else "anthropic/claude-opus-5-5"
        assert metadata["model"] == expected
        assert metadata["effort"] == "xhigh"
        if runtime == "claude":
            assert metadata["name"] == ROLE
            assert {tool.strip() for tool in metadata["tools"].split(",")} == READ_TOOLS
        else:
            assert metadata["mode"] == "subagent"
            assert metadata["thinking"]["type"] == "adaptive"
            assert metadata["permission"]["edit"] == "deny"


def test_security_reviewer_has_one_single_tier_registry_entry():
    checker = runpy.run_path(str(REPO_ROOT / "scripts/check_agent_parity.py"))
    roles = checker["registered_roles"](TEMPLATES)

    assert ROLE in roles, "The canonical registry must include security-reviewer"
    rows = [checker["cells"](line) for line in (TEMPLATES / "docs/llm/agents.md").read_text().splitlines()
            if f".codex/agents/{ROLE}.toml" in line and line.startswith("|")]
    assert len(rows) == 1, "security-reviewer must have exactly one registry row"
    assert rows[0][1].startswith("single-tier"), "Security review has no junior variant"


@pytest.mark.parametrize("runtime", RUNTIMES)
def test_security_reviewer_compute_profiles_match_approved_quality_matrix(runtime):
    catalog = tomllib.loads((TEMPLATES / "docs/llm/model-profiles.toml").read_text())
    assert ROLE in catalog["roles"], "All compute modes must resolve security-reviewer"
    profiles = catalog["roles"][ROLE]["profiles"]

    assert set(profiles) == PROFILE_NAMES
    for name, bindings in profiles.items():
        if runtime == "codex":
            expected = {"model": "gpt-6.2-astra" if name in {"quality", "max"} else "gpt-6.2-sol",
                        "effort": "high" if name in {"efficient", "quality"} else "max"}
        else:
            model = "claude-sonnet-5-5" if name == "efficient" else "claude-opus-5-5"
            if runtime == "opencode":
                model = "anthropic/" + model
            effort = "xhigh" if name in {"default", "balanced"} else "max"
            expected = {"model": model, "effort": effort}
        assert bindings[runtime] == expected, f"security-reviewer/{name}/{runtime} differs from the approved matrix"


@pytest.mark.parametrize("chain", CHAINS)
def test_security_reviewer_empty_plan_accepts_unchanged_repository(boundary_repo, tmp_path, chain):
    plan = plan_file(tmp_path, role=ROLE, chain=chain)

    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 0, result
    assert result["allowed"] is True
    assert result["changes"] == []
    assert result["violations"] == []


@pytest.mark.parametrize("chain", CHAINS)
@pytest.mark.parametrize("path,category", [
    ("internal/httpapi/handler.go", "application_source"),
    ("internal/httpapi/handler_test.go", "tests"),
    ("docs/security.md", "documentation"),
    ("go.mod", "manifests_build"),
    (".codex/agents/security-reviewer.toml", "agent_configuration"),
])
def test_security_reviewer_cannot_receive_declared_write_paths(boundary_repo, tmp_path, chain, path, category):
    write(boundary_repo, "docs/llm/ownership.toml", GO_POLICY + DOCUMENT_POLICY)
    plan = plan_file(tmp_path, role=ROLE, chain=chain, allowed=[entry(path, category)])

    code, result = check(boundary_repo, plan, path)

    assert code == 1, result
    assert result["allowed"] is False
    assert "role category/domain ceiling" in result["reason"].lower(), result


@pytest.mark.parametrize("chain", CHAINS)
def test_security_reviewer_audit_denies_actual_write_after_empty_plan(boundary_repo, tmp_path, chain):
    plan = plan_file(tmp_path, role=ROLE, chain=chain)
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    path = "internal/httpapi/handler.go"
    write(boundary_repo, path, "package unexpected_security_reviewer_write\n")

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 1, result
    assert result["allowed"] is False
    assert result["violations"], result
    assert len(result["changes"]) == 1, result
    change = result["changes"][0]
    assert change["path"] == path
    assert change["worktree_changed"] is True
    assert change["allowed"] is False
    assert "role category/domain ceiling" in change["reason"].lower(), change
