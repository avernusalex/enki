#!/usr/bin/env python3
"""Refresh the OpenCode and Codex templates for selected roles.

The canonical prompts live in roles/ and shared-prompts/. If a selected
Claude prompt differs from those sources, move any intended edits into the
sources and run scripts/build_prompts.py --write.
"""
from __future__ import annotations

import argparse
import sys

sys.dont_write_bytecode = True
from build_prompts import FLOW_DIR, build


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roles", nargs="+", help="Registered role names to refresh.")
    args = parser.parse_args()
    return build(FLOW_DIR, write=True, sync_roles=args.roles)


if __name__ == "__main__":
    sys.exit(main())
