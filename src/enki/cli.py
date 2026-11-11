"""System-level CLI for installing and updating Enki agent flows."""

from __future__ import annotations

import argparse
import filecmp
import hashlib
import json
import re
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
PROJECT_OWNED_TEMPLATE_DIRS = (Path("docs/llm/audit"), Path("docs/llm/ops"))
SEED_TEMPLATE_FILES = frozenset(
    {Path("docs/llm/STATE.md"), Path("docs/llm/tech-debt.md"), Path("docs/llm/ownership.toml")}
)
TEMPLATE_VERSION_RE = re.compile(r"^Template-Version:\s*(.+?)\s*$", re.MULTILINE)
REFERENCE_MANIFEST = ".manifest.json"
REFERENCE_ACKNOWLEDGED_STATUSES = {"acknowledged", "resolved"}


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


def is_project_owned_template(relative: Path) -> bool:
    return any(
        relative == owned_dir or relative.is_relative_to(owned_dir)
        for owned_dir in PROJECT_OWNED_TEMPLATE_DIRS
    )


def is_seed_template(relative: Path) -> bool:
    return relative in SEED_TEMPLATE_FILES


def template_version(path: Path) -> str | None:
    match = TEMPLATE_VERSION_RE.search(path.read_text())
    if match:
        return match.group(1)
    return None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def utc_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def reference_manifest_path(reference_root: Path) -> Path:
    return reference_root / REFERENCE_MANIFEST


def load_reference_manifest(reference_root: Path) -> dict:
    path = reference_manifest_path(reference_root)
    if not path.exists():
        return {"version": 1, "references": {}}
    try:
        manifest = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {"version": 1, "references": {}}
    if not isinstance(manifest, dict):
        return {"version": 1, "references": {}}
    references = manifest.get("references")
    if not isinstance(references, dict):
        manifest["references"] = {}
    manifest.setdefault("version", 1)
    return manifest


def save_reference_manifest(
    reference_root: Path,
    manifest: dict,
    *,
    dry_run: bool,
) -> None:
    if dry_run:
        return
    path = reference_manifest_path(reference_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")


def reference_display_path(reference_root: Path, relative: Path) -> Path:
    return (reference_root / relative).relative_to(reference_root.parents[2])


def reference_key(relative: Path) -> str:
    return relative.as_posix()


def normalize_reference_key(target: Path, flow: str, raw_path: Path) -> str:
    if raw_path.is_absolute():
        try:
            raw_path = raw_path.relative_to(target)
        except ValueError:
            pass
    raw = raw_path.as_posix()
    prefix = f".enki/reference/{flow}/"
    if raw.startswith(prefix):
        raw = raw[len(prefix) :]
    return raw


def set_reference_pending(
    *,
    source: Path,
    relative: Path,
    reference_root: Path,
    source_version: str | None,
    dry_run: bool,
    preserve_existing_pending_time: bool = True,
) -> bool:
    if dry_run:
        return False
    manifest = load_reference_manifest(reference_root)
    references = manifest.setdefault("references", {})
    key = reference_key(relative)
    sha256 = file_sha256(source)
    existing = references.get(key)
    if (
        preserve_existing_pending_time
        and isinstance(existing, dict)
        and existing.get("status") == "pending"
        and existing.get("sha256") == sha256
        and existing.get("template_version") == source_version
    ):
        return False
    references[key] = {
        "path": key,
        "reference_path": reference_display_path(reference_root, relative).as_posix(),
        "template_version": source_version,
        "sha256": sha256,
        "status": "pending",
        "updated_at": utc_timestamp(),
    }
    save_reference_manifest(reference_root, manifest, dry_run=dry_run)
    return True


def reference_is_acknowledged(
    *,
    source: Path,
    relative: Path,
    reference_root: Path,
    source_version: str | None,
) -> bool:
    manifest = load_reference_manifest(reference_root)
    entry = manifest.get("references", {}).get(reference_key(relative))
    if not isinstance(entry, dict):
        return False
    return (
        entry.get("status") in REFERENCE_ACKNOWLEDGED_STATUSES
        and entry.get("sha256") == file_sha256(source)
        and entry.get("template_version") == source_version
    )


def list_references(target: Path, flow: str) -> int:
    reference_root = target / ".enki" / "reference" / flow
    manifest = load_reference_manifest(reference_root)
    references = manifest.get("references", {})
    if not references:
        print(f"no references recorded under {reference_root.relative_to(target)}")
        return 0

    for key in sorted(references):
        entry = references[key]
        if not isinstance(entry, dict):
            continue
        status = entry.get("status", "unknown")
        version = entry.get("template_version") or "unknown"
        print(f"{status:12} {key} (template {version})")
    return 0


def acknowledge_references(
    target: Path,
    flow: str,
    *,
    paths: list[Path],
    acknowledge_all: bool,
) -> int:
    reference_root = target / ".enki" / "reference" / flow
    manifest = load_reference_manifest(reference_root)
    references = manifest.get("references", {})
    if not references:
        print(f"no references recorded under {reference_root.relative_to(target)}")
        return 0

    if acknowledge_all:
        keys = sorted(
            key
            for key, entry in references.items()
            if isinstance(entry, dict) and entry.get("status") == "pending"
        )
    else:
        keys = [normalize_reference_key(target, flow, path) for path in paths]

    if not keys:
        print("no pending references to acknowledge")
        return 0

    changed = False
    for key in keys:
        entry = references.get(key)
        if not isinstance(entry, dict):
            print(f"missing {key}")
            continue
        if entry.get("status") in REFERENCE_ACKNOWLEDGED_STATUSES:
            print(f"same    {key} (already acknowledged)")
            continue
        entry["status"] = "acknowledged"
        entry["acknowledged_at"] = utc_timestamp()
        print(f"ack     {key}")
        changed = True

    if changed:
        save_reference_manifest(reference_root, manifest, dry_run=False)
    return 0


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


def write_reference_template(
    source: Path,
    relative: Path,
    *,
    reference_root: Path,
    source_version: str | None,
    dry_run: bool,
) -> str:
    reference_path = reference_root / relative
    displayed_path = reference_display_path(reference_root, relative)
    if reference_path.exists() and filecmp.cmp(source, reference_path, shallow=False):
        if reference_is_acknowledged(
            source=source,
            relative=relative,
            reference_root=reference_root,
            source_version=source_version,
        ):
            print(f"same    {displayed_path} (reference)")
            return "reference_same"
        set_reference_pending(
            source=source,
            relative=relative,
            reference_root=reference_root,
            source_version=source_version,
            dry_run=dry_run,
        )
        print(f"pending {displayed_path} (reference)")
        return "reference_pending"

    print(f"reference {displayed_path}")
    if dry_run:
        return "referenced"
    reference_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, reference_path)
    set_reference_pending(
        source=source,
        relative=relative,
        reference_root=reference_root,
        source_version=source_version,
        dry_run=dry_run,
        preserve_existing_pending_time=False,
    )
    return "referenced"


def sync_file(
    source: Path,
    destination: Path,
    *,
    target_root: Path,
    backup_root: Path,
    reference_root: Path,
    dry_run: bool,
    no_backup: bool,
    seed: bool = False,
    project_owned: bool = False,
) -> str:
    relative = destination.relative_to(target_root)
    if seed and project_owned:
        raise RuntimeError(
            f"template cannot be both seed and project-owned: {relative}"
        )
    if not destination.exists():
        print(f"create  {relative}")
        if not dry_run:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        return "created"

    if filecmp.cmp(source, destination, shallow=False):
        print(f"same    {relative}")
        return "same"

    if seed:
        print(f"skip    {relative} (seed, preserved)")
        return "skipped"

    if project_owned:
        local_version = template_version(destination)
        source_version = template_version(source)
        if local_version != source_version:
            print(
                f"skip    {relative} "
                f"(project-owned, template {local_version or 'unknown'} -> "
                f"{source_version or 'unknown'})"
            )
            return write_reference_template(
                source,
                relative,
                reference_root=reference_root,
                source_version=source_version,
                dry_run=dry_run,
            )
        print(f"skip    {relative} (project-owned)")
        return "skipped"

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


def install_boundary_guard(source_root: Path, target: Path, *, dry_run: bool) -> str:
    source = source_root / "src" / "enki" / "boundaries.py"
    destination = target / ".enki" / "boundary_guard.py"
    if not source.exists():
        return "same"
    if destination.exists() and filecmp.cmp(source, destination, shallow=False):
        print("same    .enki/boundary_guard.py")
        return "same"
    existed = destination.exists()
    print(("update  " if existed else "create  ") + ".enki/boundary_guard.py")
    if not dry_run:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        destination.chmod(0o755)
    return "updated" if existed else "created"


def install_run_report(source_root: Path, target: Path, *, dry_run: bool) -> str:
    source = source_root / "src" / "enki" / "run_report.py"
    destination = target / ".enki" / "run_report.py"
    if not source.exists():
        return "same"
    if destination.exists() and filecmp.cmp(source, destination, shallow=False):
        print("same    .enki/run_report.py")
        return "same"
    existed = destination.exists()
    print(("update  " if existed else "create  ") + ".enki/run_report.py")
    if not dry_run:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        destination.chmod(0o755)
    return "updated" if existed else "created"


def install_tasks(source_root: Path, target: Path, *, dry_run: bool) -> str:
    source = source_root / "src" / "enki" / "tasks.py"
    destination = target / ".enki" / "tasks.py"
    if not source.exists():
        return "same"
    if destination.exists() and filecmp.cmp(source, destination, shallow=False):
        print("same    .enki/tasks.py")
        return "same"
    existed = destination.exists()
    print(("update  " if existed else "create  ") + ".enki/tasks.py")
    if not dry_run:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        destination.chmod(0o755)
    return "updated" if existed else "created"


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
    reference_root = target / ".enki" / "reference" / args.flow
    counts = {
        "created": 0,
        "updated": 0,
        "same": 0,
        "skipped": 0,
        "referenced": 0,
        "reference_same": 0,
        "reference_pending": 0,
    }

    for source in iter_template_files(template_root):
        relative = source.relative_to(template_root)
        if relative.is_relative_to(Path("docs/llm/tasks")):
            print(f"skip    {relative} (project task data)")
            counts["skipped"] += 1
            continue
        destination = target / relative
        status = sync_file(
            source,
            destination,
            target_root=target,
            backup_root=backup_root,
            reference_root=reference_root,
            dry_run=args.dry_run,
            no_backup=args.no_backup,
            seed=is_seed_template(relative),
            project_owned=is_project_owned_template(relative),
        )
        counts[status] += 1

    counts[install_updater(source_root, target, dry_run=args.dry_run)] += 1
    counts[install_boundary_guard(source_root, target, dry_run=args.dry_run)] += 1
    counts[install_run_report(source_root, target, dry_run=args.dry_run)] += 1
    counts[install_tasks(source_root, target, dry_run=args.dry_run)] += 1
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
    reference_same = (
        f", {counts['reference_same']} reference unchanged"
        if counts["reference_same"]
        else ""
    )
    reference_pending = (
        f", {counts['reference_pending']} reference pending"
        if counts["reference_pending"]
        else ""
    )
    print(
        f"\n{mode}: {counts['created']} created, "
        f"{counts['updated']} updated, {counts['same']} unchanged, "
        f"{counts['skipped']} skipped, {counts['referenced']} referenced"
        f"{reference_same}{reference_pending}"
    )
    if counts["referenced"] or counts["reference_pending"]:
        print(
            "notice: pending project-owned template references exist under "
            f"{reference_root.relative_to(target)}; ask the user whether and how "
            "to merge them, then acknowledge the decision."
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
        from .project import add_project_parser
    else:
        from project import add_project_parser

    add_project_parser(subparsers)
    parser.set_defaults(func=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] not in {"install", "update", "references", "project", "-h", "--help"}:
        argv = ["install", *argv]
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.func is None:
        parser.print_help()
        return 2
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
