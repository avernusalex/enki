"""Persist and recover the Enki source selected by a primary installation."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path
from stat import S_IFMT, S_IFREG
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo


ARCHIVE_NAME = "enki-worktree-source.zip"
MANIFEST_NAME = "manifest.json"
READER_GENERATION = 2
MIN_INSTALLER_GENERATION = 2
COORDINATOR_HELPERS = ("runtime.py", "process_context.py")
COORDINATOR_SOURCE_FILES = frozenset(f"src/enki/{name}" for name in COORDINATOR_HELPERS)
BASE_RUNTIME_SOURCE_FILES = (
    "scripts/sync_agent_flow.py",
    "src/enki/boundaries.py",
    "src/enki/run_report.py",
    "src/enki/tasks.py",
    "src/enki/memory.py",
    "src/enki/outbox.py",
)
RUNTIME_SOURCE_FILES = (*BASE_RUNTIME_SOURCE_FILES, *sorted(COORDINATOR_SOURCE_FILES))
SOURCE_FILES = (*RUNTIME_SOURCE_FILES, "src/enki/worktree_source.py")
IDENTITY_FIELDS = ("source", "repo_url", "ref", "commit", "flow")


def git_output(root: Path, *args: str, allow_failure: bool = False) -> str | None:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if result.returncode:
        if allow_failure:
            return None
        raise ValueError(os.fsdecode(result.stderr).strip() or "Unable to read Git worktree metadata.")
    return os.fsdecode(result.stdout).removesuffix("\n")


def validated_identity(value: object) -> dict[str, str]:
    flow = value.get("flow") if isinstance(value, dict) else None
    flow_parts = flow.split("/") if isinstance(flow, str) else []
    if (
        not isinstance(value, dict)
        or not all(isinstance(value.get(key), str) and value[key] for key in IDENTITY_FIELDS)
        or value["source"] != "enki"
        or not re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", value["commit"])
        or not flow_parts
        or any(part in {"", ".", ".."} for part in flow_parts)
        or any(char in flow for char in ("\\", ":", "\0"))
        or any(ord(char) < 32 for char in flow)
    ):
        raise ValueError("Invalid Enki source identity.")
    return {key: value[key] for key in IDENTITY_FIELDS}


def valid_member(name: str, template_prefix: str) -> bool:
    return (
        not any(part in {"", ".", ".."} for part in name.split("/"))
        and not any(char in name for char in ("\\", ":", "\0"))
        and (name in SOURCE_FILES or name.startswith(template_prefix))
    )


def has_coordinator_helpers(names: set[str]) -> bool:
    present = COORDINATOR_SOURCE_FILES & names
    if present and present != COORDINATOR_SOURCE_FILES:
        raise ValueError("Enki source must contain both runtime.py and process_context.py together.")
    return bool(present)


def archive_manifest(archive):
    members = archive.infolist()
    names = {member.filename for member in members}
    if len(names) != len(members) or MANIFEST_NAME not in names:
        raise ValueError("Invalid Enki source archive manifest.")
    manifest = json.loads(archive.read(MANIFEST_NAME))
    if not isinstance(manifest, dict) or type(manifest.get("version")) is not int or manifest["version"] != 1:
        raise ValueError("Unsupported Enki source archive version.")
    has_helpers = has_coordinator_helpers(names)
    minimum = 2 if has_helpers else 1
    requirement = manifest.get("min_reader", minimum)
    if type(requirement) is not int or not minimum <= requirement <= READER_GENERATION:
        raise ValueError("Unsupported Enki source archive reader requirement. Upgrade the Enki CLI.")
    if manifest.get("coordinator_helpers", has_helpers) is not has_helpers:
        raise ValueError("Enki source archive has an inconsistent Coordinator helper inventory.")
    identity = validated_identity(manifest.get("identity"))
    template_prefix = f"flows/{identity['flow']}/templates/"
    if template_prefix + "AGENTS.md" not in names:
        raise ValueError("Enki source archive is missing the selected flow.")
    for member in members:
        name = member.filename
        if (member.orig_filename != name or member.is_dir() or S_IFMT(member.external_attr >> 16) not in {0, S_IFREG}
                or name != MANIFEST_NAME and not valid_member(name, template_prefix)):
            raise ValueError(f"Invalid Enki source archive path: {name!r}")
    for name in names:
        if any(parent.as_posix() in names for parent in Path(name).parents):
            raise ValueError(f"Conflicting Enki source archive path: {name!r}")
    return identity, names


def stage_primary_archive(source_root, common_dir, identity, rendered=None):
    source_root = source_root.resolve()
    identity = validated_identity(identity)
    templates = source_root / "flows" / identity["flow"] / "templates"
    template_prefix = templates.relative_to(source_root).as_posix() + "/"
    rendered_files = {templates / path: content for path, content in (rendered or {}).items()}
    files = {source_root / name for name in SOURCE_FILES if (source_root / name).is_file()}
    has_helpers = has_coordinator_helpers({path.relative_to(source_root).as_posix() for path in files})
    files.update(path for path in templates.rglob("*") if path.is_file())
    files.update(rendered_files)
    fd, temporary = tempfile.mkstemp(prefix=".enki-worktree-source-", dir=common_dir)
    scratch = Path(temporary)
    expected = {}
    try:
        with os.fdopen(fd, "wb") as stream:
            with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
                archive.writestr(ZipInfo(MANIFEST_NAME), json.dumps({
                    "version": 1,
                    "identity": identity,
                    "coordinator_helpers": has_helpers,
                    "min_reader": 2 if has_helpers else 1,
                }))
                for path in sorted(files):
                    name = path.relative_to(source_root).as_posix()
                    if not valid_member(name, template_prefix) or path.resolve() != path:
                        raise ValueError(f"Unsafe Enki source file: {path}")
                    data = rendered_files[path] if path in rendered_files else path.read_bytes()
                    mode = path.stat().st_mode if path.is_file() else 0o100644
                    member = ZipInfo(name)
                    member.external_attr = mode << 16
                    archive.writestr(member, data, compress_type=ZIP_DEFLATED)
                    expected[name] = hashlib.sha256(data).digest()
            stream.flush()
            os.fsync(stream.fileno())
        with ZipFile(scratch) as archive:
            saved_identity, names = archive_manifest(archive)
            if saved_identity != identity or names - {MANIFEST_NAME} != expected.keys():
                raise ValueError("Staged archive differs from the selected source.")
            for name, digest in expected.items():
                with archive.open(name) as contents:
                    if hashlib.file_digest(contents, "sha256").digest() != digest:
                        raise ValueError(f"Staged archive bytes differ: {name}")
        return scratch
    except BaseException:
        scratch.unlink(missing_ok=True)
        raise


def cache_primary_installation(
    source_root: Path, target: Path, *, rendered: dict[Path, bytes] | None = None
) -> None:
    git_dir = Path(git_output(target, "rev-parse", "--absolute-git-dir")).resolve()
    common_dir = Path(git_output(target, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
    if git_dir != common_dir:
        return
    identity = validated_identity(json.loads((target / ".enki/flow.lock").read_text(encoding="utf-8")))
    scratch = stage_primary_archive(source_root, common_dir, identity, rendered)
    try:
        os.replace(scratch, common_dir / ARCHIVE_NAME)
    finally:
        scratch.unlink(missing_ok=True)


def unpack_primary_installation(common_dir: Path, destination: Path) -> dict[str, str]:
    source = common_dir / ARCHIVE_NAME
    if not source.exists():
        raise ValueError("No saved Enki installation. Run enki update in the primary checkout first.")
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"Expected a regular Enki source archive: {source}")
    try:
        with ZipFile(source) as archive:
            identity, names = archive_manifest(archive)
            for name in sorted(names - {MANIFEST_NAME}):
                target = destination / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(name) as contents, target.open("xb") as stream:
                    shutil.copyfileobj(contents, stream)
                target.chmod((archive.getinfo(name).external_attr >> 16) & 0o777)
            return identity
    except (BadZipFile, OSError, RuntimeError, ValueError, zlib.error) as exc:
        raise ValueError(f"Cannot read saved Enki installation. Run enki update in the primary checkout. {exc}") from None
