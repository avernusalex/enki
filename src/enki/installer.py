"""Synchronize Enki flow sources and publish verified installations."""

from __future__ import annotations

import argparse
import ast
import filecmp
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from . import model_matrix, worktree_source
else:
    import model_matrix
    import worktree_source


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
RUNTIME_HELPERS = ("tasks.py", "memory.py", "outbox.py")
HELPER_DESTINATIONS = {
    "scripts/sync_agent_flow.py": "sync_agent_flow.py",
    "src/enki/boundaries.py": "boundary_guard.py",
    "src/enki/run_report.py": "run_report.py",
    **{f"src/enki/{name}": name for name in (*RUNTIME_HELPERS, *worktree_source.COORDINATOR_HELPERS)},
}
PENDING_INSTALL = Path(".enki/install.pending")
TASK_DIRECTORY = Path("docs/llm/tasks")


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
    exclude_path = target / run_git(["rev-parse", "--git-path", "info/exclude"], cwd=target)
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


class Backup:
    def __init__(self, target_root: Path, *, directory: Path | None = None):
        self.target_root = target_root
        self.parent = target_root / ".enki/backups"
        self.prefix = f"{datetime.now(timezone.utc):%Y%m%d-%H%M%S}-"
        self.directory = directory

    def copy(self, target, *, dry_run):
        relative = target.relative_to(self.target_root)
        if self.directory is None:
            if dry_run:
                print(f"backup  {relative} -> .enki/backups/{self.prefix}*/{relative}")
                return
            model_matrix.checked_file(self.target_root, Path(".enki/backups/.backup-check"))
            self.parent.mkdir(parents=True, exist_ok=True)
            self.directory = Path(tempfile.mkdtemp(prefix=self.prefix, dir=self.parent))
        backup_relative = (self.directory / relative).relative_to(self.target_root)
        destination = model_matrix.checked_file(self.target_root, backup_relative)
        if destination == target:
            raise ValueError(f"Backup path matches the original file: {destination}")
        print(f"backup  {relative} -> {backup_relative}")
        if dry_run:
            return
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(target, destination)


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
    backup: Backup | None = None,
    backup_root: Path | None = None,
    reference_root: Path,
    dry_run: bool,
    no_backup: bool,
    seed: bool = False,
    project_owned: bool = False,
    rendered: bytes | None = None,
) -> str:
    if (backup is None) == (backup_root is None):
        raise TypeError("sync_file requires exactly one of backup and backup_root")
    relative = destination.relative_to(target_root)

    def copy_source() -> None:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if rendered is None:
            shutil.copy2(source, destination)
        else:
            destination.write_bytes(rendered)
            if source.is_file():
                shutil.copystat(source, destination)

    if seed and project_owned:
        raise RuntimeError(
            f"template cannot be both seed and project-owned: {relative}"
        )
    if not destination.exists():
        print(f"create  {relative}")
        if not dry_run:
            copy_source()
        return "created"

    matches = (
        file_sha256(source) == file_sha256(destination)
        if rendered is None else destination.read_bytes() == rendered
    )
    if matches:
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
        if backup is None:
            backup = Backup(target_root, directory=backup_root)
        backup.copy(destination, dry_run=dry_run)
    if not dry_run:
        copy_source()
    return "updated"


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".enki-install-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def sync_helper(source, target, name, *, dry_run):
    relative = Path(".enki") / name
    destination = target / relative
    existed = destination.is_file()
    if existed and file_sha256(source) == file_sha256(destination) and stat.S_IMODE(destination.stat().st_mode) == 0o755:
        print(f"same    {relative}")
        return "same"
    print(("update  " if existed else "create  ") + str(relative))
    if not dry_run:
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        destination.chmod(0o755)
    return "updated" if existed else "created"


def source_identity(args, source_root, source_commit=None):
    return worktree_source.validated_identity({
        "source": "enki", "repo_url": args.repo_url, "ref": args.ref, "flow": args.flow,
        "commit": source_commit if source_commit is not None else git_commit(source_root),
    })


def require_compatible_installer(source_root):
    helper = model_matrix.checked_file(source_root, Path("src/enki/worktree_source.py"))
    if not helper.is_file():
        return
    try:
        tree = ast.parse(helper.read_bytes(), filename=str(helper))
    except SyntaxError as exc:
        raise ValueError(f"Invalid source compatibility declaration: {helper}") from exc
    constants = [
        node.value for node in tree.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "MIN_INSTALLER_GENERATION" for target in node.targets)
    ]
    if not constants:
        return
    if len(constants) != 1 or not isinstance(constants[0], ast.Constant):
        raise ValueError("Invalid installer generation in the selected Enki source.")
    required = constants[0].value
    if type(required) is not int or not 1 <= required <= worktree_source.READER_GENERATION:
        raise ValueError("Use the matching current installer from the selected Enki source.")


def coordinator_helpers(source_root: Path) -> tuple[str, ...]:
    sources = {
        relative
        for relative in worktree_source.COORDINATOR_SOURCE_FILES
        if model_matrix.checked_file(source_root, Path(relative)).is_file()
    }
    return worktree_source.COORDINATOR_HELPERS if worktree_source.has_coordinator_helpers(sources) else ()


def prepare_installation(args, source_root, target, source_commit=None, rendered=None):
    require_compatible_installer(source_root)
    identity = source_identity(args, source_root, source_commit)
    template_root = source_root / "flows" / identity["flow"] / "templates"
    if not (template_root / "AGENTS.md").is_file():
        raise ValueError(f"Unknown flow or missing templates: {template_root}")
    if rendered is None:
        rendered = model_matrix.render_source(source_root, args.flow)
    names = coordinator_helpers(source_root)
    for name in worktree_source.COORDINATOR_HELPERS:
        file = model_matrix.checked_file(target, Path(".enki") / name)
        if file.is_file() and name not in names:
            raise ValueError("The selected source would leave stale Coordinator helpers. Select a compatible Enki source.")
    helpers = {}
    for source_name, name in HELPER_DESTINATIONS.items():
        helper = model_matrix.checked_file(source_root, Path(source_name))
        if helper.is_file():
            helpers[name] = helper
        elif model_matrix.checked_file(target, Path(".enki") / name).is_file():
            raise ValueError(f"The selected source would leave a stale runtime helper: {name}")
    relatives = sorted({path.relative_to(template_root) for path in iter_template_files(template_root)} | rendered.keys())
    relatives = [path for path in relatives if not path.is_relative_to(TASK_DIRECTORY)]
    reference_root = target / ".enki/reference" / args.flow
    destinations = [*relatives, Path(".enki/flow.lock"), PENDING_INSTALL,
                    *(Path(".enki") / name for name in helpers),
                    reference_manifest_path(reference_root).relative_to(target),
                    *((reference_root / path).relative_to(target) for path in relatives if is_project_owned_template(path))]
    for relative in destinations:
        model_matrix.checked_file(target, relative)
    for relative in relatives:
        model_matrix.checked_file(template_root, relative)
    return identity, template_root, rendered, helpers, relatives, reference_root


def verify_installation(target, template_root, rendered, helpers, managed, archive):
    if archive is None:
        for relative in managed:
            expected = rendered[relative] if relative in rendered else (template_root / relative).read_bytes()
            if (target / relative).read_bytes() != expected:
                raise ValueError(f"Installed template differs from selected source: {relative}")
        for name, source in helpers.items():
            if file_sha256(source) != file_sha256(target / ".enki" / name):
                raise ValueError(f"Installed helper differs from selected source: {name}")
        return
    with ZipFile(archive) as saved:
        identity, _ = worktree_source.archive_manifest(saved)
        prefix = f"flows/{identity['flow']}/templates"
        for relative in managed:
            if (target / relative).read_bytes() != saved.read(f"{prefix}/{relative.as_posix()}"):
                raise ValueError(f"Installed template differs from staged archive: {relative}")
        for source_name, name in HELPER_DESTINATIONS.items():
            if name in helpers and (target / ".enki" / name).read_bytes() != saved.read(source_name):
                raise ValueError(f"Installed helper differs from staged archive: {name}")


def apply_installation(args, target, prepared, *, preserve_paths, archive=None, archive_destination=None):
    identity, template_root, rendered, helpers, relatives, reference_root = prepared
    lock_path = target / ".enki/flow.lock"
    pending = target / PENDING_INSTALL
    backup = Backup(target)
    previous = None
    if lock_path.is_file():
        try:
            previous = json.loads(lock_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    payload = {
        **identity,
        "coordinator_helpers": set(worktree_source.COORDINATOR_HELPERS) <= helpers.keys(),
        "managed_decisions": sorted(path.name for path in relatives if path.parent == Path("docs/llm/decisions")),
    }
    if isinstance(previous, dict) and all(previous.get(key) == value for key, value in payload.items()):
        payload = previous
        lock_status = "same"
    else:
        payload["installed_at"] = utc_timestamp()
        lock_status = "updated" if lock_path.exists() else "created"
    if not args.dry_run:
        write_json(pending, payload)
    update_local_git_exclude(target, local_exclude_patterns(template_root), dry_run=args.dry_run)
    counts = dict.fromkeys(("created", "updated", "same", "skipped", "referenced", "reference_same", "reference_pending"), 0)
    managed = []
    for relative in relatives:
        if relative in preserve_paths:
            print(f"skip    {relative} (tracked in worktree)")
            counts["skipped"] += 1
            continue
        status = sync_file(
            template_root / relative, target / relative,
            target_root=target, backup=backup, reference_root=reference_root,
            dry_run=args.dry_run, no_backup=args.no_backup, seed=is_seed_template(relative),
            project_owned=is_project_owned_template(relative), rendered=rendered.get(relative),
        )
        counts[status] += 1
        if status in {"created", "updated", "same"}:
            managed.append(relative)
    for name, source in helpers.items():
        counts[sync_helper(source, target, name, dry_run=args.dry_run)] += 1
    counts[lock_status] += 1
    label = {"created": "create", "updated": "update", "same": "same"}[lock_status]
    print(f"{label:8}.enki/flow.lock")
    if not args.dry_run:
        verify_installation(target, template_root, rendered, helpers, managed, archive)
        if archive is not None:
            os.replace(archive, archive_destination)
        write_json(lock_path, payload)
        if json.loads(lock_path.read_text(encoding="utf-8")) != payload:
            raise ValueError("The installed lock differs from the selected source.")
        pending.unlink()
    print(
        f"\n{'dry-run' if args.dry_run else 'done'}: {counts['created']} created, "
        f"{counts['updated']} updated, {counts['same']} unchanged, "
        f"{counts['skipped']} skipped, {counts['referenced']} referenced"
        f"{', ' + str(counts['reference_same']) + ' reference unchanged' if counts['reference_same'] else ''}"
        f"{', ' + str(counts['reference_pending']) + ' reference pending' if counts['reference_pending'] else ''}"
    )
    if counts["referenced"] or counts["reference_pending"]:
        print(
            "notice: pending project-owned template references exist under "
            f"{reference_root.relative_to(target)}; ask the user whether and how "
            "to merge them, then acknowledge the decision."
        )
    return 0


def install_from_source(args, source_root, target):
    try:
        if args.dry_run:
            prepared = prepare_installation(args, source_root, target)
            return apply_installation(args, target, prepared, preserve_paths=())
        git_dir = worktree_source.git_output(target, "rev-parse", "--absolute-git-dir")
        common_dir = Path(worktree_source.git_output(target, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        lock = model_matrix.checked_file(common_dir, Path("enki-install.sqlite3"))
        with closing(sqlite3.connect(lock, timeout=30)) as connection:
            connection.execute("BEGIN IMMEDIATE")
            prepared = prepare_installation(args, source_root, target)
            identity, _, rendered, _, _, _ = prepared
            archive_destination = model_matrix.checked_file(common_dir, Path(worktree_source.ARCHIVE_NAME))
            archive = None
            try:
                if Path(git_dir) == common_dir:
                    archive = worktree_source.stage_primary_archive(source_root, common_dir, identity, rendered)
                return apply_installation(args, target, prepared, preserve_paths=(), archive=archive,
                                          archive_destination=archive_destination)
            finally:
                if archive is not None:
                    archive.unlink(missing_ok=True)
    except (OSError, ValueError, sqlite3.Error) as exc:
        raise SystemExit(f"Unable to install Enki flow: {exc}") from None


def install_or_update(args):
    target = args.target.expanduser().resolve()
    ensure_repo(target)
    if args.source_dir:
        return install_from_source(args, args.source_dir.expanduser().resolve(), target)
    with tempfile.TemporaryDirectory(prefix="enki-sync-") as directory:
        source_root = clone_enki(args.repo_url, args.ref, Path(directory))
        return install_from_source(args, source_root, target)


def add_install_options(parser):
    parser.add_argument("--flow", default=DEFAULT_FLOW, help=f"Flow under flows/ (default: {DEFAULT_FLOW}).")
    parser.add_argument("--repo-url", default=ENKI_REPO_URL, help=f"Enki Git URL (default: {ENKI_REPO_URL}).")
    parser.add_argument("--ref", default=DEFAULT_REF, help=f"Git branch, tag or commit (default: {DEFAULT_REF}).")
    parser.add_argument("--source-dir", type=Path, help="Use an existing Enki checkout instead of cloning.")
    parser.add_argument("--dry-run", action="store_true", help="Print changes without writing files.")
    parser.add_argument("--no-backup", action="store_true", help="Overwrite files without saving backup copies.")


def standalone_main():
    parser = argparse.ArgumentParser(description="Install or update Enki-managed agent roles and pipeline docs.")
    parser.add_argument("target", type=Path, help="Target repository root.")
    add_install_options(parser)
    parser.add_argument("--list-references", action="store_true", help="List project-owned template references.")
    parser.add_argument("--ack-reference", action="append", type=Path, default=[], help="Acknowledge this template reference.")
    parser.add_argument("--ack-all-references", action="store_true", help="Acknowledge all pending template references.")
    args = parser.parse_args()
    target = args.target.expanduser().resolve()
    if args.list_references or args.ack_reference or args.ack_all_references:
        ensure_repo(target)
        if args.list_references:
            return list_references(target, args.flow)
        return acknowledge_references(target, args.flow, paths=args.ack_reference, acknowledge_all=args.ack_all_references)
    return install_or_update(args)
