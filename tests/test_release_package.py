"""Keep the Hatch source distribution bounded to release inputs."""

from fnmatch import fnmatchcase
from pathlib import PurePosixPath
import tomllib

from boundary_support import REPO_ROOT


def test_source_distribution_selects_release_inputs_and_excludes_workspace_state():
    with (REPO_ROOT / "pyproject.toml").open("rb") as stream:
        manifest = tomllib.load(stream)
    target = manifest["tool"]["hatch"]["build"]["targets"].get("sdist", {})
    includes = target.get("include", [])
    assert includes, "The source distribution needs an explicit allowlist to keep local files out"

    def selected(path):
        entry = PurePosixPath(path)
        candidates = (entry, *entry.parents)
        return any(
            fnmatchcase(candidate.as_posix(), pattern.strip("/"))
            for pattern in includes for candidate in candidates
        )

    release_inputs = (
        "src/enki/__init__.py",
        "src/enki/cli.py",
        "flows/agent-pipeline/templates/AGENTS.md",
        "flows/agent-pipeline/templates/docs/llm/pipeline.md",
        "scripts/sync_agent_flow.py",
        "README.md",
        "pyproject.toml",
    )
    workspace_files = (
        ".enki/runs/current/report.html",
        ".enki/project.sqlite3",
        "evals/shared-state-pilot/end-to-end/results/private.json",
    )
    missing = [path for path in release_inputs if not selected(path)]
    exposed = [path for path in workspace_files if selected(path)]
    assert not missing, f"The source distribution is missing release inputs: {missing}"
    assert not exposed, f"The source distribution allowlist exposes local workspace files: {exposed}"
