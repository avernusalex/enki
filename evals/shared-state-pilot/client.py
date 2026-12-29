"""Loopback HTTP client for the shared-state pilot. No credentials or external packages."""

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

URL = os.environ.get("ENKI_PILOT_URL", "http://127.0.0.1:17421")


class ServiceError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def rpc(operation, **fields):
    req = urllib.request.Request(
        f"{URL}/rpc/{operation}",
        json.dumps(fields).encode(),
        {"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            data = response.read()
    except urllib.error.HTTPError as error:
        with error:
            raise ServiceError(error.code, error.read().decode()) from error
    except (OSError, TimeoutError) as error:
        raise ServiceError(503, f"Shared state unreachable: {error}") from error
    return json.loads(data) if data else None


def git(repo, *args):
    return subprocess.check_output(
        ["git", "-C", str(repo), *args], text=True, stderr=subprocess.DEVNULL
    ).strip()


def context(project, task, repo):
    result = rpc("context", p=project, task_key=task)
    if not result:
        raise ServiceError(404, "Task not found")
    branch = git(repo, "branch", "--show-current")
    result["knowledge"] = rpc("recall", p=project, on_branch=branch)
    checkpoint = result["checkpoint"]
    if checkpoint:
        revision = checkpoint["revision"]
        try:
            git(repo, "cat-file", "-e", revision + "^{commit}")
            has_commit = True
        except subprocess.CalledProcessError:
            has_commit = False
        head = git(repo, "rev-parse", "HEAD")
        dirty = bool(git(repo, "status", "--porcelain"))
        if checkpoint["id"] == result["run"]["id"]:
            availability = "starting_revision_only_no_worktree_checkpoint"
        elif checkpoint["dirty"]:
            availability = "uncommitted_code_not_recoverable_from_server"
        elif not has_commit:
            availability = "commit_missing_in_this_clone"
        elif head != revision:
            availability = "commit_available_checkout_required"
        elif dirty:
            availability = "local_changes_require_verification"
        else:
            availability = "clean_matching_commit"
        result["local_code"] = {"status": availability, "branch": branch, "head": head}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("context").add_argument("task")
    commands.add_parser("recall").add_argument("--all-branches", action="store_true")
    write = commands.add_parser(
        "call", help="Send a named pilot operation with JSON fields"
    )
    write.add_argument(
        "operation",
        choices=(
            "add_task",
            "add_milestone",
            "claim",
            "checkpoint",
            "publish",
            "complete_task",
            "approve_adr",
        ),
    )
    write.add_argument("fields", help="JSON object, or '-' for stdin")
    args = parser.parse_args()
    try:
        if args.command == "context":
            value = context(args.project, args.task, args.repo)
        elif args.command == "recall":
            value = rpc(
                "recall",
                p=args.project,
                on_branch=git(args.repo, "branch", "--show-current"),
                include_other_branches=args.all_branches,
            )
        else:
            fields = (
                json.load(sys.stdin) if args.fields == "-" else json.loads(args.fields)
            )
            value = rpc(args.operation, p=args.project, **fields)
        print(json.dumps(value, ensure_ascii=False, indent=2))
    except (ServiceError, ValueError, OSError, subprocess.SubprocessError) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
