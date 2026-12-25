"""Contract tests for building native agent prompts from shared sources."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FLOW = ROOT / "flows/agent-pipeline"
SCRIPT = ROOT / "scripts/build_prompts.py"
CODEX_BODY_START = b'developer_instructions = """\n'
OWNERSHIP_INCLUDE = "{{include:ownership}}"


@pytest.fixture
def prompt_flow(tmp_path: Path) -> Path:
    return shutil.copytree(FLOW, tmp_path / "prompt-flow")


def _build(mode: str, flow: Path | None = None) -> subprocess.CompletedProcess[str]:
    args = [sys.executable, "-B", str(SCRIPT), mode]
    if flow is not None:
        args.extend(("--flow-dir", str(flow)))
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True)


def _assert_success(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stdout + result.stderr


def _adapters(flow: Path) -> list[Path]:
    templates = flow / "templates"
    return sorted(
        [
            *templates.glob(".claude/agents/*.md"),
            *templates.glob(".opencode/agents/*.md"),
            *templates.glob(".codex/agents/*.toml"),
        ]
    )


def _header(path: Path) -> bytes:
    raw = path.read_bytes()
    if path.suffix == ".toml":
        head, separator, _ = raw.partition(CODEX_BODY_START)
        assert separator, f"{path} lacks its native developer_instructions header"
        return head + separator
    frontmatter = raw.split(b"\n---\n", 1)
    assert len(frontmatter) == 2, f"{path} lacks its native frontmatter"
    return frontmatter[0] + b"\n---\n"


def _make_stale(paths: list[Path]) -> None:
    for path in paths:
        marker = f"STALE generated {path.parent.parent.name}/{path.name}\n".encode()
        if path.suffix == ".toml":
            path.write_bytes(_header(path) + marker + b'"""\n')
        else:
            path.write_bytes(_header(path) + b"\n" + marker)
        # A fixed mtime makes a rewrite observable even when bytes are identical.
        os.utime(path, ns=(1_000_000_000, 1_000_000_000))


def _state(paths: list[Path]) -> dict[Path, tuple[bytes, int]]:
    return {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}


def _body(path: Path) -> str:
    if path.suffix == ".toml":
        return tomllib.loads(path.read_text(encoding="utf-8"))["developer_instructions"]
    return path.read_bytes()[len(_header(path)):].removeprefix(b"\n").decode("utf-8")


def test_prompt_check_default_flow_matches_checked_in_adapters() -> None:
    _assert_success(_build("--check"))


def test_prompt_check_stale_adapters_leaves_files_untouched(prompt_flow: Path) -> None:
    _assert_success(_build("--check", prompt_flow))
    paths = _adapters(prompt_flow)
    assert len(paths) == 42
    _make_stale(paths)
    before = _state(paths)

    result = _build("--check", prompt_flow)

    assert result.returncode != 0, "check accepted stale adapter bodies"
    assert _state(paths) == before, "check modified stale adapters"


def test_prompt_write_stale_adapters_restores_original_bytes(prompt_flow: Path) -> None:
    paths = _adapters(prompt_flow)
    assert len(paths) == 42
    original = {path: path.read_bytes() for path in paths}
    _make_stale(paths)

    _assert_success(_build("--write", prompt_flow))

    for path, expected in original.items():
        assert path.read_bytes() == expected, f"{path} differs from its original bytes"


def test_prompt_write_current_adapters_does_not_rewrite_files(prompt_flow: Path) -> None:
    _assert_success(_build("--write", prompt_flow))
    paths = _adapters(prompt_flow)
    for path in paths:
        os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    before = _state(paths)

    _assert_success(_build("--write", prompt_flow))

    assert _state(paths) == before, "an unchanged build rewrote adapter files"


def test_prompt_write_shared_edit_updates_only_referencing_roles(prompt_flow: Path) -> None:
    _assert_success(_build("--check", prompt_flow))
    paths = _adapters(prompt_flow)
    referencing_roles = {
        role.stem
        for role in (prompt_flow / "roles").glob("*.md")
        if OWNERSHIP_INCLUDE in role.read_text(encoding="utf-8").splitlines()
    }
    assert referencing_roles
    assert {path.stem for path in paths} - referencing_roles
    original = {path: path.read_bytes() for path in paths}
    headers = {path: _header(path) for path in paths}
    marker = "A revised ownership note for the test."
    block = prompt_flow / "shared-prompts/ownership.md"
    block.write_text(block.read_text(encoding="utf-8") + f"\n{marker}\n", encoding="utf-8")

    _assert_success(_build("--write", prompt_flow))

    for path in paths:
        if path.stem in referencing_roles:
            assert marker in _body(path), f"{path} did not receive the ownership edit"
            assert _header(path) == headers[path], f"{path} changed its native header"
        else:
            assert path.read_bytes() == original[path], f"{path} does not include ownership"


@pytest.mark.parametrize(
    ("directive", "extra_files"),
    [
        ("{{include:absent}}", {}),
        ("{{include:ownership}", {}),
        ("inline {{include:ownership}}", {}),
        ("{{include:../external}}", {"external.md": "Outside shared prompts.\n"}),
        ("{{include:nested}}", {"shared-prompts/nested.md": OWNERSHIP_INCLUDE + "\n"}),
    ],
    ids=["missing", "malformed", "inline", "traversal", "nested"],
)
def test_prompt_write_invalid_include_leaves_all_adapters_untouched(
    prompt_flow: Path, directive: str, extra_files: dict[str, str]
) -> None:
    _assert_success(_build("--check", prompt_flow))
    for path, content in extra_files.items():
        (prompt_flow / path).write_text(content, encoding="utf-8")
    (prompt_flow / "roles/validator.md").write_text(directive + "\n", encoding="utf-8")
    paths = _adapters(prompt_flow)
    _make_stale(paths)
    before = _state(paths)

    result = _build("--write", prompt_flow)

    assert result.returncode != 0, f"build accepted invalid include {directive}"
    assert _state(paths) == before, f"build partially wrote adapters for {directive}"


def test_prompt_write_toml_roundtrips_literal_quotes_and_backslashes(prompt_flow: Path) -> None:
    _assert_success(_build("--check", prompt_flow))
    body = 'Open "quoted.txt" under C:\\notes\\folder.\n'
    (prompt_flow / "roles/validator.md").write_text(body, encoding="utf-8")

    _assert_success(_build("--write", prompt_flow))

    for path in _adapters(prompt_flow):
        if path.stem == "validator":
            assert _body(path) == body, f"{path} altered a literal quote or backslash"
