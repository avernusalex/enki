"""Disposable template projects for the public agent-checker command."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

from boundary_support import REPO_ROOT


@pytest.fixture
def checker_project(tmp_path):
    root = tmp_path / "enki"
    templates = root / "flows/agent-pipeline/templates"
    shutil.copytree(REPO_ROOT / "flows/agent-pipeline/templates", templates)
    (root / "scripts").mkdir()
    shutil.copy2(REPO_ROOT / "scripts/check_agent_parity.py", root / "scripts/check_agent_parity.py")
    return root, templates


def run_checker(project, *arguments, without_site=False):
    root, _ = project
    flags = ["-B", "-S"] if without_site else ["-B"]
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    if without_site:
        environment.pop("PYTHONPATH", None)
    return subprocess.run(
        [sys.executable, *flags, str(root / "scripts/check_agent_parity.py"), *arguments],
        cwd=root, env=environment, text=True, capture_output=True, check=False,
    )


def change_field(path: Path, field: str, value: str | None):
    text = path.read_text()
    pattern = rf"^{re.escape(field)}:.*$"
    replacement = "" if value is None else f"{field}: {value}"
    changed, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE)
    assert count == 1, f"Fixture has no {field} field: {path}"
    path.write_text(changed)


def registry_rows(templates):
    path = templates / "docs/llm/agents.md"
    rows = path.read_text().splitlines()
    return path, rows


def outer_headings(body):
    headings = []
    fence = None
    for line in body.splitlines():
        marker = re.match(r"^\s*(`{3,}|~{3,})", line)
        if marker:
            token = marker.group(1)
            if fence is None:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = None
            continue
        if fence is None and line.startswith("## "):
            headings.append(line[3:])
    return headings


def assert_invalid(result, *diagnostic_terms):
    output = result.stdout + result.stderr
    assert result.returncode == 1, output
    assert "Traceback" not in output, output
    for term in diagnostic_terms:
        assert term.casefold() in output.casefold(), output
