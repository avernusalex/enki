#!/usr/bin/env python3
"""Check that role prompt bodies are identical across supported tool formats."""

from __future__ import annotations

import argparse
import difflib
import sys
import tomllib
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FLOW = "agent-pipeline"


def markdown_body(path: Path) -> str:
    text = path.read_text()
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise ValueError(f"Missing YAML frontmatter in {path}")
    return parts[2].strip() + "\n"


def codex_body(path: Path) -> str:
    data = tomllib.loads(path.read_text())
    return data["developer_instructions"].strip() + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify Enki agent prompt parity across Claude, OpenCode, and Codex."
    )
    parser.add_argument(
        "--flow",
        default=DEFAULT_FLOW,
        help=f"Flow name under flows/ (default: {DEFAULT_FLOW}).",
    )
    parser.add_argument(
        "--diff",
        action="store_true",
        help="Print unified diffs for mismatched roles.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = REPO_ROOT / "flows" / args.flow / "templates"
    codex_agents = root / ".codex" / "agents"
    if not codex_agents.exists():
        raise SystemExit(f"Missing Codex agents directory: {codex_agents}")

    failed = []
    for codex_path in sorted(codex_agents.glob("*.toml")):
        role = codex_path.stem
        bodies = {
            "claude": markdown_body(root / ".claude" / "agents" / f"{role}.md"),
            "opencode": markdown_body(root / ".opencode" / "agents" / f"{role}.md"),
            "codex": codex_body(codex_path),
        }
        if len(set(bodies.values())) == 1:
            print(f"OK       {role}")
            continue

        failed.append(role)
        print(f"MISMATCH {role}")
        if args.diff:
            base = bodies["claude"].splitlines(keepends=True)
            for name in ("opencode", "codex"):
                if bodies[name] == bodies["claude"]:
                    continue
                print(
                    "".join(
                        difflib.unified_diff(
                            base,
                            bodies[name].splitlines(keepends=True),
                            fromfile=f"{role}:claude",
                            tofile=f"{role}:{name}",
                        )
                    ),
                    end="",
                )

    if failed:
        print(f"\nfailed: {', '.join(failed)}")
        return 1

    print("\nall role prompts are in parity")
    return 0


if __name__ == "__main__":
    sys.exit(main())
