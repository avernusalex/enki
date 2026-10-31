#!/usr/bin/env python3
"""Validate the registered agent inventory, adapter metadata and prompt parity."""
from __future__ import annotations

import argparse
import difflib
import re
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FLOW = "agent-pipeline"
ADAPTERS = {"claude": (".claude", "md"), "opencode": (".opencode", "md"), "codex": (".codex", "toml")}


class Invalid(ValueError):
    """An actionable agent-definition contract violation."""


def registered_roles(root: Path) -> set[str]:
    path = root / "docs/llm/agents.md"
    try:
        text = path.read_text()
    except (OSError, UnicodeError) as exc:
        raise Invalid(f"registry {path}: {exc}") from exc
    sections = re.split(r"^## Role registry\s*$", text, flags=re.MULTILINE)
    if len(sections) != 2:
        raise Invalid(f"registry {path}: expected one Role registry section")
    section = re.split(r"^## ", sections[1], maxsplit=1, flags=re.MULTILINE)[0]
    lines = section.strip().splitlines()
    expected_header = ["Role", "Level", "Chains", "System prompt files"]
    if not lines or cells(lines[0]) != expected_header:
        raise Invalid(f"registry {path}: missing Role registry table header")
    if len(lines) < 2 or len(cells(lines[1])) != 4 or not all(re.fullmatch(r":?-{3,}:?", item) for item in cells(lines[1])):
        raise Invalid(f"registry {path}: malformed table separator")
    roles: set[str] = set()
    labels: set[str] = set()
    coordinator = False
    for line in lines[2:]:
        if not line.strip():
            break
        row = cells(line)
        if len(row) != 4 or not all(row):
            raise Invalid(f"registry {path}: malformed role row: {line}")
        label = row[0]
        if label in labels:
            raise Invalid(f"registry {path}: duplicate role row {label}")
        labels.add(label)
        paths = re.findall(r"`([^`]+)`", row[3])
        if label == "Coordinator":
            if paths or row[3] != "— (not a subagent)":
                raise Invalid(f"registry {path}: Coordinator must be explicitly marked as not a subagent")
            coordinator = True
            continue
        if len(paths) != 3 or len(set(paths)) != 3:
            raise Invalid(f"registry {path}: {label} needs exactly one path per adapter")
        stems = []
        for directory, extension in ADAPTERS.values():
            matches = [re.fullmatch(re.escape(directory) + r"/agents/([a-z][a-z0-9-]*)\." + extension, item) for item in paths]
            found = [match.group(1) for match in matches if match]
            if len(found) != 1:
                raise Invalid(f"registry {path}: {label} needs exactly one {directory} agent path")
            stems.extend(found)
        if len(set(stems)) != 1:
            raise Invalid(f"registry {path}: {label} has inconsistent adapter role names")
        role = stems[0]
        if role in roles:
            raise Invalid(f"registry {path}: duplicate role/path {role}")
        roles.add(role)
    if not coordinator or not roles:
        raise Invalid(f"registry {path}: requires explicit Coordinator and a nonempty subagent inventory")
    return roles


def cells(line: str) -> list[str]:
    if not line.startswith("|") or not line.rstrip().endswith("|"):
        return []
    return [cell.strip() for cell in line.strip()[1:-1].split("|")]


def yaml_loader():
    try:
        import yaml
    except ImportError as exc:
        raise Invalid("Missing development dependency PyYAML. Run `uv sync --dev`, then `uv run --dev python scripts/check_agent_parity.py`.") from exc

    class UniqueSafeLoader(yaml.SafeLoader):
        def construct_mapping(self, node, deep=False):
            mapping = {}
            for key_node, value_node in node.value:
                key = self.construct_object(key_node, deep=deep)
                try:
                    duplicate = key in mapping
                except TypeError as exc:
                    raise yaml.constructor.ConstructorError(None, None, "metadata keys must be scalar values", key_node.start_mark) from exc
                if duplicate:
                    raise yaml.constructor.ConstructorError(None, None, f"duplicate metadata key {key!r}", key_node.start_mark)
                mapping[key] = self.construct_object(value_node, deep=deep)
            return mapping

    return yaml, UniqueSafeLoader


def markdown_parts(path: Path, yaml, loader) -> tuple[dict, str]:
    lines = path.read_text().splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        raise Invalid("missing opening YAML frontmatter delimiter")
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), None)
    if end is None:
        raise Invalid("missing closing YAML frontmatter delimiter")
    metadata = yaml.load("".join(lines[1:end]), Loader=loader)
    if not isinstance(metadata, dict) or not all(isinstance(key, str) for key in metadata):
        raise Invalid("YAML metadata must be a mapping with string field names")
    return metadata, "".join(lines[end + 1:]).strip() + "\n"


def require_string(metadata: dict, key: str) -> str:
    value = metadata.get(key)
    if not isinstance(value, str) or not value.strip():
        raise Invalid(f"{key}: expected a nonempty string")
    return value


def validate_metadata(metadata: dict, adapter: str, role: str, body: str) -> None:
    for key in ("description", "model", "model_reasoning_effort" if adapter == "codex" else "effort"):
        require_string(metadata, key)
    if adapter in {"claude", "codex"} and require_string(metadata, "name") != role:
        raise Invalid(f"name: must match filename role {role!r}")
    if not body.strip():
        raise Invalid("developer_instructions: empty prompt body" if adapter == "codex" else "empty prompt body")
    if adapter == "claude":
        tools = require_string(metadata, "tools").split(",")
        if not all(tool.strip() for tool in tools):
            raise Invalid("tools: expected nonempty comma-separated tool names")
    elif adapter == "opencode":
        if metadata.get("mode") != "subagent":
            raise Invalid("mode: expected subagent")
        for field, child, allowed in (("thinking", "type", {"adaptive"}), ("permission", "edit", {"allow", "deny"})):
            value = metadata.get(field)
            nested = value.get(child) if isinstance(value, dict) else None
            if not isinstance(nested, str) or nested not in allowed:
                raise Invalid(f"{field}.{child}: expected one of {', '.join(sorted(allowed))}")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--flow", default=DEFAULT_FLOW, help="Flow name under flows/ (default: agent-pipeline).")
    parser.add_argument("--diff", action="store_true", help="Print unified diffs for mismatched roles.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = REPO_ROOT / "flows" / args.flow / "templates"
    try:
        yaml, loader = yaml_loader()
        roles = registered_roles(root)
    except Invalid as exc:
        print(f"ERROR    {exc}")
        return 1
    failed = False
    for directory, extension in ADAPTERS.values():
        folder = root / directory / "agents"
        if not folder.is_dir():
            print(f"ERROR    {folder}: missing adapter directory")
            failed = True
            continue
        actual = {path.stem for path in folder.glob(f"*.{extension}")}
        for role in sorted(roles - actual):
            print(f"MISSING  {directory}/agents/{role}.{extension} (registered role)")
            failed = True
        for role in sorted(actual - roles):
            print(f"EXTRA    {directory}/agents/{role}.{extension} (not in registry)")
            failed = True
    for role in sorted(roles):
        bodies: dict[str, str] = {}
        descriptions: dict[str, str] = {}
        for adapter, (directory, extension) in ADAPTERS.items():
            path = root / directory / "agents" / f"{role}.{extension}"
            try:
                if adapter == "codex":
                    metadata = tomllib.loads(path.read_text())
                    body = require_string(metadata, "developer_instructions").strip() + "\n"
                else:
                    metadata, body = markdown_parts(path, yaml, loader)
                validate_metadata(metadata, adapter, role, body)
                bodies[adapter] = body
                descriptions[adapter] = metadata["description"]
            except (OSError, UnicodeError, ValueError, yaml.YAMLError) as exc:
                print(f"ERROR    {path}: {exc}")
                failed = True
        if len(bodies) != 3:
            continue
        if len(set(descriptions.values())) != 1:
            print(f"MISMATCH {role}: description differs across adapters")
            failed = True
        if len(set(bodies.values())) != 1:
            print(f"MISMATCH {role}: prompt body differs across adapters")
            failed = True
            if args.diff:
                for adapter in ("opencode", "codex"):
                    if bodies[adapter] != bodies["claude"]:
                        print("".join(difflib.unified_diff(bodies["claude"].splitlines(keepends=True), bodies[adapter].splitlines(keepends=True), fromfile=f"{role}:claude", tofile=f"{role}:{adapter}")), end="")
        elif len(set(descriptions.values())) == 1:
            print(f"OK       {role}")
    if failed:
        print("\nfailed: agent inventory, metadata or prompt parity violations")
        return 1
    print(f"\nall {len(roles)} registered role prompts and metadata are in parity")
    return 0


if __name__ == "__main__":
    sys.exit(main())
