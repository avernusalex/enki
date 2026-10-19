"""Adapter contracts complement behavioral guard and installer integration tests.

These checks intentionally do not emulate vendor glob precedence. This release
uses the common checker as the semantic acceptance gate, not a native matcher.
"""
from __future__ import annotations

import subprocess
import sys
import tomllib

import pytest

from boundary_support import REPO_ROOT

TEMPLATES = REPO_ROOT / "flows/agent-pipeline/templates"
ROLES = tuple(path.stem for path in sorted((TEMPLATES / ".codex/agents").glob("*.toml")))


def markdown_parts(path):
    _, frontmatter, body = path.read_text().split("---", 2)
    return frontmatter, body.strip()


@pytest.mark.parametrize("role", ROLES)
def test_role_adapters_semantic_contract_bodies_and_descriptions_remain_in_parity(role):
    claude_frontmatter, claude_body = markdown_parts(TEMPLATES / f".claude/agents/{role}.md")
    opencode_frontmatter, opencode_body = markdown_parts(TEMPLATES / f".opencode/agents/{role}.md")
    codex = tomllib.loads((TEMPLATES / f".codex/agents/{role}.toml").read_text())

    assert claude_body == opencode_body == codex["developer_instructions"].strip(), f"{role}: semantic ownership must be identical in all three adapter bodies"
    for text in (claude_frontmatter, opencode_frontmatter, codex["description"]):
        assert "strictly limited to src/" not in text.lower(), f"{role}: obsolete directory restriction in role description"
        assert "strictly limited to tests/" not in text.lower(), f"{role}: colocated tests must not be excluded by metadata"
    assert "ownership.toml" in claude_body, f"{role}: delegated roles must consult frozen project ownership"


def test_codex_does_not_claim_unsupported_directory_permission_profiles():
    configuration = tomllib.loads((TEMPLATES / ".codex/config.toml").read_text())

    profiles = configuration.get("permissions", {})
    assert not any(name.startswith("agent-") for name in profiles), "Remove obsolete per-directory agent profiles; do not misrepresent them as semantic enforcement"
    for role in ROLES:
        path = TEMPLATES / f".codex/agents/{role}.toml"
        agent = tomllib.loads(path.read_text())
        assert not agent.get("default_permissions", "").startswith("agent-"), f"{role} still references a directory-based native profile"


def test_canonical_role_parity_script_accepts_semantic_templates():
    result = subprocess.run([sys.executable, "-B", str(REPO_ROOT / "scripts/check_agent_parity.py")], text=True, capture_output=True)

    assert result.returncode == 0, result.stdout + result.stderr


def test_coordinator_template_requires_common_guard_invocation_gate():
    instructions = (TEMPLATES / "AGENTS.md").read_text()

    assert "boundary_guard.py" in instructions, "Coordinator must use executable preflight and delta audit for every delegated writer"
    assert "snapshot" in instructions and "audit" in instructions
    assert "ownership.toml" in instructions
