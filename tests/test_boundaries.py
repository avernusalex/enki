"""Executable classification and role ceilings through the public check command."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boundary_support import GO_POLICY, check, entry, plan_file, write


@pytest.mark.parametrize("role,path,category,allowed", [
    ("developer", "internal/httpapi/handler.go", "application_source", True),
    ("developer", "cmd/ex-craft/main.go", "application_source", True),
    ("developer", "internal/httpapi/handler_test.go", "tests", False),
    ("developer", "internal/testutil/fake_server.go", "test_support", False),
    ("test-writer", "internal/httpapi/handler_test.go", "tests", True),
    ("test-writer", "root_test.go", "tests", True),
    ("test-writer", "internal/testutil/fake_server.go", "test_support", True),
    ("test-writer", "internal/httpapi/handler.go", "application_source", False),
    ("fixer", "internal/httpapi/handler_test.go", "tests", False),
    ("fixer", "internal/testutil/fake_server.go", "test_support", False),
    ("developer-junior", "internal/httpapi/handler.go", "application_source", True),
    ("developer-junior", "internal/httpapi/handler_test.go", "tests", False),
    ("developer-junior", "internal/testutil/fake_server.go", "test_support", False),
    ("developer-junior", "go.mod", "manifests_build", False),
    ("test-writer-junior", "internal/httpapi/handler_test.go", "tests", True),
    ("test-writer-junior", "internal/testutil/fake_server.go", "test_support", False),
    ("test-writer-junior", "internal/httpapi/handler.go", "application_source", False),
    ("test-writer", "go.mod", "manifests_build", False),
    ("developer", "go.mod", "manifests_build", True),
])
def test_check_go_layout_role_ceiling_controls_access(boundary_repo, tmp_path, role, path, category, allowed):
    plan = plan_file(tmp_path, role=role, allowed=[entry(path, category)])

    code, result = check(boundary_repo, plan, path)

    assert (code == 0) is allowed, f"{role} {path}: {result}"
    assert result["allowed"] is allowed
    assert result["path"] == path
    assert result["reason"], "Access decisions must explain their reason"
    if allowed:
        assert (result["category"], result["domain"]) == (category, "application")


@pytest.mark.parametrize("path,category,role", [
    ("src/server.py", "application_source", "developer"),
    ("services/orders/src/server.py", "application_source", "developer"),
    ("tests/test_server.py", "tests", "test-writer"),
    ("src/widget.test.ts", "tests", "test-writer"),
    ("src/widget.ts", "application_source", "developer"),
    ("src/support/fake.ts", "test_support", "test-writer"),
])
def test_check_legacy_and_typescript_layouts_use_declared_responsibility(boundary_repo, tmp_path, path, category, role):
    policy = '''schema_version = 1
[[rules]]
category = "application_source"
include = ["src/**", "services/**/src/**"]
exclude = ["**/*.test.ts", "src/support/**"]
[[rules]]
category = "tests"
include = ["tests/**", "**/*.test.ts"]
[[rules]]
category = "test_support"
include = ["src/support/**"]
'''
    write(boundary_repo, "docs/llm/ownership.toml", policy)
    plan = plan_file(tmp_path, role=role, allowed=[entry(path, category)])

    code, result = check(boundary_repo, plan, path)

    assert code == 0, result
    assert result["category"] == category


@pytest.mark.parametrize("path", ["unknown.bin", "internal/httpapi/readme.md", "nested/cmd/app.go"])
def test_check_unknown_paths_do_not_inherit_source_permissions(boundary_repo, tmp_path, path):
    plan = plan_file(tmp_path, allowed=[entry(path)])

    code, result = check(boundary_repo, plan, path)

    assert code != 0, result
    assert result["allowed"] is False


def test_check_classified_path_missing_from_exact_plan_is_denied(boundary_repo, tmp_path):
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])

    code, result = check(boundary_repo, plan, "cmd/ex-craft/main.go")

    assert code == 1, result
    assert result["allowed"] is False


def test_check_empty_plan_grants_nothing(boundary_repo, tmp_path):
    plan = plan_file(tmp_path)

    code, result = check(boundary_repo, plan, "internal/httpapi/handler.go")

    assert code == 1, result
    assert result["allowed"] is False


@pytest.mark.parametrize("reverse", [False, True])
def test_check_overlapping_categories_are_denied_independent_of_rule_order(boundary_repo, tmp_path, reverse):
    rules = ['category = "application_source"\ninclude = ["internal/**"]',
             'category = "test_support"\ninclude = ["internal/testutil/**"]']
    if reverse:
        rules.reverse()
    write(boundary_repo, "docs/llm/ownership.toml", "schema_version = 1\n" + "".join("[[rules]]\n" + rule + "\n" for rule in rules))
    path = "internal/testutil/fake_server.go"
    plan = plan_file(tmp_path, allowed=[entry(path)])

    code, result = check(boundary_repo, plan, path)

    assert code != 0, result
    assert result["allowed"] is False


def test_check_duplicate_same_category_rules_are_unambiguous(boundary_repo, tmp_path):
    write(boundary_repo, "docs/llm/ownership.toml", GO_POLICY + '\n[[rules]]\ncategory = "tests"\ninclude = ["root_test.go"]\n')
    plan = plan_file(tmp_path, role="test-writer", allowed=[entry("root_test.go", "tests")])

    code, result = check(boundary_repo, plan, "root_test.go")

    assert code == 0, result
    assert result["category"] == "tests"


def test_check_exclusion_is_local_and_does_not_grant_another_category(boundary_repo, tmp_path):
    policy = '''schema_version = 1
[[rules]]
category = "application_source"
include = ["internal/**"]
exclude = ["internal/testutil/**"]
[[rules]]
category = "tests"
include = ["**/*_test.go"]
exclude = ["internal/httpapi/handler.go"]
'''
    write(boundary_repo, "docs/llm/ownership.toml", policy)
    plan = plan_file(tmp_path, role="test-writer", allowed=[entry("internal/testutil/fake_server.go", "test_support")])

    code, result = check(boundary_repo, plan, "internal/testutil/fake_server.go")

    assert code != 0, result
    assert result["allowed"] is False


@pytest.mark.parametrize("path,allowed", [
    ("root_test.go", True), ("internal/httpapi/handler_test.go", True),
    ("Root_Test.go", False), ("root_test.go/child", False),
    ("a/b_test.go", True), ("handler.go", False),
])
def test_check_component_glob_zero_depth_and_case_are_exact(boundary_repo, tmp_path, path, allowed):
    write(boundary_repo, "docs/llm/ownership.toml", 'schema_version = 1\n[[rules]]\ncategory = "tests"\ninclude = ["**/*_test.go"]\n')
    plan = plan_file(tmp_path, role="test-writer", allowed=[entry(path, "tests")])

    code, result = check(boundary_repo, plan, path)

    assert (code == 0) is allowed, result


@pytest.mark.parametrize("path", ["", "/tmp/out.go", "../out.go", "internal/../out.go", "./root_test.go", "internal//x.go", "internal\\x.go"])
def test_check_unsafe_paths_fail_closed(boundary_repo, tmp_path, path):
    plan = plan_file(tmp_path, allowed=[entry(path)])

    code, result = check(boundary_repo, plan, path)

    assert code == 2, result
    assert result["allowed"] is False


@pytest.mark.parametrize("pattern", ["internal/**test.go", "../*.go", "/internal/**", "internal\\*.go", "internal//*.go"])
def test_check_malformed_policy_pattern_is_invalid(boundary_repo, tmp_path, pattern):
    write(boundary_repo, "docs/llm/ownership.toml", 'schema_version = 1\n[[rules]]\ncategory = "application_source"\ninclude = [' + json.dumps(pattern) + ']\n')
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])

    code, result = check(boundary_repo, plan, "internal/httpapi/handler.go")

    assert code == 2, result


@pytest.mark.parametrize("mutation", ["version", "role", "chain", "missing_allowed", "wrong_allowed_type", "glob_path", "inconsistent_duplicate", "missing_category"])
def test_check_entire_malformed_plan_is_rejected(boundary_repo, tmp_path, mutation):
    path = "internal/httpapi/handler.go"
    plan = plan_file(tmp_path, allowed=[entry(path)])
    data = json.loads(plan.read_text())
    if mutation == "version":
        data["schema_version"] = 99
    elif mutation == "role":
        data["role"] = "unrestricted"
    elif mutation == "chain":
        data["chain"] = "mixed"
    elif mutation == "missing_allowed":
        del data["allowed"]
    elif mutation == "wrong_allowed_type":
        data["allowed"] = "all"
    elif mutation == "glob_path":
        data["allowed"][0]["path"] = "internal/**"
    elif mutation == "inconsistent_duplicate":
        data["allowed"].append(entry(path, "tests"))
    elif mutation == "missing_category":
        del data["allowed"][0]["category"]
    plan.write_text(json.dumps(data))

    code, result = check(boundary_repo, plan, path)

    assert code == 2, result


def test_check_forbidden_unused_plan_entry_invalidates_otherwise_allowed_request(boundary_repo, tmp_path):
    path = "internal/httpapi/handler.go"
    plan = plan_file(tmp_path, allowed=[entry(path), entry("root_test.go", "tests")])

    code, result = check(boundary_repo, plan, path)

    assert code != 0, result
    assert result["allowed"] is False


@pytest.mark.parametrize("policy", [
    "schema_version = 99\nrules = []\n", "schema_version = 1\nrules = 'all'\n",
    'schema_version = 1\n[[rules]]\ncategory = "unknown"\ninclude = ["**"]\n',
    'schema_version = 1\n[[rules]]\ncategory = "application_source"\ndomain = "iac"\ninclude = ["**"]\n',
    'schema_version = 1\n[[rules]]\ncategory = "deployment_iac"\ninclude = ["**"]\n',
    'schema_version = 1\n[[rules]]\ncategory = "tests"\ndomain = "deployment"\ninclude = ["**"]\n',
    'schema_version = 1\n[[rules]]\ncategory = "tests"\ninclude = "**"\n',
])
def test_check_invalid_policy_schema_never_grants_access(boundary_repo, tmp_path, policy):
    write(boundary_repo, "docs/llm/ownership.toml", policy)
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])

    code, result = check(boundary_repo, plan, "internal/httpapi/handler.go")

    assert code == 2, result


@pytest.mark.parametrize("category,domain,path,role,chain,allowed", [
    ("tests", "iac", "checks/policy.rego", "iac-test-writer", "iac", True),
    ("test_support", "iac", "checks/helper.py", "iac-test-writer", "iac", True),
    ("tests", "iac", "checks/policy.rego", "test-writer", "code-only", False),
    ("tests", "application", "checks/policy.rego", "iac-test-writer", "iac", False),
    ("deployment_iac", "iac", "infra/main.tf", "iac-developer", "iac", True),
    ("deployment_iac", "iac", "infra/main.tf", "developer", "code-only", False),
    ("manifests_build", "iac", "infra/lock", "iac-developer", "iac", True),
    ("manifests_build", "application", "go.mod", "iac-developer", "iac", False),
    ("deployment_iac", "deployment", "release/restart.sh", "devops", "deploy-only", True),
    ("manifests_build", "deployment", "release/build.yaml", "devops", "deploy-only", True),
    ("application_source", "application", "internal/handler.go", "devops", "deploy-only", False),
    ("tests", "iac", "checks/policy.rego", "fixer", "iac", False),
    ("test_support", "iac", "checks/helper.py", "fixer", "iac", False),
    ("deployment_iac", "iac", "infra/main.tf", "fixer", "iac", True),
    ("deployment_iac", "deployment", "release/restart.sh", "fixer", "deploy-only", True),
    ("application_source", "application", "internal/handler.go", "fixer", "deploy-only", False),
    ("documentation", "application", "docs/llm/decisions/0002.md", "architect", "code-only", True),
    ("documentation", "application", "docs/guide.md", "architect", "code-only", False),
    ("documentation", "application", "docs/llm/audit/product.md", "auditor", "code-only", True),
    ("documentation", "application", "docs/llm/ops/builds.md", "auditor", "code-only", True),
    ("documentation", "application", "docs/llm/tech-debt.md", "auditor", "code-only", True),
    ("documentation", "application", "docs/llm/pipeline.md", "auditor", "code-only", False),
    ("application_source", "application", "internal/handler.go", "planner", "code-only", False),
    ("application_source", "application", "internal/handler.go", "reviewer", "code-only", False),
    ("application_source", "application", "internal/handler.go", "validator", "code-only", False),
])
def test_check_role_domain_and_documentary_subtree_limits(boundary_repo, tmp_path, category, domain, path, role, chain, allowed):
    write(boundary_repo, "docs/llm/ownership.toml", f'schema_version = 1\n[[rules]]\ncategory = "{category}"\ndomain = "{domain}"\ninclude = ["{path}"]\n')
    plan = plan_file(tmp_path, role=role, chain=chain, allowed=[entry(path, category, domain)])

    code, result = check(boundary_repo, plan, path)

    assert (code == 0) is allowed, f"{role}/{chain} {path}: {result}"
    assert result["allowed"] is allowed


@pytest.mark.parametrize("path", ["docs/llm/ownership.toml", ".enki/boundary_guard.py", ".codex/agents/developer.toml", "docs/llm/boundaries.md", ".git/config"])
def test_check_control_files_cannot_be_reclassified_as_application_source(boundary_repo, tmp_path, path):
    write(boundary_repo, "docs/llm/ownership.toml", 'schema_version = 1\n[[rules]]\ncategory = "application_source"\ninclude = ["**"]\n')
    plan = plan_file(tmp_path, allowed=[entry(path)])

    code, result = check(boundary_repo, plan, path)

    assert code != 0, result
    assert result["allowed"] is False


def test_check_symlink_ancestor_does_not_escape_repository(boundary_repo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (boundary_repo / "internal/escape").symlink_to(outside, target_is_directory=True)
    path = "internal/escape/new.go"
    plan = plan_file(tmp_path, allowed=[entry(path)])

    code, result = check(boundary_repo, plan, path)

    assert code != 0, result
    assert not (outside / "new.go").exists()


@pytest.mark.parametrize("plan_text", ["null", "[]", "{", '{"schema_version": true, "role": "developer", "chain": "code-only", "allowed": []}'])
def test_check_plan_json_and_scalar_types_must_be_valid(boundary_repo, tmp_path, plan_text):
    plan = tmp_path / "plan.json"
    plan.write_text(plan_text)

    code, result = check(boundary_repo, plan, "internal/httpapi/handler.go")

    assert code == 2, result


@pytest.mark.parametrize("policy_text", ['schema_version = true\nrules = []\n', 'schema_version = 1\n[[rules]]\ncategory = "tests"\n', 'schema_version = 1\n[[rules]]\ncategory = "tests"\ninclude = [4]\n', 'schema_version = 1\n[[rules]]\ncategory = "tests"\ninclude = ["**"]\nexclude = "all"\n', 'schema_version = 1\n[[rules]\n'])
def test_check_policy_missing_fields_wrong_types_and_bad_toml_are_invalid(boundary_repo, tmp_path, policy_text):
    write(boundary_repo, "docs/llm/ownership.toml", policy_text)
    plan = plan_file(tmp_path, role="test-writer", allowed=[entry("root_test.go", "tests")])

    code, result = check(boundary_repo, plan, "root_test.go")

    assert code == 2, result


def test_check_missing_ownership_has_no_implicit_fallback(boundary_repo, tmp_path):
    (boundary_repo / "docs/llm/ownership.toml").unlink()
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])

    code, result = check(boundary_repo, plan, "internal/httpapi/handler.go")

    assert code == 2, result


@pytest.mark.parametrize("path,allowed", [("src/a1.py", True), ("src/b2.py", True), ("src/c1.py", False), ("src/nested/a1.py", False)])
def test_check_component_wildcards_do_not_cross_path_separator(boundary_repo, tmp_path, path, allowed):
    write(boundary_repo, "docs/llm/ownership.toml", 'schema_version = 1\n[[rules]]\ncategory = "application_source"\ninclude = ["src/[ab]?.py"]\n')
    plan = plan_file(tmp_path, allowed=[entry(path)])

    code, result = check(boundary_repo, plan, path)

    assert (code == 0) is allowed, result


@pytest.mark.parametrize("path,category", [
    ("src/package.json", "manifests_build"),
    ("services/orders/src/package.json", "manifests_build"),
    ("src/README.md", "documentation"),
    ("services/orders/src/README.md", "documentation"),
])
def test_check_compatibility_seed_nested_non_source_files_retain_category(boundary_repo, tmp_path, path, category):
    seed = Path(__file__).resolve().parents[1] / "flows/agent-pipeline/templates/docs/llm/ownership.toml"
    write(boundary_repo, "docs/llm/ownership.toml", seed.read_text())
    plan = plan_file(tmp_path)

    code, result = check(boundary_repo, plan, path)

    assert code == 1, result
    assert result["allowed"] is False, "An empty exact plan never grants access"
    assert result["category"] == category, f"The compatibility seed must classify {path} by responsibility, regardless of its parent directory: {result}"
    assert result["domain"] == "application"
