"""Narrow disposable Git repository setup for boundary command tests."""
from pathlib import Path

import pytest

from boundary_support import GO_POLICY, git, write


@pytest.fixture
def boundary_repo(tmp_path: Path) -> Path:
    root = tmp_path / "project"
    root.mkdir()
    git(root, "init", "--quiet")
    write(root, "docs/llm/ownership.toml", GO_POLICY)
    write(root, "internal/httpapi/handler.go")
    write(root, "internal/httpapi/handler_test.go")
    write(root, "internal/testutil/fake_server.go")
    write(root, "cmd/ex-craft/main.go")
    write(root, "root_test.go")
    write(root, "go.mod", "module example.invalid/project\n")
    git(root, "add", ".")
    git(root, "commit", "--quiet", "-m", "Disposable test baseline")
    return root
