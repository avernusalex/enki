"""Small real-repository helpers for the public boundary guard tests."""
from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

GO_POLICY = '''schema_version = 1
[[rules]]
category = "application_source"
include = ["cmd/**/*.go", "internal/**/*.go", "*.go"]
exclude = ["**/*_test.go", "internal/testutil/**"]
[[rules]]
category = "tests"
include = ["**/*_test.go", "integration/**", "e2e/**"]
exclude = ["internal/testutil/**"]
[[rules]]
category = "test_support"
include = ["internal/testutil/**"]
[[rules]]
category = "manifests_build"
include = ["go.mod", "go.sum"]
'''


def git(root: Path, *args: str) -> str:
    environment = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    result = subprocess.run(
        ["git", "-c", "user.name=Boundary tests", "-c", "user.email=boundary@example.invalid", *args],
        cwd=root, env=environment, text=True, capture_output=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout.strip()


def write(root: Path, path: str, content: str = "package example\n") -> Path:
    destination = root / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(content)
    return destination


def entry(path: str, category: str = "application_source", domain: str = "application") -> dict:
    return {"path": path, "category": category, "domain": domain}


def plan_file(directory: Path, *, role: str = "developer", chain: str = "code-only", allowed=()) -> Path:
    path = directory / "plan.json"
    path.write_text(json.dumps({"schema_version": 1, "role": role, "chain": chain, "allowed": list(allowed)}))
    return path


def invoke(*args: str) -> tuple[int, dict]:
    # Missing module/main is an intentional red against the ADR's new public API.
    module = importlib.import_module("enki.boundaries")
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = module.main(list(args))
    payload = json.loads(output.getvalue())
    assert isinstance(payload, dict), "Every guard command must emit one JSON object"
    return code, payload


def check(root: Path, plan: Path, path: str) -> tuple[int, dict]:
    return invoke("check", "--root", str(root), "--plan", str(plan), "--path", path)


def snapshot(root: Path, plan: Path, directory: Path) -> tuple[Path, str]:
    path = directory / "baseline.json"
    code, payload = invoke("snapshot", "--root", str(root), "--plan", str(plan), "--output", str(path))
    assert code == 0, payload
    assert path.is_file(), "Snapshot success must persist its baseline outside the delegated repository"
    return path, payload["snapshot_sha256"]


def audit(root: Path, plan: Path, baseline: Path, digest: str) -> tuple[int, dict]:
    return invoke("audit", "--root", str(root), "--plan", str(plan), "--snapshot", str(baseline), "--snapshot-sha256", digest)
