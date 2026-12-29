"""System-level CLI for installing and updating Enki agent flows."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

if __package__:
    from . import installer, model_matrix, worktree_source
    from .installer import (DEFAULT_FLOW, DEFAULT_REF, ENKI_REPO_URL, RUNTIME_HELPERS,
                            acknowledge_references, coordinator_helpers, ensure_repo, install_or_update,
                            is_project_owned_template, is_seed_template,
                            list_references, sync_file)
    from .tasks import git_task_paths, safe_path
else:
    import installer
    import model_matrix
    from installer import (DEFAULT_FLOW, DEFAULT_REF, ENKI_REPO_URL, RUNTIME_HELPERS,
                           acknowledge_references, coordinator_helpers, ensure_repo, install_or_update,
                           is_project_owned_template, is_seed_template,
                           list_references, sync_file)
    import worktree_source
    from tasks import git_task_paths, safe_path


WORKTREE_CONTEXT = (
    "docs/llm/ownership.toml", "docs/llm/tech-debt.md", "docs/llm/audit",
    "docs/llm/ops", "docs/llm/decisions", "docs/llm/milestones",
)
WORKTREE_RUNTIME = ("sync_agent_flow.py", "boundary_guard.py", "run_report.py", *RUNTIME_HELPERS)
WORKTREE_FILES_MARKER = "enki-worktree-files.json"


def sync_from_source(args, source_root, target, *, worktree_primary=None, source_commit=None, rendered=None):
    prepared = installer.prepare_installation(args, source_root, target, source_commit, rendered)
    preserve_paths = frozenset()
    if worktree_primary is not None:
        preserve_paths = copy_worktree_context(worktree_primary, target, prepared[1])
    return installer.apply_installation(args, target, prepared, preserve_paths=preserve_paths)


def tracked_worktree_context(target: Path) -> frozenset[Path]:
    indexed = worktree_source.git_output(target, "ls-files", "-z", "--", *WORKTREE_CONTEXT)
    return frozenset(Path(name) for name in indexed.split("\0") if name)


def copy_worktree_context(primary: Path, target: Path, template_root: Path) -> frozenset[Path]:
    tracked = tracked_worktree_context(target)
    ignored = worktree_source.git_output(
        primary, "ls-files", "--others", "--ignored", "--exclude-standard", "-z", "--", *WORKTREE_CONTEXT,
    )
    for name in filter(None, ignored.split("\0")):
        relative = Path(name)
        if relative in tracked or (
            (template_root / relative).is_file()
            and not (is_seed_template(relative) or is_project_owned_template(relative))
        ):
            continue
        destination = safe_path(target / relative)
        if destination.exists():
            continue
        source = safe_path(primary / relative)
        if not source.is_file():
            raise ValueError(f"Expected a regular project context file: {source}")

        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, scratch = tempfile.mkstemp(prefix=".enki-context-", dir=destination.parent)
        os.close(fd)
        try:
            shutil.copy2(source, scratch)
            os.replace(scratch, destination)
        finally:
            Path(scratch).unlink(missing_ok=True)
        print(f"copy    {relative} (project context)")
    return tracked


def primary_worktree(target: Path) -> Path:
    listing = worktree_source.git_output(target, "worktree", "list", "--porcelain", "-z")
    first = listing.split("\0", 1)[0].removeprefix("worktree ")
    primary = Path(first)
    if not primary.is_absolute():
        raise ValueError("Unable to identify the primary Git worktree.")
    return primary.resolve()


def worktree_inventory(prepared):
    identity, template_root, rendered, helpers, relatives, _ = prepared
    hashes = {f".enki/{name}": installer.file_sha256(source) for name, source in helpers.items()}
    for relative in relatives:
        if not (is_seed_template(relative) or is_project_owned_template(relative)):
            hashes[relative.as_posix()] = (
                hashlib.sha256(rendered[relative]).hexdigest()
                if relative in rendered else installer.file_sha256(template_root / relative)
            )
    return {
        "files": sorted({f".enki/{name}" for name in helpers} | {path.as_posix() for path in relatives}),
        "source_identity": identity,
        "sha256": hashes,
    }


def valid_worktree_file_list(value: object) -> list[str] | None:
    if (not isinstance(value, dict) or set(value) - {"files", "source_identity", "sha256"}
            or not isinstance(value.get("files"), list)):
        return None
    files = value["files"]
    if not all(isinstance(name, str) and name for name in files) or len(files) != len(set(files)):
        return None
    for name in files:
        path = Path(name)
        if path.is_absolute() or "\\" in name or "\0" in name or any(part in {"", ".", ".."} for part in name.split("/")):
            return None
    if "sha256" in value:
        hashes = value["sha256"]
        managed = {name for name in files
                   if not (is_seed_template(Path(name)) or is_project_owned_template(Path(name)))}
        if (not isinstance(hashes, dict) or hashes.keys() != managed
                or not all(isinstance(digest, str) and re.fullmatch(r"[a-f0-9]{64}", digest)
                           for digest in hashes.values())):
            return None
    return files


def source_supports_worktree_marker(source_root: Path, marker_name: str) -> bool:
    try:
        tree = ast.parse((source_root / "src/enki/tasks.py").read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeError):
        return False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if any(isinstance(target, ast.Name) and target.id == "WORKTREE_MARKER" for target in node.targets):
            try:
                if ast.literal_eval(node.value) == marker_name:
                    return True
            except (ValueError, TypeError):
                continue
    return False


def worktree_source_requirements(target, files_marker):
    recorded = []
    required = set()
    inventory = {}
    helper_names = {f".enki/{name}" for name in worktree_source.COORDINATOR_HELPERS}
    required.update(name for name in helper_names if model_matrix.checked_file(target, Path(name)).is_file())
    for name in (Path(".enki/flow.lock"), installer.PENDING_INSTALL):
        path = model_matrix.checked_file(target, name)
        if path.is_file():
            payload = json.loads(path.read_text(encoding="utf-8"))
            recorded.append(worktree_source.validated_identity(payload))
            if payload.get("coordinator_helpers") is True:
                required.update(helper_names)
    if files_marker.is_file():
        inventory = json.loads(files_marker.read_text(encoding="utf-8"))
        files = valid_worktree_file_list(inventory)
        if files is None:
            raise ValueError("Invalid recorded worktree file inventory. Select an approved source explicitly.")
        required.update(helper_names.intersection(files))
        if "source_identity" in inventory:
            recorded.append(worktree_source.validated_identity(inventory["source_identity"]))
    return recorded, required, inventory


def require_implicit_source(target, files_marker, inventory, helpers):
    recorded, required, previous = worktree_source_requirements(target, files_marker)
    selected_helpers = {f".enki/{name}" for name in helpers}
    if (any(identity != inventory["source_identity"] for identity in recorded)
            or not required <= selected_helpers
            or "sha256" in previous and previous["sha256"] != inventory["sha256"]):
        raise ValueError("Saved Enki source differs from the linked checkout installation. Select an approved --source-dir.")


def verify_primary_cache(primary, source_root, selected):
    lock = safe_path(primary / ".enki/flow.lock")
    if not lock.is_file():
        # A previous-release archive can be the sole installation source for a new worktree.
        return
    installed = worktree_source.validated_identity(json.loads(lock.read_text(encoding="utf-8")))
    if selected != installed:
        raise ValueError("Primary Enki cache differs from its installation lock. Rerun its approved installer.")
    required = coordinator_helpers(source_root)
    for name in worktree_source.COORDINATOR_HELPERS:
        selected_helper = source_root / "src/enki" / name
        installed_helper = model_matrix.checked_file(primary, Path(".enki") / name)
        if ((name in required) != installed_helper.is_file()
                or name in required and installer.file_sha256(selected_helper) != installer.file_sha256(installed_helper)):
            raise ValueError("Primary Coordinator helpers differ from the cache. Complete the approved Enki update.")


def worktree_ready(target: Path, marker: Path, files_marker: Path, identity: dict[str, str]) -> bool:
    if not marker.is_file() or not files_marker.is_file() or safe_path(target / installer.PENDING_INSTALL).exists():
        return False
    try:
        if json.loads(marker.read_text(encoding="utf-8")) != identity:
            return False
        if not safe_path(target / ".enki/flow.lock").is_file():
            return False
        helpers = {f".enki/{name}" for name in worktree_source.COORDINATOR_HELPERS}
        recorded, required, inventory = worktree_source_requirements(target, files_marker)
        present_helpers = {name for name in helpers if safe_path(target / name).is_file()}
        if (required and present_helpers != helpers
                or any(previous != recorded[0] for previous in recorded)):
            return False
        if "sha256" not in inventory or "source_identity" not in inventory:
            return False
        hashes = inventory["sha256"]
        required_files = {"AGENTS.md", "CLAUDE.md", *(f".enki/{name}" for name in WORKTREE_RUNTIME)}
        if not (required_files | required) <= hashes.keys():
            return False
        tracked = tracked_worktree_context(target)
        for name in inventory["files"]:
            if Path(name) in tracked:
                continue
            path = safe_path(target / name)
            if not path.is_file() or name in hashes and installer.file_sha256(path) != hashes[name]:
                return False
    except (OSError, ValueError):
        return False
    return True


def prepare_worktree(args: argparse.Namespace) -> int:
    if __package__:
        from .memory import load_settings
        from .tasks import WORKTREE_MARKER, atomic_write, require_no_local_task_records
    else:
        from memory import load_settings
        from tasks import WORKTREE_MARKER, atomic_write, require_no_local_task_records

    target = args.target.expanduser().resolve()
    try:
        target = Path(worktree_source.git_output(target, "rev-parse", "--show-toplevel")).resolve()
        primary = args.primary.expanduser().resolve() if args.primary else primary_worktree(target)
        ensure_repo(primary)
        git_dir, common_dir = git_task_paths(target)
        if git_dir == common_dir or git_task_paths(primary) != (common_dir, common_dir):
            raise ValueError("Target must be a linked worktree of the primary checkout.")
        if load_settings(target)["mode"] == "local":
            require_no_local_task_records(target)
        marker = safe_path(git_dir / WORKTREE_MARKER)
        files_marker = safe_path(git_dir / WORKTREE_FILES_MARKER)
        safe_path(common_dir / "info" / "exclude")
        identity = {"primary": str(primary)}

        def install(source_root: Path, source_commit: str | None = None) -> None:
            template_prefix = f"flows/{args.flow}/templates/"
            helpers = coordinator_helpers(source_root)
            required = (
                *worktree_source.BASE_RUNTIME_SOURCE_FILES, template_prefix + "AGENTS.md", template_prefix + "CLAUDE.md",
            )
            missing = [path for path in required if not (source_root / path).is_file()]
            if missing:
                raise ValueError(f"Enki source lacks required files ({', '.join(missing)}). "
                                 "Update the primary checkout from a source with worktree support.")
            if not source_supports_worktree_marker(source_root, WORKTREE_MARKER):
                raise ValueError("Enki task helper does not support prepared worktree task records. "
                                 "Update the primary checkout from a source with worktree support.")
            prepared = installer.prepare_installation(args, source_root, target, source_commit)
            inventory = worktree_inventory(prepared)
            if args.source_dir is None:
                require_implicit_source(target, files_marker, inventory, helpers)
            preserve = copy_worktree_context(primary, target, prepared[1])
            installer.apply_installation(args, target, prepared, preserve_paths=preserve)
            atomic_write(files_marker, inventory)
            atomic_write(marker, identity)
            if not worktree_ready(target, marker, files_marker, identity):
                raise ValueError("Could not verify the installed worktree.")

        lock_path = safe_path(git_dir / "enki-worktree-prepare.sqlite3")
        with closing(sqlite3.connect(lock_path, timeout=30)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            if args.source_dir:
                install(args.source_dir.expanduser().resolve())
            elif not worktree_ready(target, marker, files_marker, identity):
                primary_lock = safe_path(common_dir / "enki-install.sqlite3")
                with closing(sqlite3.connect(primary_lock, timeout=30)) as primary_connection:
                    primary_connection.execute("BEGIN IMMEDIATE")
                    if safe_path(primary / installer.PENDING_INSTALL).exists():
                        raise ValueError("Primary Enki installation is incomplete. Rerun its approved installer.")
                    with tempfile.TemporaryDirectory(prefix="enki-worktree-source-") as temporary:
                        source_root = Path(temporary).resolve()
                        saved = worktree_source.unpack_primary_installation(common_dir, source_root)
                        verify_primary_cache(primary, source_root, saved)
                        args.flow, args.repo_url, args.ref = saved["flow"], saved["repo_url"], saved["ref"]
                        install(source_root, saved["commit"])
    except (ValueError, OSError, sqlite3.Error) as exc:
        raise SystemExit(f"Unable to prepare Enki worktree: {exc}") from None

    print(f"ready   {target}")
    return 0


def list_reference_command(args: argparse.Namespace) -> int:
    target = args.target.expanduser().resolve()
    ensure_repo(target)
    return list_references(target, args.flow)


def acknowledge_reference_command(args: argparse.Namespace) -> int:
    target = args.target.expanduser().resolve()
    ensure_repo(target)
    return acknowledge_references(
        target,
        args.flow,
        paths=args.paths,
        acknowledge_all=args.all,
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="enki",
        description="Install or update Enki-managed agent roles and pipeline docs.",
    )
    subparsers = parser.add_subparsers(dest="command")

    def add_sync_command(name: str, help_text: str) -> None:
        command = subparsers.add_parser(name, help=help_text)
        command.add_argument(
            "target",
            nargs="?",
            type=Path,
            default=Path("."),
            help="Target repository root (default: current directory).",
        )
        installer.add_install_options(command)
        command.set_defaults(func=install_or_update)

    add_sync_command("install", "Install Enki into a repository.")
    add_sync_command("update", "Update Enki-managed files in a repository.")

    worktree = subparsers.add_parser("worktree", help="Prepare a linked Git worktree for Enki.")
    worktree_commands = worktree.add_subparsers(dest="worktree_command")
    prepare = worktree_commands.add_parser("prepare", help="Install Enki and connect a linked worktree to project tasks.")
    prepare.add_argument("target", nargs="?", type=Path, default=Path("."), help="Linked worktree (default: current checkout).")
    prepare.add_argument("--from", type=Path, dest="primary", help="Override the detected primary checkout root.")
    prepare.add_argument("--source-dir", type=Path, help="Override the saved Enki installation with a local source.")
    prepare.set_defaults(
        func=prepare_worktree, dry_run=False, no_backup=False, flow=DEFAULT_FLOW,
        repo_url=ENKI_REPO_URL, ref=DEFAULT_REF,
    )

    references = subparsers.add_parser(
        "references",
        help="Inspect or acknowledge pending project-owned template references.",
    )
    reference_subparsers = references.add_subparsers(dest="reference_command")

    reference_list = reference_subparsers.add_parser(
        "list",
        help="List project-owned template references and statuses.",
    )
    reference_list.add_argument(
        "target",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Target repository root (default: current directory).",
    )
    reference_list.add_argument(
        "--flow",
        default=DEFAULT_FLOW,
        help=f"Flow name under flows/ (default: {DEFAULT_FLOW}).",
    )
    reference_list.set_defaults(func=list_reference_command)

    reference_ack = reference_subparsers.add_parser(
        "acknowledge",
        aliases=["ack"],
        help="Mark referenced project-owned templates as acknowledged.",
    )
    reference_ack.add_argument(
        "target",
        nargs="?",
        type=Path,
        default=Path("."),
        help="Target repository root (default: current directory).",
    )
    reference_ack.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Project-owned template paths to acknowledge.",
    )
    reference_ack.add_argument(
        "--flow",
        default=DEFAULT_FLOW,
        help=f"Flow name under flows/ (default: {DEFAULT_FLOW}).",
    )
    reference_ack.add_argument(
        "--all",
        action="store_true",
        help="Acknowledge all pending references.",
    )
    reference_ack.set_defaults(func=acknowledge_reference_command)
    if __package__:
        from .beads_orca import add_parser as add_beads_orca_parser
        from .memory import add_memory_parser
        from .project import add_project_parser
        from .telemetry import add_parser as add_telemetry_parser
    else:
        from beads_orca import add_parser as add_beads_orca_parser
        from memory import add_memory_parser
        from project import add_project_parser
        from telemetry import add_parser as add_telemetry_parser

    add_project_parser(subparsers)
    add_memory_parser(subparsers)
    add_beads_orca_parser(subparsers)
    add_telemetry_parser(subparsers)
    parser.set_defaults(func=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        checkout = worktree_source.git_output(Path.cwd(), "rev-parse", "--show-toplevel", allow_failure=True)
        if checkout:
            root = Path(checkout).resolve()
            git_dir, common_dir = git_task_paths(root)
            argv = ["worktree", "prepare", str(root)] if git_dir != common_dir else ["install", str(root)]
    if not argv or argv[0] not in {
        "install", "update", "references", "project", "memory", "worktree", "beads-orca", "telemetry", "-h", "--help",
    }:
        argv = ["install", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.func is None:
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
