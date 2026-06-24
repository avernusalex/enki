#!/usr/bin/env python3
"""Check that docs/llm/files.md lists exactly the files under docs/llm/**.

The file map in ``docs/llm/files.md`` is the canonical inventory of LLM
documentation files. It drifts silently when a file is added or removed without
updating the table. This guard fails when the table and the actual file set
disagree, the same drift class that motivated the map.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FLOW = "agent-pipeline"
ROW_PATH_RE = re.compile(r"^\|\s*`(docs/llm/[^`]+)`\s*\|", re.MULTILINE)


def mapped_paths(files_map: Path) -> set[str]:
    return set(ROW_PATH_RE.findall(files_map.read_text()))


def actual_paths(docs_llm: Path, root: Path) -> set[str]:
    return {
        path.relative_to(root).as_posix()
        for path in docs_llm.rglob("*")
        if path.is_file()
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Verify docs/llm/files.md matches the actual docs/llm/** file set."
    )
    parser.add_argument(
        "--flow",
        default=DEFAULT_FLOW,
        help=f"Flow name under flows/ (default: {DEFAULT_FLOW}).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    template_root = REPO_ROOT / "flows" / args.flow / "templates"
    docs_llm = template_root / "docs" / "llm"
    files_map = docs_llm / "files.md"
    if not files_map.exists():
        raise SystemExit(f"Missing file map: {files_map}")

    mapped = mapped_paths(files_map)
    actual = actual_paths(docs_llm, template_root)

    missing_from_map = sorted(actual - mapped)
    stale_in_map = sorted(mapped - actual)

    for path in missing_from_map:
        print(f"MISSING  {path} (file exists but no row in files.md)")
    for path in stale_in_map:
        print(f"STALE    {path} (row in files.md but file does not exist)")

    if missing_from_map or stale_in_map:
        print(
            f"\nfailed: {len(missing_from_map)} missing, "
            f"{len(stale_in_map)} stale"
        )
        return 1

    print(f"OK: files.md lists all {len(actual)} docs/llm files")
    return 0


if __name__ == "__main__":
    sys.exit(main())
