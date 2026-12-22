"""Model catalog references and default compatibility across Enki adapters."""
from __future__ import annotations

import runpy
import tomllib

import pytest
import yaml

from boundary_support import REPO_ROOT


TEMPLATES = REPO_ROOT / "flows/agent-pipeline/templates"
CATALOGS = TEMPLATES / "docs/llm"
RUNTIMES = {"codex", "claude", "opencode"}
PROFILE_NAMES = {"default", "efficient", "balanced", "quality", "max"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
SUPERSEDED_MODELS = {"gpt-6.2-astra", "claude-sonnet-5-5", "claude-opus-5-5"}
APPLICATION_ROLES = {
    "coordinator", "developer", "developer-junior", "test-writer",
    "test-writer-junior", "reviewer", "security-reviewer",
}
CODE_ONLY_ROLES = APPLICATION_ROLES | {"planner", "architect", "fixer", "validator"}
DEPLOY_ROLES = {"coordinator", "planner", "architect", "devops", "reviewer", "security-reviewer", "fixer", "validator"}
PIPELINE_ROLES = {
    "code": APPLICATION_ROLES,
    "fix": APPLICATION_ROLES | {"auditor"},
    "code-only": CODE_ONLY_ROLES,
    "deploy-only": DEPLOY_ROLES,
    "iac": {
        "coordinator", "planner", "architect", "iac-test-writer", "iac-developer",
        "reviewer", "security-reviewer", "fixer", "validator", "devops",
    },
    "mixed": CODE_ONLY_ROLES | DEPLOY_ROLES,
    "plan": {"coordinator", "planner", "architect"},
    "audit": {"coordinator", "auditor", "security-reviewer"},
    "review": {"coordinator", "reviewer", "security-reviewer", "validator"},
    "sync": {"coordinator"},
    "task": {"coordinator"},
}


def catalog(name):
    path = CATALOGS / name
    assert path.is_file(), f"Required model configuration is missing: {path}"
    return tomllib.loads(path.read_text())


@pytest.fixture
def registered_roles():
    checker = runpy.run_path(str(REPO_ROOT / "scripts/check_agent_parity.py"))
    return checker["registered_roles"](TEMPLATES) | {"coordinator"}


def adapter_profile(role, runtime):
    if role == "coordinator":
        models = {
            "codex": "gpt-6.2-sol",
            "claude": "claude-sonnet-5-6",
            "opencode": "anthropic/claude-sonnet-5-6",
        }
        return {"model": models[runtime], "effort": "high"}
    if runtime == "codex":
        source = tomllib.loads((TEMPLATES / f".codex/agents/{role}.toml").read_text())
        return {"model": source["model"], "effort": source["model_reasoning_effort"]}
    frontmatter = (TEMPLATES / f".{runtime}/agents/{role}.md").read_text().split("---", 2)[1]
    source = yaml.safe_load(frontmatter)
    return {"model": source["model"], "effort": source["effort"]}


def test_model_profiles_cover_registered_roles_without_permission_overrides(registered_roles):
    data = catalog("model-profiles.toml")

    assert set(data) == {"schema_version", "roles"}
    assert type(data["schema_version"]) is int and data["schema_version"] == 1
    assert set(data["roles"]) == registered_roles
    for role, configuration in data["roles"].items():
        assert set(configuration) == {"profiles"}, f"{role}: profiles must not grant role permissions"
        assert PROFILE_NAMES <= set(configuration["profiles"]), f"{role}: required profile missing"
        for profile, runtimes in configuration["profiles"].items():
            assert set(runtimes) == RUNTIMES, f"{role}/{profile}: adapter coverage differs"
            for runtime, parameters in runtimes.items():
                identity = f"{role}/{profile}/{runtime}"
                assert set(parameters) == {"model", "effort"}, f"{identity}: only model/effort may vary"
                assert isinstance(parameters["model"], str) and parameters["model"].strip(), identity
                assert parameters["model"].removeprefix("anthropic/") not in SUPERSEDED_MODELS, identity
                assert isinstance(parameters["effort"], str) and parameters["effort"] in EFFORTS, identity


def test_architect_balanced_codex_profile_uses_current_astra():
    roles = catalog("model-profiles.toml")["roles"]

    assert roles["architect"]["profiles"]["balanced"]["codex"]["model"] == "gpt-6.3-astra"


@pytest.mark.parametrize("runtime", sorted(RUNTIMES))
@pytest.mark.parametrize("profile", ["default", "balanced"])
def test_default_and_balanced_profiles_preserve_current_adapter_models_and_effort(registered_roles, runtime, profile):
    roles = catalog("model-profiles.toml")["roles"]

    for role in registered_roles:
        assert roles[role]["profiles"][profile][runtime] == adapter_profile(role, runtime), (
            f"{role}/{profile}/{runtime}: baseline profiles must preserve the current adapter defaults"
        )


def test_modes_register_enabled_presets_and_remove_cost_efficient_name():
    data = catalog("modes.toml")

    assert set(data) == {"schema_version", "modes"}
    assert type(data["schema_version"]) is int and data["schema_version"] == 1
    assert "default" not in data["modes"], "default resolves pipeline defaults, not a mode profile"
    assert "cost-efficient" not in data["modes"], "The canonical name is now efficient"
    for mode in ("efficient", "balanced", "quality", "max"):
        assert data["modes"][mode]["enabled"] is True, f"{mode}: initial supported mode must be enabled"
    assert data["modes"]["fast"]["enabled"] is False, "fast remains reserved until configured"
    assert data["modes"]["fast"]["profiles"] == {}


def test_enabled_modes_map_every_role_to_an_existing_profile(registered_roles):
    modes = catalog("modes.toml")["modes"]
    roles = catalog("model-profiles.toml")["roles"]

    for name, mode in modes.items():
        assert set(mode) == {"enabled", "description", "profiles"}, name
        assert type(mode["enabled"]) is bool, name
        assert isinstance(mode["description"], str) and mode["description"].strip(), name
        assert isinstance(mode["profiles"], dict), name
        if mode["enabled"]:
            assert set(mode["profiles"]) == registered_roles, f"{name}: enabled mode has incomplete role coverage"
        for role, profile in mode["profiles"].items():
            assert role in registered_roles, f"{name}: unknown role {role}"
            assert isinstance(profile, str) and profile in roles[role]["profiles"], f"{name}/{role}: unknown profile {profile}"


@pytest.mark.parametrize("pipeline", sorted(PIPELINE_ROLES))
def test_pipeline_defaults_cover_all_required_and_conditional_roles(pipeline):
    data = catalog("pipeline-profiles.toml")
    roles = catalog("model-profiles.toml")["roles"]

    assert set(data) == {"schema_version", "pipelines"}
    assert type(data["schema_version"]) is int and data["schema_version"] == 1
    assert set(data["pipelines"]) == set(PIPELINE_ROLES), "full resolves its actual pipeline rather than a separate profile table"
    configuration = data["pipelines"][pipeline]
    assert set(configuration) <= {"defaults", "mode_overrides"}, pipeline
    assert set(configuration["defaults"]) == PIPELINE_ROLES[pipeline], f"{pipeline}: default role coverage differs from workflow"
    for role, profile in configuration["defaults"].items():
        assert profile == "balanced", f"{pipeline}/{role}: omitted mode and mode default must select balanced"
        assert profile in roles[role]["profiles"], f"{pipeline}/{role}: unknown default profile"


def test_pipeline_mode_overrides_reference_known_modes_roles_and_profiles():
    pipelines = catalog("pipeline-profiles.toml")["pipelines"]
    modes = catalog("modes.toml")["modes"]
    roles = catalog("model-profiles.toml")["roles"]

    for pipeline, configuration in pipelines.items():
        overrides = configuration.get("mode_overrides", {})
        assert isinstance(overrides, dict), pipeline
        for mode, bindings in overrides.items():
            assert mode in modes, f"{pipeline}: override references unknown mode {mode}"
            assert isinstance(bindings, dict), f"{pipeline}/{mode}: overrides must map roles to profiles"
            for role, profile in bindings.items():
                assert role in configuration["defaults"], f"{pipeline}/{mode}: role {role} is outside this pipeline"
                assert isinstance(profile, str) and profile in roles[role]["profiles"], f"{pipeline}/{mode}/{role}: unknown profile {profile}"
