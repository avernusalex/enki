"""Model catalog references and default compatibility across Enki adapters."""
from __future__ import annotations

import json
import re
import runpy
import tomllib
from zipfile import ZipFile

import pytest
import yaml

from boundary_support import REPO_ROOT
from test_worktree import approved_source as approved_source
from test_worktree import assert_success, execute, project as project


FLOW = REPO_ROOT / "flows/agent-pipeline"
TEMPLATES = FLOW / "templates"
CATALOGS = TEMPLATES / "docs/llm"
MATRIX_FILE = "model-matrix.toml"
PROFILES_PATH = "docs/llm/model-profiles.toml"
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


def read_matrix(path=FLOW / MATRIX_FILE):
    assert path.is_file(), f"Required upstream model matrix is missing: {path}"
    return tomllib.loads(path.read_text())


def matrix_profile(matrix, role, profile, runtime):
    bindings = matrix["roles"][role]["balanced" if profile == "default" else profile]
    selection = bindings[runtime] if runtime in bindings else bindings["claude"]
    alias, effort = selection.split(":")
    model = matrix["models"][alias]
    if runtime == "opencode" and runtime not in bindings:
        model = f"anthropic/{model}"
    return {"model": model, "effort": effort}


@pytest.fixture
def registered_roles():
    checker = runpy.run_path(str(REPO_ROOT / "scripts/check_agent_parity.py"))
    return checker["registered_roles"](TEMPLATES) | {"coordinator"}


def adapter_path(role, runtime):
    extension = "toml" if runtime == "codex" else "md"
    return f".{runtime}/agents/{role}.{extension}"


def adapter_profile(role, runtime, templates=TEMPLATES):
    source = (templates / adapter_path(role, runtime)).read_text()
    if runtime == "codex":
        metadata = tomllib.loads(source)
        return {"model": metadata["model"], "effort": metadata["model_reasoning_effort"]}
    metadata = yaml.safe_load(source.split("---", 2)[1])
    return {"model": metadata["model"], "effort": metadata["effort"]}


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


def test_architect_balanced_codex_profile_matches_its_matrix_assignment():
    roles = catalog("model-profiles.toml")["roles"]

    assert roles["architect"]["profiles"]["balanced"]["codex"] == matrix_profile(
        read_matrix(), "architect", "balanced", "codex",
    )


@pytest.mark.parametrize("runtime", sorted(RUNTIMES))
@pytest.mark.parametrize("profile", sorted(PROFILE_NAMES))
def test_catalog_profiles_match_the_author_matrix(registered_roles, runtime, profile):
    matrix = read_matrix()
    roles = catalog("model-profiles.toml")["roles"]

    assert matrix["schema_version"] == 1
    assert set(matrix["roles"]) == registered_roles
    for role in registered_roles:
        assert roles[role]["profiles"][profile][runtime] == matrix_profile(matrix, role, profile, runtime), (
            f"{role}/{profile}/{runtime}: generated profile differs from the author matrix"
        )
        if profile in {"default", "balanced"} and role != "coordinator":
            assert roles[role]["profiles"][profile][runtime] == adapter_profile(role, runtime), (
                f"{role}/{profile}/{runtime}: baseline profile differs from the native adapter"
            )


@pytest.fixture
def changed_matrix(approved_source):
    """Build a full source matrix with deliberate changes to the developer profiles."""
    profiles = catalog("model-profiles.toml")["roles"]
    models = {
        "test_codex": "test-codex-model",
        "test_claude": "test-claude-model",
        "test_opencode": "example/test-opencode-model",
    }
    aliases = {model: alias for alias, model in models.items()}
    roles = []
    for role, definition in profiles.items():
        roles.append(f"[roles.{role}]")
        for profile in sorted(PROFILE_NAMES - {"default"}):
            bindings = {}
            for runtime, selection in definition["profiles"][profile].items():
                model = selection["model"]
                alias = aliases.setdefault(model, f"model_{len(aliases)}")
                bindings[runtime] = f"{alias}:{selection['effort']}"
            if role == "developer" and profile == "balanced":
                bindings = {"codex": "test_codex:low", "claude": "test_claude:high"}
            if role == "developer" and profile == "quality":
                bindings["opencode"] = "test_opencode:max"
            inline = ", ".join(f"{runtime} = {json.dumps(value)}" for runtime, value in bindings.items())
            roles.append(f"{profile} = {{ {inline} }}")
    matrix = approved_source / "flows/agent-pipeline" / MATRIX_FILE
    content = ["schema_version = 1", "[models]"]
    content.extend(f"{alias} = {json.dumps(model)}" for model, alias in aliases.items())
    return matrix, "\n".join(content + roles) + "\n"


def install(source, target, installer, command="install"):
    args = (target, "--source-dir", source)
    if installer == "cli":
        return execute(target, "-m enki.cli", command, *args)
    return execute(target, "-I", source / "scripts/sync_agent_flow.py", *args)


def non_compute_metadata(path):
    content = path.read_bytes()
    if path.suffix == ".toml":
        metadata, separator, prompt = content.partition(b"developer_instructions")
    else:
        opening, metadata, prompt = content.split(b"---", 2)
        metadata = opening + b"---" + metadata
        separator = b"---"
    return re.sub(
        rb"^(model|model_reasoning_effort|effort)( =|:).*\n", b"", metadata, flags=re.MULTILINE,
    ) + separator + prompt


def assert_rendered_developer_profiles(root):
    result = tomllib.loads((root / PROFILES_PATH).read_text())["roles"]["developer"]["profiles"]
    expected = {
        "codex": {"model": "test-codex-model", "effort": "low"},
        "claude": {"model": "test-claude-model", "effort": "high"},
        "opencode": {"model": "anthropic/test-claude-model", "effort": "high"},
    }
    assert result["balanced"] == expected, "The balanced profile must use the matrix model IDs and effort"
    assert result["default"] == expected, "The installed default profile must mirror balanced"
    assert result["quality"]["opencode"] == {"model": "example/test-opencode-model", "effort": "max"}
    for runtime in sorted(RUNTIMES):
        assert adapter_profile("developer", runtime, root) == expected[runtime], (
            f"{runtime}: the native adapter must use the balanced profile"
        )


@pytest.mark.parametrize("installer", ["cli", "standalone"])
@pytest.mark.parametrize("command", ["install", "update"])
def test_installers_render_changed_model_matrix(approved_source, changed_matrix, project, installer, command):
    matrix, content = changed_matrix
    if command == "update":
        matrix.unlink(missing_ok=True)
        assert_success(install(approved_source, project, installer))
        assert (project / PROFILES_PATH).read_bytes() == (TEMPLATES / PROFILES_PATH).read_bytes()
    matrix.write_text(content)

    assert_success(install(approved_source, project, installer, command))

    assert_rendered_developer_profiles(project)
    for runtime in RUNTIMES:
        for source in (TEMPLATES / f".{runtime}/agents").iterdir():
            path = source.relative_to(TEMPLATES)
            assert non_compute_metadata(project / path) == non_compute_metadata(source), path
    for name in ("modes.toml", "pipeline-profiles.toml"):
        assert (project / "docs/llm" / name).read_bytes() == (CATALOGS / name).read_bytes(), name
    assert not (project / MATRIX_FILE).exists()

    with ZipFile(project / ".git/enki-worktree-source.zip") as archive:
        assert json.loads(archive.read("manifest.json"))["version"] == 1
        assert all(name.rsplit("/", 1)[-1] != MATRIX_FILE for name in archive.namelist())
        paths = [PROFILES_PATH, *(adapter_path("developer", runtime) for runtime in sorted(RUNTIMES))]
        for path in paths:
            member = f"flows/agent-pipeline/templates/{path}"
            assert archive.read(member) == (project / path).read_bytes(), member


@pytest.mark.parametrize("installer", ["cli", "standalone"])
def test_installers_reject_an_unknown_matrix_alias_before_writes(approved_source, changed_matrix, project, installer):
    matrix, content = changed_matrix
    matrix.write_text(content.replace("test_codex:low", "unknown_model:low"))
    exclude = project / ".git/info/exclude"
    before = exclude.read_bytes()

    result = install(approved_source, project, installer)

    assert result.returncode != 0, "An undefined matrix alias must reject installation"
    assert {path.name for path in project.iterdir()} == {".git"}
    assert exclude.read_bytes() == before


def test_standalone_dry_run_renders_matrix_without_executing_source_renderer(
    approved_source, changed_matrix, project, tmp_path,
):
    assert_success(install(approved_source, project, "standalone"))
    matrix, content = changed_matrix
    matrix.write_text(content)
    marker = tmp_path / "source-renderer-invoked"
    renderer = approved_source / "src/enki/model_matrix.py"
    with renderer.open("a") as script:
        script.write(f"\nPath({str(marker)!r}).touch()\n")

    def target_contents():
        return {
            path.relative_to(project): None if path.is_dir() else path.read_bytes()
            for path in project.rglob("*")
        }

    before = target_contents()
    result = execute(project, "-I", REPO_ROOT / "scripts/sync_agent_flow.py",
                     project, "--source-dir", approved_source, "--dry-run")

    assert_success(result)
    assert f"update  {PROFILES_PATH}" in result.stdout
    assert f"update  {adapter_path('developer', 'codex')}" in result.stdout
    assert target_contents() == before, "A dry run must preserve the target, including Git exclusions"
    assert not marker.exists(), "A dry run must not execute the renderer in the input source"


def matrix_command(source, operation, matrix):
    script = REPO_ROOT / "src/enki/model_matrix.py"
    assert script.is_file(), f"Required developer matrix command is missing: {script}"
    return execute(source, "-I", script, operation, "--flow-dir", matrix.parent)


def test_matrix_check_detects_stale_generated_templates_without_writes(approved_source, changed_matrix):
    matrix, content = changed_matrix
    matrix.write_text(content)
    generated = matrix.parent / "templates" / PROFILES_PATH
    before = generated.read_bytes()

    result = matrix_command(approved_source, "--check", matrix)

    assert result.returncode != 0, "Changing the matrix must make the checked-in profiles stale"
    assert generated.read_bytes() == before


def test_matrix_write_renders_the_catalog_and_native_adapters(approved_source, changed_matrix):
    matrix, content = changed_matrix
    matrix.write_text(content)

    result = matrix_command(approved_source, "--write", matrix)

    assert_success(result)
    assert_rendered_developer_profiles(matrix.parent / "templates")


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
