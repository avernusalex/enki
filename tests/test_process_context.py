"""The compiled process context must retain selected rules, facts and host settings."""

import shutil
import tomllib

import pytest

from boundary_support import REPO_ROOT


def context_module():
    try:
        from enki import process_context
    except ImportError as error:
        if error.name != "enki":
            raise
        pytest.fail("The ADR requires the public enki.process_context interfaces")
    return process_context


@pytest.fixture
def project_context(tmp_path):
    root = tmp_path / "disposable context"
    shutil.copytree(REPO_ROOT / "flows/agent-pipeline/templates", root)
    return root


@pytest.mark.parametrize("runtime", ["codex", "claude", "opencode"])
def test_resolve_profile_uses_selected_pipeline_mode_and_runtime(project_context, runtime):
    root = project_context
    catalogs = root / "docs/llm"
    pipelines = catalogs / "pipeline-profiles.toml"
    pipelines.write_text(
        pipelines.read_text() + '\n[pipelines.mixed.mode_overrides.quality]\ndevops = "efficient"\n'
    )
    profiles = tomllib.loads((catalogs / "model-profiles.toml").read_text())
    expected = profiles["roles"]["devops"]["profiles"]["efficient"][runtime]

    context = context_module().compile_context(root, "mixed", runtime, role="devops", mode="quality")
    profile = context_module().resolve_profile(root, "mixed", "devops", runtime, mode="quality")

    assert context["profile"] == profile
    assert {key: profile[key] for key in expected} == expected
    assert context_module().resolve_profile(root, "mixed", "devops", runtime)["model"] == (
        profiles["roles"]["devops"]["profiles"]["balanced"][runtime]["model"]
    )


@pytest.mark.parametrize(("pipeline", "subtype", "needed"), [
    ("fix", None, ["fix", "baseline", "reviewer"]),
    ("code", None, ["code", "test-dependency preparation", "reviewer"]),
    ("code-only", None, ["test-dependency preparation", "fixer", "validator"]),
    ("deploy-only", None, ["devops", "rollout", "validator"]),
    ("mixed", None, ["code-only", "deploy-only", "validator"]),
    ("iac", None, ["disposable target", "validator", "artifact"]),
    ("plan", None, ["planner", "architect"]),
    ("audit", None, ["auditor"]),
    ("review", "code", ["inventory", "reviewer"]),
    ("review", "sec", ["inventory", "security-reviewer"]),
    ("review", "full", ["inventory", "coverage", "validator"]),
    ("sync", None, ["memory"]),
    ("task", None, ["task", "create", "delete"]),
])
def test_compile_context_includes_rules_for_every_process(project_context, pipeline, subtype, needed):
    result = context_module().compile_context(project_context, pipeline, "codex", subtype=subtype)

    assert result["sources"], f"{pipeline}/{subtype}: missing provenance"
    body = result["text"].lower()
    for term in needed:
        assert term in body, f"{pipeline}/{subtype}: missing applicable rule about {term}"
    if pipeline in {"sync", "task"}:
        assert "test-dependency preparation" not in body
        assert "disposable target" not in body
    elif pipeline not in {"review", "audit", "plan"}:
        for term in ("snapshot", "audit", "approval"):
            assert term in body, f"{pipeline}: missing common gate about {term}"


def test_compile_context_preserves_project_owned_iac_facts(project_context):
    relative = "docs/llm/ops/iac.md"
    local = project_context / relative
    local.write_text(local.read_text().replace("Disposable target type: unset", "Disposable target type: alder-local-only"))

    result = context_module().compile_context(project_context, "iac", "claude")

    assert relative in str(result["sources"])
    assert "alder-local-only" in result["text"]


@pytest.mark.parametrize(("pipeline", "trigger", "full"), [
    ("plan", "Команда `enki plan <prompt>`", False),
    ("iac", "Команда `enki iac <prompt>`", False),
    ("code-only", "Предлагает `enki iac` и ждёт явного выбора", True),
])
def test_compile_context_scopes_milestone_trigger_to_selected_command(project_context, pipeline, trigger, full):
    text = context_module().compile_context(project_context, pipeline, "codex")["text"]

    assert trigger in text
    assert "подтверждает acceptance criteria" in text
    assert "`CLARIFICATION REQUIRED` пользователю" in text
    assert ("Определяет тип для `full`" in text) is full
    assert ("Предлагает `enki iac` и ждёт явного выбора" in text) is full


def test_compile_context_missing_required_canonical_rules_fails_visibly(project_context):
    (project_context / "docs/llm/pipeline.md").unlink()

    with pytest.raises((ValueError, FileNotFoundError), match="pipeline.md"):
        context_module().compile_context(project_context, "code-only", "codex")


@pytest.mark.parametrize("mode", ["fast", "unknown", "cost-efficient"])
def test_resolve_profile_invalid_or_disabled_mode_does_not_fall_back(project_context, mode):
    with pytest.raises(ValueError):
        context_module().resolve_profile(project_context, "fix", "developer", "codex", mode=mode)


def test_compile_context_explicit_security_preserves_independent_review(project_context):
    compiler = context_module()
    result = compiler.compile_context(project_context, "fix", "opencode", security=True)

    assert "security-reviewer" in result["text"].lower()
    assert "reviewer" in result["text"].lower()
    with pytest.raises(ValueError):
        compiler.compile_context(project_context, "sync", "opencode", security=True)


@pytest.mark.parametrize("runtime", ["codex", "claude", "opencode"])
@pytest.mark.parametrize(("pipeline", "subtype"), [
    ("fix", None),
    ("code", None),
    ("code-only", None),
    ("deploy-only", None),
    ("mixed", None),
    ("iac", None),
    ("plan", None),
    ("audit", None),
    ("review", "code"),
    ("review", "sec"),
    ("review", "full"),
])
def test_compile_context_assignment_delivery_available_on_each_delegated_route(project_context, runtime, pipeline, subtype):
    compiler = context_module()
    context = compiler.compile_context(project_context, pipeline, runtime, subtype=subtype)["text"].lower()

    for requirement in ("--brief", "--include-role", "sha-256", "manual"):
        assert requirement in context, f"{pipeline}/{subtype}/{runtime} omits {requirement}"
    if pipeline in {"fix", "plan"}:
        for role_free in ("task", "sync"):
            body = compiler.compile_context(project_context, role_free, runtime)["text"]
            assert "--brief" not in body, f"{role_free} has no delegated assignment"
