import hashlib
import os
import subprocess
import tracemalloc

import pytest

from boundary_support import audit, check, entry, git, plan_file, snapshot, write
from enki import project_worker, run_report


ROUTE = "app/[id]/page.tsx"


@pytest.mark.parametrize("tracking", ["tracked", "untracked", "ignored"])
def test_guard_audits_changes_to_literal_route_in_all_tracking_states(boundary_repo, tmp_path, tracking):
    root = boundary_repo
    write(root, "docs/llm/ownership.toml", 'schema_version = 1\n[[rules]]\n'
          'category = "application_source"\ninclude = ["app/**"]\n')
    write(root, ROUTE, "before")
    if tracking == "tracked":
        git(root, "add", "--", ROUTE)
    if tracking == "ignored":
        write(root, ".gitignore", "app/\n")
    plan = plan_file(tmp_path, role="reviewer")
    baseline, digest = snapshot(root, plan, tmp_path)
    write(root, ROUTE, "after!")

    code, decision = audit(root, plan, baseline, digest)

    assert code == 1 and not decision["allowed"]
    assert {change["path"] for change in decision["changes"]} == {ROUTE}


def test_literal_grant_matches_only_the_bracketed_route(boundary_repo, tmp_path):
    write(boundary_repo, "docs/llm/ownership.toml", 'schema_version = 1\n[[rules]]\n'
          'category = "application_source"\ninclude = ["app/**"]\n')
    plan = plan_file(tmp_path, allowed=[entry(ROUTE) | {"literal": True}])

    decision = [check(boundary_repo, plan, path)[0] for path in (ROUTE, "app/i/page.tsx", "app/d/page.tsx")]

    assert decision == [0, 1, 1]


@pytest.mark.parametrize("replace_directory", [True, False])
def test_guard_and_both_candidate_trees_handle_file_directory_replacements(
    boundary_repo, tmp_path, replace_directory
):
    root = boundary_repo
    leaf, nested = "internal/switch.go", "internal/switch.go/app.go"
    removed, added = (nested, leaf) if replace_directory else (leaf, nested)
    original = write(root, removed, "before\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "replacement baseline")
    base = git(root, "rev-parse", "HEAD")
    records, _ = project_worker.snapshot(root)
    plan = plan_file(tmp_path, allowed=[entry(removed), entry(added)])
    baseline, digest = snapshot(root, plan, tmp_path)
    original.unlink()
    if replace_directory:
        original.parent.rmdir()
    changed = write(root, added, "after\n")
    changed.chmod(0o755)
    index = {**os.environ, "GIT_INDEX_FILE": str(tmp_path / "independent-index")}

    def git_index(*args):
        return subprocess.check_output(["git", *args], cwd=root, env=index, text=True).strip()

    git_index("read-tree", base)
    git_index("add", "-A")
    expected = git_index("write-tree")

    code, decision = audit(root, plan, baseline, digest)
    assert code == 0, decision
    assert {change["path"] for change in decision["changes"]} == {removed, added}
    assert project_worker.candidate_tree(root, records, base) == expected
    assert run_report.application_candidate_tree(root, records, base) == expected
    assert git(root, "write-tree") == git(root, "rev-parse", "HEAD^{tree}")


def test_guard_snapshot_streams_large_ignored_file(boundary_repo, tmp_path):
    write(boundary_repo, ".gitignore", "large.dat\n")
    with (boundary_repo / "large.dat").open("wb") as stream:
        block = b"snapshot evidence" * 65536
        for _ in range(16):
            stream.write(block)
    plan = plan_file(tmp_path, role="reviewer")

    tracemalloc.start()
    try:
        snapshot(boundary_repo, plan, tmp_path)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert peak < 8 * 1024 * 1024, f"Inventory allocated {peak:,} bytes for a single large file"


def test_application_snapshot_keeps_digest_and_git_blob_coherent_under_mutation(
    boundary_repo, monkeypatch
):
    name = "src/changing.py"
    path = write(boundary_repo, name, "original baseline\n")
    path.chmod(0o755)
    baseline, _ = run_report.application_snapshot(boundary_repo)
    first = b"first revision of the candidate\n"
    second = b"second revision of the candidate\n"
    path.write_bytes(first)
    run = subprocess.run
    mutated = False

    def mutate_before_git_hash(argv, *args, **kwargs):
        nonlocal mutated
        if not mutated and "hash-object" in argv and "-w" in argv:
            path.write_bytes(second)
            mutated = True
        return run(argv, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", mutate_before_git_hash)

    try:
        records, objects = run_report.application_snapshot(
            boundary_repo, write_objects=True, baseline=baseline
        )
    except ValueError as exc:
        assert mutated and name in str(exc), f"Unexpected candidate snapshot error: {exc}"
        return

    assert mutated, "The mutation was not injected during Git blob creation"
    key = os.fsencode(name).hex()
    blob = subprocess.check_output(["git", "cat-file", "blob", objects[key]], cwd=boundary_repo)
    assert blob in (first, second)
    assert records[key] == ["100755", hashlib.sha256(blob).hexdigest()], (
        "The candidate digest and Git blob were observed from different file contents"
    )
