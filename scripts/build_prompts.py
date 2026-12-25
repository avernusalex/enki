#!/usr/bin/env python3
"""Build the native agent templates from the role and shared prompt sources."""
from __future__ import annotations

import argparse
import re
import stat
import sys
import tomllib
from pathlib import Path
from tempfile import NamedTemporaryFile

sys.dont_write_bytecode = True
from check_agent_parity import (
    ADAPTERS,
    DEFAULT_FLOW,
    REPO_ROOT,
    Invalid,
    registered_roles,
    validate_metadata,
    yaml_loader,
)


FLOW_DIR = REPO_ROOT / "flows" / DEFAULT_FLOW
PROMPT_NAME = r"[a-z][a-z0-9-]*"
INCLUDE = re.compile(r"\{\{include:(" + PROMPT_NAME + r")\}\}")
INCLUDE_START = re.compile(r"\{\{[ \t]*include\b")
FRONTMATTER = re.compile(r"^---[ \t]*(\r?\n)", re.MULTILINE)
CODEX_START = re.compile(r'^developer_instructions[ \t]*=[ \t]*"""\r?\n', re.MULTILINE)
CODEX_END = re.compile(r'\\[\s\S]|("{3,5})')
TOML_ESCAPES = {code: f"\\u{code:04x}" for code in (*range(32), 127) if code not in (9, 10)}
TOML_ESCAPES[ord("\\")] = "\\\\"


def safe_path(root: Path, relative: str, *, directory: bool = False) -> Path:
    path = root
    parts = Path(relative).parts
    for index, part in enumerate(parts):
        path /= part
        mode = path.lstat().st_mode
        is_directory = directory or index < len(parts) - 1
        valid = stat.S_ISDIR(mode) if is_directory else stat.S_ISREG(mode)
        if not valid:
            expected = "directory" if is_directory else "file"
            raise Invalid(f"{path}: expected a regular {expected} without symlinks")
    return path


def require_inventory(folder: Path, extension: str, roles: set[str]) -> None:
    expected = {f"{role}.{extension}" for role in roles}
    actual = {path.name for path in folder.glob(f"*.{extension}")}
    if actual != expected:
        raise Invalid(f"{folder}: missing {sorted(expected - actual)}, extra {sorted(actual - expected)}")


def shared_prompts(root: Path) -> dict[str, str]:
    folder = safe_path(root, "shared-prompts", directory=True)
    prompts = {}
    for file in sorted(folder.glob("*.md")):
        path = safe_path(root, f"shared-prompts/{file.name}")
        if not re.fullmatch(PROMPT_NAME, path.stem):
            raise Invalid(f"{path}: invalid shared prompt name")
        body = path.read_bytes().decode("utf-8")
        if INCLUDE_START.search(body):
            raise Invalid(f"{path}: nested includes are unsupported")
        prompts[path.stem] = body
    return prompts


def expand_prompt(path: Path, prompts: dict[str, str]) -> str:
    lines = []
    for number, line in enumerate(path.read_bytes().decode("utf-8").splitlines(keepends=True), 1):
        if INCLUDE_START.search(line) is None:
            lines.append(line)
            continue
        directive = line.rstrip("\r\n")
        match = INCLUDE.fullmatch(directive)
        if match is None:
            raise Invalid(f"{path}:{number}: expected a whole-line {{{{include:name}}}} directive")
        name = match[1]
        if name not in prompts:
            raise Invalid(f"{path}:{number}: missing shared prompt {name!r}")
        body = prompts[name]
        lines.append(body if body.endswith("\n") else body + line[len(directive):])
    return "".join(lines)


def render_markdown(text: str, body: str, yaml, loader, adapter: str, role: str) -> str:
    start = FRONTMATTER.match(text)
    end = FRONTMATTER.search(text, start.end()) if start else None
    if start is None or end is None:
        raise Invalid("expected YAML frontmatter")
    metadata = yaml.load(text[start.end():end.start()], Loader=loader)
    if not isinstance(metadata, dict) or not all(isinstance(key, str) for key in metadata):
        raise Invalid("YAML frontmatter must be a mapping with string field names")
    validate_metadata(metadata, adapter, role, body)
    return text[:end.end()] + end[1] + body


def render_codex(text: str, body: str, role: str) -> str:
    metadata = tomllib.loads(text)
    validate_metadata(metadata, "codex", role, body)
    openings = list(CODEX_START.finditer(text))
    if len(openings) != 1 or not isinstance(metadata.get("developer_instructions"), str):
        raise Invalid("expected one multiline developer_instructions string")
    start = openings[0]
    # An opener in an earlier multiline value or array would leave an incomplete prefix.
    if "developer_instructions" in tomllib.loads(text[:start.start()]):
        raise Invalid("expected developer_instructions in the native multiline frame")
    close = next((match for match in CODEX_END.finditer(text, start.end()) if match[1]), None)
    if close is None:
        raise Invalid("missing closing developer_instructions delimiter")

    encoded = body.translate(TOML_ESCAPES)
    encoded = re.sub(r'"{3,}|"+\Z', lambda match: r'\"' * len(match[0]), encoded)
    rendered = text[:start.end()] + encoded + text[close.end() - 3:]
    if tomllib.loads(rendered).get("developer_instructions") != body:
        raise Invalid("rendered developer_instructions does not match the source prompt")
    return rendered


def replace_adapter(path: Path, content: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temporary = Path(file.name)
    try:
        temporary.write_bytes(content)
        temporary.chmod(stat.S_IMODE(path.stat().st_mode))
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def build(flow: Path, *, write: bool, sync_roles: list[str] | None = None) -> int:
    try:
        if flow.is_symlink():
            raise Invalid(f"{flow}: flow directory must not be a symlink")
        safe_path(flow, "templates/docs/llm/agents.md")
        roles = registered_roles(flow / "templates")
        selected = roles if sync_roles is None else set(sync_roles)
        if selected - roles:
            raise Invalid(f"unregistered roles: {', '.join(sorted(selected - roles))}")

        role_dir = safe_path(flow, "roles", directory=True)
        require_inventory(role_dir, "md", roles)
        for directory, extension in ADAPTERS.values():
            folder = safe_path(flow, f"templates/{directory}/agents", directory=True)
            require_inventory(folder, extension, roles)

        prompts = shared_prompts(flow)
        yaml, loader = yaml_loader()
        changes = {}
        for role in sorted(roles):
            body = expand_prompt(safe_path(flow, f"roles/{role}.md"), prompts)
            for adapter, (directory, extension) in ADAPTERS.items():
                path = safe_path(flow, f"templates/{directory}/agents/{role}.{extension}")
                try:
                    original = path.read_bytes().decode("utf-8")
                    if adapter == "codex":
                        rendered = render_codex(original, body, role)
                    else:
                        rendered = render_markdown(original, body, yaml, loader, adapter, role)
                except (ValueError, yaml.YAMLError) as exc:
                    raise Invalid(f"{path}: {exc}") from exc
                if role in selected and rendered != original:
                    if sync_roles is not None and adapter == "claude":
                        raise Invalid(
                            f"{path}: Claude body differs from the canonical prompt. "
                            f"Move intended edits to roles/{role}.md or shared-prompts, "
                            "then run python -B scripts/build_prompts.py --write."
                        )
                    changes[path] = rendered.encode("utf-8")

        for path, content in changes.items():
            if write:
                replace_adapter(path, content)
            print(f"{'Updated' if write else 'Stale'} {path.relative_to(flow)}")
        return int(bool(changes) and not write)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Report stale templates without updating them.")
    mode.add_argument("--write", action="store_true", help="Regenerate stale templates.")
    parser.add_argument("--flow-dir", type=Path, default=FLOW_DIR, help="Override the agent-pipeline flow directory.")
    args = parser.parse_args()
    return build(args.flow_dir, write=args.write)


if __name__ == "__main__":
    sys.exit(main())
