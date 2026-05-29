"""System-level CLI for installing and updating Enki agent flows."""

from __future__ import annotations

import argparse
import filecmp
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path


ENKI_REPO_URL = "https://github.com/avernusalex/enki.git"
DEFAULT_REF = "main"
DEFAULT_FLOW = "agent-pipeline"
LOCAL_EXCLUDE_BEGIN = "# >>> enki managed files >>>"
LOCAL_EXCLUDE_END = "# <<< enki managed files <<<"


def run_git(args: list[str], *, cwd: Path | None = None) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise SystemExit(f"git {' '.join(args)} failed: {detail}")
    return result.stdout.strip()


def ensure_repo(target: Path) -> None:
    if not target.exists() or not target.is_dir():
        raise SystemExit(f"Target does not exist or is not a directory: {target}")
    if not (target / ".git").exists():
        raise SystemExit(f"Target does not look like a git repo: {target}")


def clone_enki(repo_url: str, ref: str, tmp_root: Path) -> Path:
    checkout = tmp_root / "enki"
    run_git(["clone", "--quiet", "--filter=blob:none", repo_url, str(checkout)])
    run_git(["checkout", "--quiet", ref], cwd=checkout)
    return checkout


def git_commit(checkout: Path) -> str:
    return run_git(["rev-parse", "HEAD"], cwd=checkout)


def iter_template_files(template_root: Path) -> list[Path]:
    return sorted(path for path in template_root.rglob("*") if path.is_file())


def local_exclude_patterns(template_root: Path) -> list[str]:
    pattern_set: set[str] = set()
    for path in iter_template_files(template_root):
        parts = path.relative_to(template_root).parts
        if parts[0].startswith("."):
            pattern_set.add(f"/{parts[0]}/")
        elif parts[0] == "docs" and len(parts) > 1:
            pattern_set.add(f"/{parts[0]}/{parts[1]}/")
        else:
            pattern_set.add(f"/{parts[0]}")
    patterns = sorted(pattern_set)
    patterns.append("/.enki/")
    return patterns


def update_local_git_exclude(target: Path, patterns: list[str], *, dry_run: bool) -> None:
    exclude_path = target / ".git" / "info" / "exclude"
    block = "\n".join([LOCAL_EXCLUDE_BEGIN, *patterns, LOCAL_EXCLUDE_END])

    if exclude_path.exists():
        content = exclude_path.read_text()
    else:
        content = ""

    if LOCAL_EXCLUDE_BEGIN in content and LOCAL_EXCLUDE_END in content:
        before, rest = content.split(LOCAL_EXCLUDE_BEGIN, 1)
        _, after = rest.split(LOCAL_EXCLUDE_END, 1)
        new_content = before.rstrip() + "\n" + block + after
    else:
        separator = "" if not content or content.endswith("\n") else "\n"
        new_content = content + separator + block + "\n"

    if new_content == content:
        print("same    .git/info/exclude")
        return

    print(("create  " if not exclude_path.exists() else "update  ") + ".git/info/exclude")
    if not dry_run:
        exclude_path.parent.mkdir(parents=True, exist_ok=True)
        exclude_path.write_text(new_content)


def backup_file(target_root: Path, target: Path, backup_root: Path, dry_run: bool) -> None:
    relative = target.relative_to(target_root)
    backup_path = backup_root / relative
    print(f"backup  {relative} -> {backup_path.relative_to(target_root)}")
    if dry_run:
        return
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target, backup_path)


def sync_file(
    source: Path,
    destination: Path,
    *,
    target_root: Path,
    backup_root: Path,
    dry_run: bool,
    no_backup: bool,
) -> str:
    relative = destination.relative_to(target_root)
    if not destination.exists():
        print(f"create  {relative}")
        if not dry_run:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        return "created"

    if filecmp.cmp(source, destination, shallow=False):
        print(f"same    {relative}")
        return "same"

    print(f"update  {relative}")
    if not no_backup:
        backup_file(target_root, destination, backup_root, dry_run)
    if not dry_run:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    return "updated"


def write_lock_file(
    target: Path,
    *,
    repo_url: str,
    ref: str,
    commit: str,
    flow: str,
    dry_run: bool,
) -> str:
    lock_path = target / ".enki" / "flow.lock"
    identity = {
        "source": "enki",
        "repo_url": repo_url,
        "ref": ref,
        "commit": commit,
        "flow": flow,
    }
    existed = lock_path.exists()
    if existed:
        try:
            current = json.loads(lock_path.read_text())
        except json.JSONDecodeError:
            current = {}
        if all(current.get(key) == value for key, value in identity.items()):
            print("same    .enki/flow.lock")
            return "same"

    payload = {
        **identity,
        "installed_at": datetime.now(timezone.utc).isoformat(),
    }
    content = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    print(("create  " if not existed else "update  ") + ".enki/flow.lock")
    if not dry_run:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock_path.write_text(content)
    return "updated" if existed else "created"


def install_updater(source_root: Path, target: Path, *, dry_run: bool) -> str:
    source = source_root / "scripts" / "sync_agent_flow.py"
    destination = target / ".enki" / "sync_agent_flow.py"
    if not source.exists():
        return "same"
    if destination.exists() and filecmp.cmp(source, destination, shallow=False):
        print("same    .enki/sync_agent_flow.py")
        return "same"
    print(("create  " if not destination.exists() else "update  ") + ".enki/sync_agent_flow.py")
    status = "created" if not destination.exists() else "updated"
    if not dry_run:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        destination.chmod(0o755)
    return status


def sync_from_source(args: argparse.Namespace, source_root: Path, target: Path) -> int:
    commit = git_commit(source_root)
    template_root = source_root / "flows" / args.flow / "templates"
    if not template_root.exists():
        raise SystemExit(f"Unknown flow or missing templates: {template_root}")

    update_local_git_exclude(
        target,
        local_exclude_patterns(template_root),
        dry_run=args.dry_run,
    )

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    backup_root = target / ".enki" / "backups" / timestamp
    counts = {"created": 0, "updated": 0, "same": 0}

    for source in iter_template_files(template_root):
        destination = target / source.relative_to(template_root)
        status = sync_file(
            source,
            destination,
            target_root=target,
            backup_root=backup_root,
            dry_run=args.dry_run,
            no_backup=args.no_backup,
        )
        counts[status] += 1

    counts[install_updater(source_root, target, dry_run=args.dry_run)] += 1
    counts[
        write_lock_file(
            target,
            repo_url=args.repo_url,
            ref=args.ref,
            commit=commit,
            flow=args.flow,
            dry_run=args.dry_run,
        )
    ] += 1

    mode = "dry-run" if args.dry_run else "done"
    print(
        f"\n{mode}: {counts['created']} created, "
        f"{counts['updated']} updated, {counts['same']} unchanged"
    )
    return 0


def install_or_update(args: argparse.Namespace) -> int:
    target = args.target.expanduser().resolve()
    ensure_repo(target)

    if args.source_dir:
        source_root = args.source_dir.expanduser().resolve()
        return sync_from_source(args, source_root, target)

    with tempfile.TemporaryDirectory(prefix="enki-sync-") as tmp:
        source_root = clone_enki(args.repo_url, args.ref, Path(tmp))
        return sync_from_source(args, source_root, target)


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
        command.add_argument(
            "--flow",
            default=DEFAULT_FLOW,
            help=f"Flow name under flows/ (default: {DEFAULT_FLOW}).",
        )
        command.add_argument(
            "--repo-url",
            default=ENKI_REPO_URL,
            help=f"Canonical Enki git URL (default: {ENKI_REPO_URL}).",
        )
        command.add_argument(
            "--ref",
            default=DEFAULT_REF,
            help=f"Git branch, tag, or commit to install from (default: {DEFAULT_REF}).",
        )
        command.add_argument(
            "--source-dir",
            type=Path,
            help="Use an existing Enki checkout instead of cloning.",
        )
        command.add_argument(
            "--dry-run",
            action="store_true",
            help="Print planned changes without writing files.",
        )
        command.add_argument(
            "--no-backup",
            action="store_true",
            help="Overwrite changed files without saving .enki/backups copies.",
        )
        command.set_defaults(func=install_or_update)

    add_sync_command("install", "Install Enki into a repository.")
    add_sync_command("update", "Update Enki-managed files in a repository.")
    parser.set_defaults(func=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in {"install", "update", "-h", "--help"}:
        argv = ["install", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
