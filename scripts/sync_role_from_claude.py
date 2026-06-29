#!/usr/bin/env python3
"""Regenerate `.opencode/agents/<role>.md` and `.codex/agents/<role>.toml` body
from `.claude/agents/<role>.md`.

The body system prompt is the parity-critical part (see
`check_agent_parity.py`). Frontmatter / TOML key-value config above
`developer_instructions` is preserved as-is — it is tool-specific and
differs by design.

Usage:
    python3 scripts/sync_role_from_claude.py <role> [<role> ...]
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = REPO_ROOT / "flows" / "agent-pipeline" / "templates"


def claude_body(role: str) -> str:
    path = TEMPLATES / ".claude" / "agents" / f"{role}.md"
    text = path.read_text()
    parts = text.split("---", 2)
    if len(parts) != 3:
        raise SystemExit(f"{path}: missing YAML frontmatter")
    body = parts[2].strip() + "\n"
    if '"""' in body:
        raise SystemExit(
            f"{role}: body contains triple-double-quote — would break TOML"
        )
    if "\\" in body:
        bad = [
            (i, line)
            for i, line in enumerate(body.splitlines(), 1)
            if "\\" in line
        ]
        raise SystemExit(
            f"{role}: backslashes in body would need TOML escaping. "
            f"Either remove the markdown escape or rewrite as inline code. "
            f"First offenders: {bad[:3]}"
        )
    return body


def write_opencode(role: str, body: str) -> None:
    path = TEMPLATES / ".opencode" / "agents" / f"{role}.md"
    text = path.read_text()
    parts = text.split("---", 2)
    if len(parts) != 3:
        raise SystemExit(f"{path}: missing YAML frontmatter")
    path.write_text(f"---{parts[1]}---\n\n{body}")


def write_codex(role: str, body: str) -> None:
    path = TEMPLATES / ".codex" / "agents" / f"{role}.toml"
    text = path.read_text()
    match = re.search(
        r'^developer_instructions\s*=\s*"""\n',
        text,
        flags=re.MULTILINE,
    )
    if match is None:
        raise SystemExit(
            f"{path}: developer_instructions multiline block not found"
        )
    head = text[: match.end()]
    path.write_text(f'{head}{body}"""\n')


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roles", nargs="+", help="Role names to sync.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    for role in args.roles:
        body = claude_body(role)
        write_opencode(role, body)
        write_codex(role, body)
        print(f"synced {role}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
