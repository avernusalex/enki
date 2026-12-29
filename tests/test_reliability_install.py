import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

import pytest

from boundary_support import REPO_ROOT, git, write
from enki import cli, installer, worktree_source
from test_worktree import approved_source as approved_source, project as project
from test_worktree import assert_success, execute, new_worktree


RELEASE = "2ffc207dc6eba50b80e9badd3ae9a8403836c415"
HELPERS = ("process_context.py", "runtime.py")


@pytest.fixture(scope="module")
def released_source(tmp_path_factory):
    source = tmp_path_factory.mktemp("historical-source") / "v0.1.25"
    # Resolve the reviewed release object offline, even if the tag is absent.
    fixture_repo = Path(os.environ.get("ENKI_TEST_RELEASE_REPO", REPO_ROOT)).resolve()
    existing = subprocess.run(
        ["git", "cat-file", "-e", f"{RELEASE}^{{commit}}"], cwd=fixture_repo, check=False,
        capture_output=True,
    )
    if existing.returncode:
        pytest.fail(
            f"Missing local Enki v0.1.25 commit {RELEASE}. "
            "Point ENKI_TEST_RELEASE_REPO to a local repository with that commit."
        )
    git(fixture_repo, "clone", "--quiet", "--shared", "--no-checkout", str(fixture_repo), str(source))
    git(source, "checkout", "--quiet", "--detach", RELEASE)
    return source


def install_release(project, source):
    assert_success(execute(project, f"-I {source / 'scripts/sync_agent_flow.py'}", project,
                           "--source-dir", source))


def archive(project):
    return Path(git(project, "rev-parse", "--path-format=absolute", "--git-common-dir")) / worktree_source.ARCHIVE_NAME


def test_released_updater_two_pass_migration_declares_and_verifies_reader(
    project, approved_source, released_source, tmp_path
):
    install_release(project, released_source)
    updater = project / ".enki/sync_agent_flow.py"
    assert updater.read_bytes() == (released_source / "scripts/sync_agent_flow.py").read_bytes()
    cached = archive(project)
    historical = tmp_path / "historical-cache"
    historical.mkdir()
    (historical / cached.name).write_bytes(cached.read_bytes())
    unpacked = tmp_path / "unpacked"
    identity = worktree_source.unpack_primary_installation(historical, unpacked)
    assert identity["commit"] == RELEASE
    assert all(not (project / ".enki" / name).exists() for name in HELPERS)

    assert_success(execute(project, "-I .enki/sync_agent_flow.py", project, "--source-dir", approved_source))
    assert updater.read_bytes() == (approved_source / "scripts/sync_agent_flow.py").read_bytes()
    assert_success(execute(project, "-I .enki/sync_agent_flow.py", project, "--source-dir", approved_source))

    lock = json.loads((project / ".enki/flow.lock").read_text())
    assert lock["commit"] == git(approved_source, "rev-parse", "HEAD")
    with ZipFile(cached) as saved:
        manifest = json.loads(saved.read("manifest.json"))
        assert manifest["version"] == 1
        assert type(manifest["min_reader"]) is int and manifest["min_reader"] == 2
        assert manifest["coordinator_helpers"] is True
        assert manifest["identity"] == {key: lock[key] for key in worktree_source.IDENTITY_FIELDS}
        assert saved.read("flows/agent-pipeline/templates/AGENTS.md") == (project / "AGENTS.md").read_bytes()
        for name in HELPERS:
            assert saved.read(f"src/enki/{name}") == (project / ".enki" / name).read_bytes()
            assert (project / ".enki" / name).read_bytes() == (approved_source / "src/enki" / name).read_bytes()


@pytest.mark.parametrize("removed", [("runtime.py",), ("process_context.py",), HELPERS])
def test_implicit_repair_never_downgrades_required_coordinator_helpers(
    project, approved_source, released_source, removed
):
    install_release(project, released_source)
    cached = archive(project).read_bytes()
    child = new_worktree(project, "current-install")
    assert_success(execute(child, "-m enki.cli", "worktree", "prepare", child,
                           "--from", project, "--source-dir", approved_source))
    for name in removed:
        (child / ".enki" / name).unlink()
    paths = [".enki/flow.lock", "AGENTS.md", *[f".enki/{name}" for name in HELPERS if name not in removed]]
    before = {name: (child / name).read_bytes() for name in paths}

    result = execute(child, "-m enki.cli", "worktree", "prepare")

    assert result.returncode != 0, "Incompatible cache incorrectly reported readiness"
    assert {name: (child / name).read_bytes() for name in paths} == before
    assert archive(project).read_bytes() == cached


@pytest.mark.parametrize("helper", ["runtime.py", "process_context.py", "tasks.py"])
def test_repeat_prepare_repairs_modified_managed_helper(project, approved_source, helper):
    assert_success(execute(project, "-m enki.cli", "install", project,
                           "--source-dir", approved_source))
    child = new_worktree(project, "damaged-helper")
    assert_success(execute(child, "-m enki.cli", "worktree", "prepare"))
    cached = archive(project).read_bytes()
    managed = child / ".enki" / helper
    expected = (approved_source / "src/enki" / helper).read_bytes()
    assert managed.read_bytes() == expected
    managed.write_bytes(expected[:32])
    owned = write(child, "docs/llm/STATE.md", "# Worktree-owned handoff\n")

    result = execute(child, "-m enki.cli", "worktree", "prepare")

    assert_success(result)
    assert managed.read_bytes() == expected, f"Prepare returned success with a truncated {helper}"
    assert owned.read_text() == "# Worktree-owned handoff\n"
    assert archive(project).read_bytes() == cached


def test_archive_creation_accepts_pre_zip_normalized_timestamps(project, approved_source):
    os.utime(approved_source / "src/enki/runtime.py", (0, 0))
    os.utime(approved_source / "flows/agent-pipeline/templates/AGENTS.md", (0, 0))

    result = execute(project, "-m enki.cli", "install", project, "--source-dir", approved_source)

    assert_success(result)
    with ZipFile(archive(project)) as saved:
        regular = saved.getinfo("src/enki/runtime.py")
        rendered = saved.getinfo("flows/agent-pipeline/templates/docs/llm/model-profiles.toml")
        assert regular.date_time == rendered.date_time


def test_archive_stage_failure_preserves_previous_installation_and_cache(
    project, approved_source, monkeypatch
):
    assert_success(execute(project, "-m enki.cli", "install", project, "--source-dir", approved_source))
    paths = [project / "AGENTS.md", project / ".enki/flow.lock", archive(project)]
    before = [path.read_bytes() for path in paths]
    write(approved_source, "flows/agent-pipeline/templates/AGENTS.md", "# Different source instructions\n")
    git(approved_source, "add", ".")
    git(approved_source, "commit", "-qm", "Second source revision")
    initialize_zip = ZipFile.__init__

    def fail_write(self, file, mode="r", *args, **kwargs):
        if mode == "w":
            raise OSError("injected snapshot staging failure")
        initialize_zip(self, file, mode, *args, **kwargs)

    monkeypatch.setattr(ZipFile, "__init__", fail_write)

    try:
        code = cli.main(["update", str(project), "--source-dir", str(approved_source)])
    except SystemExit as exc:
        code = exc.code
    assert code != 0
    assert [path.read_bytes() for path in paths] == before


def test_rapid_updates_preserve_each_prior_backup(project, approved_source, monkeypatch):
    class FixedClock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 28, 12, tzinfo=timezone.utc)

    monkeypatch.setattr(installer, "datetime", FixedClock)
    original = write(project, "AGENTS.md", "# User instructions\n").read_bytes()
    template = approved_source / "flows/agent-pipeline/templates/AGENTS.md"
    first = template.read_bytes()
    assert cli.main(["update", str(project), "--source-dir", str(approved_source)]) == 0
    template.write_bytes(first + b"\n# Next managed source\n")

    assert cli.main(["update", str(project), "--source-dir", str(approved_source)]) == 0

    copies = list((project / ".enki/backups").glob("*/AGENTS.md"))
    assert {copy.read_bytes() for copy in copies} == {original, first}
    assert len(copies) == 2
    assert all(copy.parent.name.startswith("20261228-120000-") for copy in copies)


def test_standalone_generator_has_read_only_freshness_check():
    standalone = REPO_ROOT / "scripts/sync_agent_flow.py"
    original = standalone.read_bytes()

    result = execute(REPO_ROOT, "-m enki.standalone", "--check")

    assert_success(result)
    assert standalone.read_bytes() == original
