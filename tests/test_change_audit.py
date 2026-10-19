"""Real Git integration tests for invocation deltas and baseline integrity."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from boundary_support import audit, entry, git, invoke, plan_file, snapshot, write


@pytest.mark.parametrize("kind", ["edit", "new", "delete", "mode", "index_only", "staged_delete"])
def test_audit_authorized_persisted_change_reports_worktree_and_index(boundary_repo, tmp_path, kind):
    path = "internal/httpapi/handler.go" if kind != "new" else "internal/httpapi/new.go"
    plan = plan_file(tmp_path, allowed=[entry(path)])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    target = boundary_repo / path
    if kind in {"edit", "new"}:
        write(boundary_repo, path, "package changed\n")
    elif kind in {"delete", "staged_delete"}:
        target.unlink()
        if kind == "staged_delete":
            git(boundary_repo, "add", "--", path)
    elif kind == "mode":
        target.chmod(0o755)
    elif kind == "index_only":
        original = target.read_text()
        target.write_text("package staged\n")
        git(boundary_repo, "add", "--", path)
        target.write_text(original)

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 0, result
    assert result["allowed"] is True
    assert result["violations"] == []
    changes = {change["path"]: change for change in result["changes"]}
    assert set(changes) == {path}, result
    assert changes[path]["allowed"] is True
    assert changes[path]["reason"]
    assert changes[path]["index_changed"] is (kind in {"index_only", "staged_delete"})
    assert changes[path]["worktree_changed"] is (kind != "index_only")


@pytest.mark.parametrize("path", ["internal/httpapi/handler_test.go", "internal/testutil/fake_server.go", "unknown.txt"])
def test_audit_changes_outside_invocation_are_denied(boundary_repo, tmp_path, path):
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    write(boundary_repo, path, "changed by invocation\n")

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 1, result
    assert result["allowed"] is False
    assert result["violations"], "Denied audit must surface a diagnostic"
    change = next(change for change in result["changes"] if change["path"] == path)
    assert change["allowed"] is False


def test_audit_preexisting_unchanged_dirty_files_are_not_agent_changes(boundary_repo, tmp_path):
    write(boundary_repo, "internal/httpapi/handler_test.go", "preexisting user work\n")
    write(boundary_repo, "internal/testutil/fake_server.go", "preexisting staged user work\n")
    git(boundary_repo, "add", "--", "internal/testutil/fake_server.go")
    write(boundary_repo, "preexisting-untracked.txt", "user notes\n")
    (boundary_repo / "root_test.go").unlink()
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    write(boundary_repo, "internal/httpapi/handler.go", "package implementation\n")

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 0, result
    assert {change["path"] for change in result["changes"]} == {"internal/httpapi/handler.go"}
    assert (boundary_repo / "preexisting-untracked.txt").read_text() == "user notes\n"


@pytest.mark.parametrize("mutation", ["edit_again", "restore_head", "stage_existing_dirty", "restore_deleted"])
def test_audit_changes_to_preexisting_dirty_state_are_attributed(boundary_repo, tmp_path, mutation):
    path = "internal/httpapi/handler_test.go"
    target = write(boundary_repo, path, "preexisting user work\n")
    if mutation == "restore_deleted":
        target.unlink()
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    if mutation == "edit_again":
        target.write_text("overwritten user work\n")
    elif mutation in {"restore_head", "restore_deleted"}:
        target.write_text("package example\n")
    else:
        git(boundary_repo, "add", "--", path)

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 1, result
    assert path in {change["path"] for change in result["changes"]}


@pytest.mark.parametrize("authorized_source", [False, True])
def test_audit_rename_requires_both_source_and_destination(boundary_repo, tmp_path, authorized_source):
    old, new = "internal/httpapi/handler.go", "cmd/ex-craft/renamed.go"
    allowed = [entry(new)] + ([entry(old)] if authorized_source else [])
    plan = plan_file(tmp_path, allowed=allowed)
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    git(boundary_repo, "mv", old, new)

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == (0 if authorized_source else 1), result
    changes = {change["path"]: change for change in result["changes"]}
    assert {old, new} <= set(changes), "Rename must check its deleted source and added destination"
    assert changes[old]["allowed"] is authorized_source
    assert changes[new]["allowed"] is True


def test_audit_renaming_test_into_source_does_not_launder_test_ownership(boundary_repo, tmp_path):
    old, new = "internal/httpapi/handler_test.go", "internal/httpapi/moved.go"
    plan = plan_file(tmp_path, allowed=[entry(new)])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    git(boundary_repo, "mv", old, new)

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 1, result
    assert any(change["path"] == old and not change["allowed"] for change in result["changes"])


def test_audit_ignored_untracked_write_is_not_exempt(boundary_repo, tmp_path):
    write(boundary_repo, ".gitignore", "ignored-output/\n")
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    write(boundary_repo, "ignored-output/cache.bin", "unexpected persisted write\n")

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 1, result
    assert any(change["path"] == "ignored-output/cache.bin" and not change["allowed"] for change in result["changes"])


@pytest.mark.parametrize("path", ["internal/with space.go", "internal/with\nnewline.go", "internal/λ.go"])
def test_audit_git_inventory_preserves_exact_untracked_path(boundary_repo, tmp_path, path):
    plan = plan_file(tmp_path, allowed=[entry(path)])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    write(boundary_repo, path)

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 0, result
    assert [change["path"] for change in result["changes"]] == [path]


@pytest.mark.parametrize("tamper", ["policy", "plan", "snapshot", "digest", "head"])
def test_audit_baseline_identity_or_control_tampering_stops_verification(boundary_repo, tmp_path, tamper):
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    if tamper == "policy":
        with (boundary_repo / "docs/llm/ownership.toml").open("a") as handle:
            handle.write("\n# changed policy\n")
    elif tamper == "plan":
        plan.write_text(plan.read_text() + "\n")
    elif tamper == "snapshot":
        baseline.write_text(baseline.read_text() + "\n")
    elif tamper == "digest":
        digest = "0" * 64
    elif tamper == "head":
        git(boundary_repo, "commit", "--allow-empty", "--quiet", "-m", "Unexpected HEAD change")

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 2, result
    assert result["allowed"] is False


def test_audit_baseline_from_another_repository_is_rejected(boundary_repo, tmp_path):
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    other = tmp_path / "other"
    git(tmp_path, "clone", "--quiet", str(boundary_repo), str(other))

    code, result = audit(other, plan, baseline, digest)

    assert code == 2, result
    assert result["allowed"] is False


@pytest.mark.parametrize("artifact", ["plan", "snapshot"])
def test_snapshot_control_artifacts_inside_checkout_are_invalid(boundary_repo, tmp_path, artifact):
    plan = plan_file(boundary_repo if artifact == "plan" else tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    output = (boundary_repo if artifact == "snapshot" else tmp_path) / "baseline.json"

    code, result = invoke("snapshot", "--root", str(boundary_repo), "--plan", str(plan), "--output", str(output))

    assert code == 2, result


def test_snapshot_unborn_repository_can_audit_initial_source_creation(tmp_path):
    root = tmp_path / "unborn"
    root.mkdir()
    git(root, "init", "--quiet")
    write(root, "docs/llm/ownership.toml", 'schema_version = 1\n[[rules]]\ncategory = "application_source"\ninclude = ["*.go"]\n')
    plan = plan_file(tmp_path, allowed=[entry("main.go")])
    baseline, digest = snapshot(root, plan, tmp_path)
    write(root, "main.go")

    code, result = audit(root, plan, baseline, digest)

    assert code == 0, result
    assert [change["path"] for change in result["changes"]] == ["main.go"]


def test_audit_git_worktree_dotgit_file_is_supported(boundary_repo, tmp_path):
    worktree = tmp_path / "worktree"
    git(boundary_repo, "worktree", "add", "--quiet", "-b", "boundary-worktree", str(worktree))
    assert (worktree / ".git").is_file()
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(worktree, plan, tmp_path)
    write(worktree, "internal/httpapi/handler.go", "package worktree\n")

    code, result = audit(worktree, plan, baseline, digest)

    assert code == 0, result
    assert [change["path"] for change in result["changes"]] == ["internal/httpapi/handler.go"]


def test_audit_new_symlink_at_allowed_path_is_denied(boundary_repo, tmp_path):
    path = "internal/new.go"
    plan = plan_file(tmp_path, allowed=[entry(path)])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    outside = tmp_path / "outside.go"
    outside.write_text("outside bytes\n")
    (boundary_repo / path).symlink_to(outside)

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code != 0, result
    assert result["allowed"] is False
    assert outside.read_text() == "outside bytes\n"


def test_snapshot_unresolved_index_conflict_is_invalid(boundary_repo, tmp_path):
    # Produce a real merge conflict, entirely inside this disposable repository.
    path = "internal/httpapi/handler.go"
    git(boundary_repo, "checkout", "--quiet", "-b", "other")
    write(boundary_repo, path, "package other\n")
    git(boundary_repo, "add", "--", path)
    git(boundary_repo, "commit", "--quiet", "-m", "Other side")
    git(boundary_repo, "checkout", "--quiet", "-")
    write(boundary_repo, path, "package this\n")
    git(boundary_repo, "add", "--", path)
    git(boundary_repo, "commit", "--quiet", "-m", "This side")
    import subprocess
    merge = subprocess.run(["git", "-c", "user.name=Boundary tests", "-c", "user.email=boundary@example.invalid", "merge", "other"], cwd=boundary_repo, capture_output=True)
    assert merge.returncode == 1, merge.stderr
    plan = plan_file(tmp_path, allowed=[entry(path)])

    code, result = invoke("snapshot", "--root", str(boundary_repo), "--plan", str(plan), "--output", str(tmp_path / "baseline.json"))

    assert code == 2, result


def test_audit_nested_repository_mutation_cannot_report_success(boundary_repo, tmp_path):
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    nested = boundary_repo / "internal/nested"
    nested.mkdir()
    git(nested, "init", "--quiet")
    write(nested, "new.go")

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code != 0, result
    assert result["allowed"] is False


def test_audit_repeated_unchanged_baseline_has_no_duplicate_effects(boundary_repo, tmp_path):
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)

    first = audit(boundary_repo, plan, baseline, digest)
    second = audit(boundary_repo, plan, baseline, digest)

    assert first == second
    assert first[0] == 0, first[1]
    assert first[1]["changes"] == []


def test_audit_index_only_test_contract_change_is_denied(boundary_repo, tmp_path):
    path = "internal/httpapi/handler_test.go"
    plan = plan_file(tmp_path, allowed=[entry("internal/httpapi/handler.go")])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    write(boundary_repo, path, "package rewritten_contract\n")
    git(boundary_repo, "add", "--", path)
    write(boundary_repo, path, "package example\n")

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code == 1, result
    change = next(change for change in result["changes"] if change["path"] == path)
    assert change["index_changed"] is True
    assert change["worktree_changed"] is False
    assert change["allowed"] is False


def test_audit_authorized_path_cannot_become_gitlink(boundary_repo, tmp_path):
    path = "internal/vendor.go"
    plan = plan_file(tmp_path, allowed=[entry(path)])
    baseline, digest = snapshot(boundary_repo, plan, tmp_path)
    head = git(boundary_repo, "rev-parse", "HEAD")
    git(boundary_repo, "update-index", "--add", "--cacheinfo", f"160000,{head},{path}")

    code, result = audit(boundary_repo, plan, baseline, digest)

    assert code != 0, result
    assert result["allowed"] is False
