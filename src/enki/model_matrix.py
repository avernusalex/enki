"""Render Enki's compute catalog and native adapter settings from the source matrix."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Iterable
from pathlib import Path


# BEGIN ENKI MODEL MATRIX RENDERER
MATRIX_NAME = "model-matrix.toml"
CATALOG = Path("docs/llm/model-profiles.toml")
ROLES = (
    "coordinator", "architect", "auditor", "developer", "developer-junior", "devops",
    "fixer", "iac-developer", "iac-test-writer", "planner", "reviewer", "test-writer",
    "test-writer-junior", "validator", "security-reviewer",
)
PROFILES = ("efficient", "balanced", "quality", "max")
RUNTIMES = ("codex", "claude", "opencode")
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
IDENTIFIER = r"[A-Za-z0-9][A-Za-z0-9._-]*"
MODEL_ID = re.compile(rf"{IDENTIFIER}(?:/{IDENTIFIER})*")
ALIAS = re.compile(r"[A-Za-z0-9_-]+")
PLAIN_YAML_MODEL = re.compile(r"[A-Za-z][A-Za-z0-9.]*[-_/].*")
CATALOG_HEADER = """# Generated from flows/agent-pipeline/model-matrix.toml. Do not edit by hand.
# Only model and effort vary; role grants do not.
# Coordinator profiles express requested session settings.
# Profile quality/cost descriptions are policy intentions, not benchmark results.
schema_version = 1
"""


def checked_file(root: Path, relative: Path) -> Path:
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Unsafe Enki model matrix path: {relative}")
    path = root / relative
    for parent in (root, *reversed(path.parents[:len(relative.parts) - 1])):
        if parent.is_symlink() or (parent.exists() and not parent.is_dir()):
            raise ValueError(f"Expected a regular directory: {parent}")
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Expected a regular Enki file: {path}")
    return path


def require_keys(table: object, expected: tuple[str, ...], identity: str) -> None:
    if not isinstance(table, dict):
        raise ValueError(f"{identity}: expected a TOML table")
    missing, extra = set(expected) - table.keys(), table.keys() - set(expected)
    if missing or extra:
        raise ValueError(f"{identity}: missing keys {sorted(missing)}, unexpected keys {sorted(extra)}")


def selection(value: object, models: dict[str, str], identity: str) -> tuple[str, str]:
    if not isinstance(value, str):
        raise ValueError(f"{identity}: expected an alias:effort binding")
    alias, _, effort = value.partition(":")
    if alias not in models:
        raise ValueError(f"{identity}: unknown model alias {alias!r}")
    if effort not in EFFORTS:
        raise ValueError(f"{identity}: invalid reasoning effort {effort!r}")
    return models[alias], effort


def read_matrix(path: Path) -> dict:
    import tomllib

    with path.open("rb") as stream:
        matrix = tomllib.load(stream)
    require_keys(matrix, ("schema_version", "models", "roles"), MATRIX_NAME)
    if type(matrix["schema_version"]) is not int or matrix["schema_version"] != 1:
        raise ValueError(f"{MATRIX_NAME}: unsupported schema_version")
    models = matrix["models"]
    if not isinstance(models, dict) or not models:
        raise ValueError(f"{MATRIX_NAME}: expected a nonempty models table")
    for alias, model in models.items():
        if not ALIAS.fullmatch(alias) or not isinstance(model, str) or not MODEL_ID.fullmatch(model):
            raise ValueError(f"{MATRIX_NAME}: invalid model alias or ID in models.{alias}")
    roles = matrix["roles"]
    require_keys(roles, ROLES, "roles")
    resolved = {}
    for role in ROLES:
        require_keys(roles[role], PROFILES, f"roles.{role}")
        resolved[role] = {}
        for profile in PROFILES:
            identity = f"roles.{role}.{profile}"
            bindings = roles[role][profile]
            required = RUNTIMES if isinstance(bindings, dict) and "opencode" in bindings else RUNTIMES[:2]
            require_keys(bindings, required, identity)
            codex = selection(bindings["codex"], models, f"{identity}.codex")
            claude = selection(bindings["claude"], models, f"{identity}.claude")
            opencode = (f"anthropic/{claude[0]}", claude[1])
            if "opencode" in bindings:
                opencode = selection(bindings["opencode"], models, f"{identity}.opencode")
            resolved[role][profile] = dict(zip(RUNTIMES, (codex, claude, opencode), strict=True))
    return resolved


def render_catalog(roles: dict) -> bytes:
    lines = [CATALOG_HEADER]
    for role, profiles in roles.items():
        for profile in ("default", *PROFILES):
            bindings = profiles["balanced" if profile == "default" else profile]
            for runtime, (model, effort) in bindings.items():
                lines.append(f'[roles.{role}.profiles.{profile}.{runtime}]\nmodel = "{model}"\neffort = "{effort}"\n')
    return "\n".join(lines).encode()


def render_adapter(path: Path, runtime: str, binding: tuple[str, str]) -> bytes:
    data = path.read_bytes()
    if runtime == "codex":
        marker = re.search(rb"^developer_instructions[ \t]*=", data, re.MULTILINE)
        if marker is None:
            raise ValueError(f"{path}: missing developer_instructions")
        start, end = 0, marker.start()
        effort_key, delimiter = b"model_reasoning_effort", b"="
    else:
        frontmatter = re.match(rb"\A---[ \t]*\r?\n(.*?)^---[ \t]*\r?$", data, re.MULTILINE | re.DOTALL)
        if frontmatter is None:
            raise ValueError(f"{path}: missing agent frontmatter")
        start, end = frontmatter.span(1)
        effort_key, delimiter = b"effort", b":"

    metadata = data[start:end]
    scalar = rb'''"(?:[^"\r\n\\]|\\[^\r\n])*"|'(?:[^'\r\n]|'')*'|[^ \t\r\n#]+'''
    for key, value in zip((b"model", effort_key), binding, strict=True):
        field = rb"^(" + key + rb"[ \t]*" + delimiter + rb"[ \t]*)(" + scalar + rb")(?=[ \t]*(?:#[^\r\n]*)?\r?$)"
        matches = list(re.finditer(field, metadata, re.MULTILINE))
        keys = re.findall(rb"^" + key + rb"[ \t]*" + delimiter, metadata, re.MULTILINE)
        if len(matches) != 1 or len(keys) != 1:
            raise ValueError(f"{path}: expected one {key.decode()} field in adapter metadata")
        first, last = matches[0].span(2)
        old = matches[0][2]
        quote = old[:1] if old[:1] in (b'"', b"'") else b""
        # YAML can interpret a bare model ID as a number, date, boolean or null.
        needs_quote = runtime == "codex" or (key == b"model" and not PLAIN_YAML_MODEL.fullmatch(value))
        if not quote and needs_quote:
            quote = b'"'
        metadata = metadata[:first] + quote + value.encode() + quote + metadata[last:]
    return data[:start] + metadata + data[end:]


def render(flow_root: Path, *, required: bool = False) -> dict[Path, bytes]:
    path = checked_file(flow_root, Path(MATRIX_NAME))
    if not required and not path.exists():
        return {}
    roles = read_matrix(path)
    outputs = {CATALOG: render_catalog(roles)}
    templates = flow_root / "templates"
    checked_file(flow_root, Path("templates") / CATALOG)
    for runtime in RUNTIMES:
        extension = ".toml" if runtime == "codex" else ".md"
        agents = Path(f".{runtime}/agents")
        expected = {agents / (role + extension) for role in ROLES if role != "coordinator"}
        for relative in expected:
            checked_file(templates, relative)
        actual = {path.relative_to(templates) for path in (templates / agents).glob(f"*{extension}")}
        if actual != expected:
            missing, extra = sorted(expected - actual), sorted(actual - expected)
            raise ValueError(f"{runtime} adapter coverage differs: missing {missing}, unexpected {extra}")
        for relative in sorted(expected):
            outputs[relative] = render_adapter(templates / relative, runtime, roles[relative.stem]["balanced"][runtime])
    return outputs


def render_source(source: Path, flow: str) -> dict[Path, bytes]:
    matrix = checked_file(source, Path("flows") / flow / MATRIX_NAME)
    if not matrix.exists():
        return {}
    return render(matrix.parent, required=True)


def validate_destinations(target: Path, paths: Iterable[Path], backup_root: Path | None) -> None:
    for relative in paths:
        checked_file(target, relative)
        if backup_root is not None:
            checked_file(target, (backup_root / relative).relative_to(target))
# END ENKI MODEL MATRIX RENDERER


def renderer_bounds(source: bytes) -> tuple[int, int]:
    begin = b"\n# BEGIN ENKI MODEL MATRIX RENDERER\n"
    end = b"\n# END ENKI MODEL MATRIX RENDERER\n"
    if source.count(begin) != 1 or source.count(end) != 1:
        raise ValueError("Expected one pair of standalone renderer markers")
    start = source.index(begin) + 1
    return start, source.index(end, start) + len(end)


def render_standalone(source: bytes, standalone: bytes) -> bytes:
    source_start, source_end = renderer_bounds(source)
    target_start, target_end = renderer_bounds(standalone)
    return standalone[:target_start] + source[source_start:source_end] + standalone[target_end:]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    operation = parser.add_mutually_exclusive_group(required=True)
    operation.add_argument("--check", action="store_true", help="Report stale generated files.")
    operation.add_argument("--write", action="store_true", help="Refresh generated files.")
    parser.add_argument("--flow-dir", type=Path, help="Render only the templates in the specified flow.")
    args = parser.parse_args()
    source = Path(__file__).resolve()
    root = source.parents[2]
    flow = args.flow_dir.expanduser() if args.flow_dir is not None else root / "flows/agent-pipeline"
    try:
        changed = {}
        for relative, content in render(flow, required=True).items():
            path = flow / "templates" / relative
            if not path.exists() or path.read_bytes() != content:
                changed[path] = content
        if args.flow_dir is None:
            standalone = checked_file(root, Path("scripts/sync_agent_flow.py"))
            current = standalone.read_bytes()
            generated = render_standalone(source.read_bytes(), current)
            if current != generated:
                changed[standalone] = generated
        for path, content in changed.items():
            if args.write:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            else:
                print(f"stale   {path}", file=sys.stderr)
        return int(args.check and bool(changed))
    except (OSError, ValueError) as error:
        print(f"Unable to render Enki model matrix: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
