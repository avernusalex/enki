"""Select repository memory and share knowledge through the PostgREST store."""

from __future__ import annotations

import argparse
import hashlib
import http.client
import ipaddress
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlencode, urlsplit
from urllib.request import Request, urlopen
from uuid import NAMESPACE_URL, uuid4, uuid5

if not __package__ and getattr(sys.flags, "safe_path", False):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

GIT_KEY = "enki.memory"
GLOBAL_SERVER_KEY = "enki.memoryurl"
LOCAL = {"mode": "local"}
DEFAULT_REMOTE_PORTS = {"http": 80, "https": 443, "ssh": 22, "git": 9418}
FORGE_HOSTS = {"github.com", "gitlab.com"}
SHIPPED_DECISIONS = {
    "0001-semantic-agent-boundaries.md",
    "0002-command-run-reporting.md",
    "0003-task-records.md",
    "0007-coordinator.md",
}
AUDIT_EVIDENCE = re.compile(
    r"\[(?:verified|user|assumption)(?:\]|:[^\]]*\])", re.IGNORECASE
)
SCP_REMOTE = re.compile(
    r"(?P<authority>(?:[^:/@\[\]]+@)?(?:\[[^\]]+\]|[^:/@]+)):(?P<path>[^:].*)"
)


class MemoryHTTPError(ValueError):
    def __init__(self, operation: str, status: int, detail: str = ""):
        super().__init__(
            f"External memory {operation} failed with HTTP {status}." + detail
        )
        self.status = status


class MemoryUnavailable(ValueError):
    pass


def add_operations(parser: argparse.ArgumentParser) -> None:
    operations = parser.add_subparsers(dest="memory_command", required=True)
    server = operations.add_parser(
        "server", help="Configure the shared memory server for this user."
    )
    server.set_defaults(func=run_command)
    server_actions = server.add_subparsers(dest="server_action", required=True)
    server_actions.add_parser("set", help="Set the default server URL.").add_argument(
        "url"
    )
    server_actions.add_parser("show", help="Show the default server URL.")
    server_actions.add_parser("unset", help="Remove the default server URL.")
    use = operations.add_parser(
        "use", help="Persist the memory mode in this Git clone."
    )
    use.add_argument("mode", choices=("local", "external"))
    use.add_argument("--url", help="Override the default memory URL for this clone.")
    use.add_argument(
        "--project", help="Existing project ID to use instead of deriving it from Git."
    )
    use.add_argument(
        "--remote", help="Git remote used to derive the project ID (default: origin)."
    )
    status = operations.add_parser(
        "status", help="Show the selected mode and connection settings."
    )
    recall = operations.add_parser(
        "recall", help="Read the current records from shared memory."
    )
    recall.add_argument(
        "--all-branches",
        action="store_true",
        help="Include records from other branches.",
    )
    projects = operations.add_parser(
        "projects", help="List projects on the memory server."
    )
    projects.add_argument("--query", default="")
    projects.add_argument("--limit", type=int, default=25)
    profile = operations.add_parser("profile", help="Read a scoped project profile.")
    profile.add_argument("selector", metavar="PROJECT", nargs="?")
    profile.add_argument(
        "--level", choices=("work", "integration", "reference"), default="auto"
    )
    profile.add_argument("--version", dest="release")
    profile.add_argument("--limit", type=int, default=8)
    publication = operations.add_parser(
        "profile-publish", help="Publish a profile from a file."
    )
    publication.add_argument("kind", choices=("reference", "integration"))
    publication.add_argument("--name")
    publication.add_argument("--version", dest="release")
    publication.add_argument("--file", required=True, type=Path)
    publication.add_argument("--expected", type=int, default=0)
    dependency = operations.add_parser(
        "dependency", help="Pin a dependency to an exact release."
    )
    dependency.add_argument("name")
    dependency.add_argument("--project", required=True)
    dependency.add_argument("--version", dest="release", required=True)
    dependency.add_argument("--source", type=Path)
    dependency.add_argument("--expected", type=int, default=0)
    context = operations.add_parser(
        "context", help="Read a shared task, milestone and latest checkpoint."
    )
    context.add_argument("task")
    export = operations.add_parser(
        "export", help="Upload local repository knowledge to shared memory."
    )
    export.add_argument(
        "--dry-run",
        action="store_true",
        help="List selected knowledge without connecting to the server.",
    )
    export.add_argument(
        "--file",
        type=Path,
        action="append",
        default=[],
        help="Select a repository-relative Markdown document. Repeat to select more.",
    )
    export.add_argument(
        "--coordinator",
        type=Path,
        help="Also read this Enki coordinator's SQLite claims for the selected checkout.",
    )
    complete = operations.add_parser(
        "complete",
        help="Publish results and complete a shared task from a published Git revision.",
    )
    complete.add_argument(
        "request", type=Path, help="JSON file describing the run and its results."
    )
    complete.add_argument(
        "--published-ref",
        required=True,
        help="Published branch ref, such as refs/heads/my-branch.",
    )
    complete.add_argument(
        "--remote",
        default="origin",
        help="Git remote that carries the evidence branch.",
    )
    approve = operations.add_parser(
        "approve-adr", help="Record an explicit decision on a shared ADR."
    )
    approve.add_argument("key")
    approve.add_argument(
        "--expected", required=True, type=int, help="Current version of the ADR."
    )
    approve.add_argument(
        "--decision", choices=("accepted", "superseded"), default="accepted"
    )
    approve.add_argument(
        "--approval-ref",
        required=True,
        help="Reference to the approval or retirement decision.",
    )
    approve.add_argument("--approver", required=True, help="Recorded approver.")
    flush = operations.add_parser(
        "flush", help="Send queued writes to the shared server."
    )
    flush.add_argument(
        "--watch", action="store_true", help="Keep retrying until the queue drains."
    )
    flush.add_argument(
        "--url", help="Retry writes queued for a previously selected server."
    )
    flush.add_argument(
        "--project", help="Retry writes queued for a previously selected project."
    )
    put = operations.add_parser(
        "put", help="Save shared state or knowledge from a file."
    )
    put.add_argument(
        "kind", choices=("milestone", "state", "adr", "experiment", "finding")
    )
    put.add_argument("key")
    put.add_argument("--file", required=True, type=Path)
    put.add_argument("--expected", type=int, default=0)
    put.add_argument("--scope", choices=("project", "branch"), default="project")
    put.add_argument("--disposition")
    records = operations.add_parser(
        "records", help="Read shared milestones or checkpoints."
    )
    records.add_argument("kind", choices=("milestone", "state", "claim", "archive"))
    records.add_argument("--key")
    transfer = operations.add_parser(
        "import", help="Import local tasks, milestones and project knowledge."
    )
    transfer.add_argument("--dry-run", action="store_true")
    transfer.add_argument("--coordinator", type=Path)
    inspect_queue = operations.add_parser(
        "queue", help="Inspect retained shared-memory writes."
    )
    discard = operations.add_parser(
        "discard", help="Keep the server version after a rejected write."
    )
    discard.add_argument("operation")
    for operation in (
        use,
        status,
        recall,
        projects,
        profile,
        publication,
        dependency,
        context,
        export,
        complete,
        approve,
        flush,
        put,
        records,
        transfer,
        inspect_queue,
        discard,
    ):
        operation.add_argument(
            "--root", type=Path, default=Path("."), help="Path inside the Git clone."
        )
        operation.set_defaults(func=run_command)


def add_memory_parser(subparsers: argparse._SubParsersAction) -> None:
    add_operations(
        subparsers.add_parser("memory", help="Select and access repository memory.")
    )


def git(root: Path, *args: str, allow_missing: bool = False) -> str | None:
    result = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=False
    )
    if allow_missing and result.returncode == 1 and not result.stderr:
        return None
    if result.returncode:
        raise ValueError(
            result.stderr.strip() or "Unable to access the Git repository."
        )
    return result.stdout.removesuffix("\n")


def normalize_server_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        valid = parts.scheme in {"http", "https"} and parts.hostname and parts.port != 0
    except ValueError:
        valid = False
    if (
        not valid
        or parts.username is not None
        or any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url)
        or any(char in url for char in ("?", "#", "\\"))
    ):
        raise ValueError(
            "Use an HTTP(S) URL with a host and without credentials, query or fragment."
        )
    return url.rstrip("/")


def external_settings(url: str, project: str) -> dict[str, str]:
    if not isinstance(url, str) or not isinstance(project, str):
        raise TypeError("External memory requires a server URL and project ID.")
    if not project.strip():
        raise ValueError("Project ID cannot be blank.")
    return {"mode": "external", "url": normalize_server_url(url), "project": project}


def global_server_url(root: Path) -> str | None:
    url = git(
        root, "config", "--global", "--get", GLOBAL_SERVER_KEY, allow_missing=True
    )
    return normalize_server_url(url) if url else None


def require_server_url(root: Path) -> str:
    url = global_server_url(root)
    if url is None:
        raise ValueError(
            "Set a default with enki memory server set URL or use --url for this clone."
        )
    return url


def configure_server(args: argparse.Namespace) -> dict[str, str | None]:
    root = Path(".")
    if args.server_action == "set":
        url = normalize_server_url(args.url)
        git(root, "config", "--global", "--replace-all", GLOBAL_SERVER_KEY, url)
        return {"url": url}
    if args.server_action == "unset":
        # Git reads both global files but writes one. A blank masks a lower URL.
        git(root, "config", "--global", "--replace-all", GLOBAL_SERVER_KEY, "")
    return {"url": global_server_url(root)}


def decode_ssh_value(value: str) -> str:
    decoded = unquote(value, errors="strict")
    if "\0" in decoded:
        raise ValueError("Invalid escape in SSH remote URL.")
    return decoded


def remote_identity(url: str) -> tuple[str, str, int | None, str | None, str]:
    if any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in url) or any(
        char in url for char in ("?", "#", "\\")
    ):
        raise ValueError("Invalid Git remote URL.")

    ssh_user = None
    is_url = "://" in url
    if is_url:
        parts = urlsplit(url)
        path = parts.path
    else:
        scp = SCP_REMOTE.fullmatch(url)
        if scp is None or re.match(r"^[A-Za-z]:/", url):
            raise ValueError("Expected a network Git remote URL.")
        parts = urlsplit("ssh://" + scp["authority"])
        ssh_user = parts.username
        path = scp["path"]

    host = parts.hostname
    default_port = DEFAULT_REMOTE_PORTS.get(parts.scheme)
    if not host or default_port is None:
        raise ValueError("Expected a supported network Git remote URL.")
    if is_url and parts.scheme == "ssh":
        host = decode_ssh_value(host)
        if parts.username is not None:
            ssh_user = decode_ssh_value(parts.username)
        path = decode_ssh_value(path)
        if path.startswith("/~"):
            path = path[1:]
    port = parts.port
    if port == 0:
        raise ValueError("Invalid Git remote port.")
    if not path.strip("/") or any(part in {".", ".."} for part in path.split("/")):
        raise ValueError("Expected a repository path.")
    try:
        host = str(ipaddress.ip_address(host))
    except ValueError:
        host = host.lower()
    port = None if port == default_port else port

    # These hosted services route their standard HTTPS and SSH URLs to the
    # same repository namespace. Generic SSH servers can use real file paths.
    if (
        host in FORGE_HOSTS
        and port is None
        and (parts.scheme == "https" or (parts.scheme == "ssh" and ssh_user == "git"))
    ):
        slug = path.strip("/").removesuffix(".git")
        if "/" in slug and not slug.startswith("~"):
            return "forge", host, None, None, slug
    return parts.scheme, host, port, ssh_user, path


def project_from_remote(root: Path, remote: str) -> str:
    # Read the configured fetch URL directly so per-user insteadOf rules,
    # push URLs and fetch state never contribute to identity.
    configured = git(
        root,
        "config",
        "--local",
        "--null",
        "--get-all",
        f"remote.{remote}.url",
        allow_missing=True,
    )
    if not configured:
        raise ValueError(
            f"Git remote {remote!r} has no fetch URL. Set --project explicitly."
        )
    try:
        identity = remote_identity(configured.partition("\0")[0])
    except ValueError as error:
        raise ValueError(
            f"Cannot derive a project ID from Git remote {remote!r}. "
            "Use a supported network remote or set --project explicitly."
        ) from error
    digest = hashlib.sha256(
        json.dumps(identity, separators=(",", ":")).encode()
    ).hexdigest()
    return "repo-v1-" + digest


def load_settings(root: Path) -> dict[str, str]:
    raw = git(root, "config", "--local", "--get", GIT_KEY, allow_missing=True)
    if raw is None:
        return LOCAL
    try:
        settings = json.loads(raw)
        if settings == LOCAL:
            return LOCAL
        if (
            not isinstance(settings, dict)
            or settings.keys() not in ({"mode", "project"}, {"mode", "url", "project"})
            or settings["mode"] != "external"
            or not isinstance(settings["project"], str)
            or not settings["project"].strip()
        ):
            raise ValueError
        if "url" in settings:
            return external_settings(settings["url"], settings["project"])
    except (TypeError, ValueError):
        raise ValueError(
            "Invalid stored memory settings. Set the mode again with enki memory use."
        ) from None
    return external_settings(require_server_url(root), settings["project"])


def select_mode(args: argparse.Namespace) -> dict[str, str]:
    if args.mode == "external":
        if args.project is not None and args.remote is not None:
            raise ValueError("Specify either --project or --remote.")
        url = args.url if args.url is not None else require_server_url(args.root)
        project = args.project
        if project is None:
            remote = args.remote if args.remote is not None else "origin"
            project = project_from_remote(args.root, remote)
        settings = external_settings(url, project)
    else:
        if args.url is not None or args.project is not None or args.remote is not None:
            raise ValueError(
                "--url, --project and --remote apply only to external memory."
            )
        settings = LOCAL
    stored = settings
    if args.mode == "external" and args.url is None:
        stored = {"mode": "external", "project": settings["project"]}
    git(args.root, "config", "--local", "--replace-all", GIT_KEY, json.dumps(stored))
    return settings


def call_rpc(settings: dict[str, str], rpc_name: str, *, filters=None, **fields):
    url = f"{settings['url']}/rpc/{rpc_name}"
    if filters:
        url += "?" + urlencode(filters)
    if "project" in settings:
        fields = {"p": settings["project"], **fields}
    req = Request(
        url,
        data=json.dumps(fields).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=8) as response:
            return json.load(response)
    except HTTPError as error:
        detail = ""
        with error:
            if rpc_name == "project_profile" and error.code in {400, 404, 409}:
                try:
                    response = json.loads(error.read(4096))
                    if (
                        isinstance(response, dict)
                        and response.get("code") == f"PT{error.code}"
                        and isinstance(response.get("message"), str)
                    ):
                        detail = f" {response['message']}."
                except (OSError, ValueError, UnicodeError, http.client.HTTPException):
                    pass
        raise MemoryHTTPError(rpc_name, error.code, detail) from error
    except (OSError, URLError, http.client.HTTPException) as error:
        raise MemoryUnavailable(
            f"External memory unavailable for {rpc_name}: {error}"
        ) from error
    except (ValueError, UnicodeError) as error:
        raise MemoryUnavailable(
            f"External memory returned invalid JSON for {rpc_name}."
        ) from error


def repository_path(root: Path, relative: Path) -> Path:
    if (
        relative.is_absolute()
        or not relative.parts
        or ".." in relative.parts
        or relative.parts[0] in {".git", ".enki"}
    ):
        raise ValueError(f"Expected a repository-relative knowledge path: {relative}")
    path = root
    for part in relative.parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"Knowledge path contains a symbolic link: {relative}")
    return path


def shipped_decisions(root):
    lock = root / ".enki/flow.lock"
    if lock.is_symlink() or lock.parent.is_symlink():
        raise ValueError("Enki installation metadata must be a regular file.")
    if not lock.is_file():
        return SHIPPED_DECISIONS
    record = json.loads(lock.read_text(encoding="utf-8"))
    decisions = record.get("managed_decisions") if isinstance(record, dict) else None
    if decisions is None:
        return SHIPPED_DECISIONS
    if not isinstance(decisions, list) or not all(
        isinstance(name, str) and Path(name).name == name and name.endswith(".md") for name in decisions
    ):
        raise ValueError("Invalid managed decisions in Enki installation.")
    return {*decisions, *SHIPPED_DECISIONS}


def markdown_sources(root: Path, selected: list[Path]) -> list[Path]:
    if selected:
        return sorted(set(selected))
    files = [Path("docs/llm/tech-debt.md")]
    for rel in (Path("docs/llm/decisions"), Path("docs/llm/audit")):
        files.extend(
            p.relative_to(root) for p in repository_path(root, rel).glob("*.md")
        )

    has_enki_source = (root / "src/enki/cli.py").is_file() and (
        root / "flows/agent-pipeline/templates/AGENTS.md"
    ).is_file()
    managed = shipped_decisions(root) if not has_enki_source else set()
    return sorted(
        p
        for p in files
        if p.name != "0000-template.md"
        and (
            has_enki_source
            or p.parts[:3] != ("docs", "llm", "decisions")
            or p.name not in managed
        )
    )


def is_knowledge_document(relative: Path, body: str) -> bool:
    if not body.strip():
        return False
    if relative.parts[:3] == ("docs", "llm", "audit"):
        has_template = re.search(r"^Template-Version:", body, re.MULTILINE)
        return not has_template or bool(AUDIT_EVIDENCE.search(body))
    if relative == Path("docs/llm/tech-debt.md") and "No active entries." in body:
        return any(
            line.startswith("### TD-") and line != "### TD-001 — Short title"
            for line in body.splitlines()
        )
    return True


def fingerprint(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def export_id(kind: str, name: str) -> str:
    return f"local-{kind}-{fingerprint(name.encode())}"


def export_source(root: Path, relative: Path, revision: str, data: bytes) -> str:
    recorded = subprocess.run(
        [
            "git",
            "-C",
            str(root),
            "cat-file",
            "blob",
            f"{revision}:{relative.as_posix()}",
        ],
        capture_output=True,
        check=False,
    )
    location = (
        "committed bytes"
        if recorded.returncode == 0 and recorded.stdout == data
        else "worktree snapshot"
    )
    return f"{relative.as_posix()} ({location}, sha256={fingerprint(data)})"


def document_exports(root: Path, revision: str, selected: list[Path]):
    for relative in markdown_sources(root, selected):
        path = repository_path(root, relative)
        if not selected and not path.exists():
            continue
        if relative.suffix.lower() != ".md" or not path.is_file():
            raise ValueError(f"Expected a Markdown knowledge file: {relative}")
        raw = path.read_bytes()
        body = raw.decode("utf-8")
        if "\0" in body:
            raise ValueError(f"Knowledge file contains a NUL character: {relative}")
        if selected and not body.strip():
            raise ValueError(f"Knowledge file is empty: {relative}")
        if selected or is_knowledge_document(relative, body):
            yield {
                "key": export_id("doc", relative.as_posix()),
                "label": relative.as_posix(),
                "source": export_source(root, relative, revision, raw),
                "revision": revision,
                "body": body,
            }


def coordinator_exports(root: Path, revision: str, directory: Path):
    coordinator = directory.resolve()
    # Read the schema-1 coordinator store created by enki project init.
    path = coordinator / ".enki" / "project.sqlite3"
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError(
            f"Expected an Enki coordinator database under {coordinator / '.enki'}."
        )
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        (application_id,) = db.execute("PRAGMA application_id").fetchone()
        (version,) = db.execute("PRAGMA user_version").fetchone()
        if (application_id, version) != (0x454E4B49, 1):
            raise ValueError("Unsupported Enki coordinator knowledge schema.")
        records = db.execute(
            "SELECT key, claim, source, revision, sha256 FROM knowledge WHERE repo = ? ORDER BY key",
            (str(root),),
        ).fetchall()

    for key, claim, source, saved_revision, saved_digest in records:
        identifier = export_id("claim", key)
        relative = Path(source)
        try:
            path = repository_path(root, relative)
            if not path.is_file():
                raise ValueError(f"Expected a regular evidence file: {relative}")
            data = path.read_bytes()
            fresh = saved_revision == revision and fingerprint(data) == saved_digest
        except (OSError, ValueError):
            fresh = False
        if not fresh:
            yield {
                "key": identifier,
                "label": source,
                "skip": "Stale evidence. Refresh the claim with enki project knowledge set.",
            }
            continue
        yield {
            "key": identifier,
            "label": source,
            "source": f"Coordinator claim {key!r} from {export_source(root, relative, revision, data)}",
            "revision": revision,
            "body": claim,
            "claim": {
                "key": key,
                "claim": claim,
                "source": source,
                "revision": revision,
                "sha256": saved_digest,
            },
        }


def publish_export(settings: dict[str, str], entry: dict[str, str]) -> str:
    shared = {
        "kind": "finding",
        "scope": "project",
        "branch": "",
        "disposition": "observed",
        "body": entry["body"],
    }
    try:
        version = call_rpc(
            settings,
            "publish",
            **shared,
            key=entry["key"],
            expected=0,
            source=entry["source"],
            revision=entry["revision"],
            author="enki memory export",
        )
    except MemoryHTTPError as error:
        if error.status != 409:
            raise
        matches = call_rpc(
            settings,
            "recall",
            filters={"id": f"eq.{entry['key']}"},
            on_branch="",
            include_other_branches=True,
        )
        if not isinstance(matches, list):
            raise TypeError("External memory recall returned an unexpected response.")
        identity = shared
        if entry["key"].startswith("local-claim-"):
            identity = shared | {
                "source": entry["source"],
                "revision": entry["revision"],
            }
        for record in matches:
            if (
                isinstance(record, dict)
                and record.get("id") == entry["key"]
                and all(record.get(k) == v for k, v in identity.items())
            ):
                return "unchanged"
        return "conflict"
    if type(version) is not int or version != 1:
        raise ValueError("External memory publish returned an unexpected version.")
    return "published"


def open_outbox(root: Path, settings: dict[str, str]):
    if __package__:
        from .outbox import Outbox
    else:
        from outbox import Outbox

    git_dir = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Outbox(
        Path(git_dir) / "enki-memory.sqlite3", settings["url"], settings["project"]
    )


def failure_state(error: Exception) -> str:
    if isinstance(error, MemoryUnavailable):
        return "queued"
    if isinstance(error, MemoryHTTPError):
        if error.status in {408, 425, 429} or 500 <= error.status < 600:
            return "queued"
        if error.status == 409:
            return "conflict"
    return "failed"


def flush_outbox(outbox, settings: dict[str, str]):
    def dispatch(operation, payload):
        if operation == "export":
            result = publish_export(settings, payload)
            if result == "conflict":
                raise MemoryHTTPError("publish", 409)
            return result
        return call_rpc(settings, operation, **payload)

    return outbox.flush(dispatch, failure_state)


def watch_outbox(outbox, settings):
    import fcntl

    scope = fingerprint(json.dumps(outbox.scope).encode())
    lock_path = outbox.path.parent / f"enki-memory-{scope}.lock"
    with lock_path.open("a") as lock, lock_path.with_suffix(".waiter").open("a") as waiter:
        try:
            fcntl.flock(waiter, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {"applied": 0, **outbox.summary()}
        # One successor waits for the current flusher to finish its last check.
        fcntl.flock(lock, fcntl.LOCK_EX)
        fcntl.flock(waiter, fcntl.LOCK_UN)
        applied, pause = 0, 2
        while True:
            result = flush_outbox(outbox, settings)
            applied += result["applied"]
            if not result["ready"]:
                return {**result, "applied": applied}
            time.sleep(pause)
            pause = min(pause * 2, 30) if not result["applied"] else 2


def start_outbox_worker(root, outbox):
    if os.name != "posix" or os.environ.get("ENKI_MEMORY_AUTOSYNC") == "0":
        return
    if not outbox.summary()["ready"]:
        return
    url, project = outbox.scope
    try:
        subprocess.Popen(
            [
                sys.executable,
                "-B",
                str(Path(__file__).resolve()),
                "flush",
                "--watch",
                "--root",
                str(root.resolve()),
                "--url",
                url,
                "--project",
                project,
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        print(
            "Shared writes are saved locally. Retry with enki memory flush.",
            file=sys.stderr,
        )


def enqueue_repository(
    outbox, action, key, expected, data, operation=None, *, after=()
):
    operation = operation or str(uuid4())
    request = {
        "operation": operation,
        "action": action,
        "key": key,
        "expected": expected,
        "data": data,
    }
    if action.startswith("task-"):
        resource = "task"
    elif action in {"approve_adr", "publish_knowledge"}:
        resource = "knowledge"
    else:
        resource = action
    return outbox.enqueue(
        f"{resource}:{key}", "repository_apply", request, key=operation, after=after
    )


def synced_result(outbox, operation):
    entry = outbox.get(operation)
    if entry["state"] == "applied":
        return entry["result"]
    return {
        "sync": entry["state"],
        "operation": operation,
        **({"error": entry["error"]} if entry["error"] else {}),
    }


def cached_rpc(outbox, settings, operation, *, allow_missing_cache=False, **payload):
    key = operation + ":" + json.dumps(payload, sort_keys=True)
    try:
        result = call_rpc(settings, operation, **payload)
    except (MemoryHTTPError, MemoryUnavailable) as error:
        if failure_state(error) != "queued":
            raise
        cached = outbox.recall(name=key)
        if cached is None and not allow_missing_cache:
            raise
        print(
            f"External memory unavailable; {'using cached ' if cached else 'no cached '}{operation}.",
            file=sys.stderr,
        )
        return cached["data"] if cached is not None else None
    outbox.remember({"data": result}, name=key)
    return result


def profile_read(args: argparse.Namespace):
    if not 1 <= args.limit <= 100:
        raise ValueError("The result limit must be between 1 and 100.")
    try:
        in_checkout = git(args.root, "rev-parse", "--is-inside-work-tree") == "true"
    except ValueError:
        in_checkout = False
    binding = load_settings(args.root) if in_checkout else LOCAL
    bound = binding["mode"] == "external"
    settings = binding if bound else {"url": require_server_url(args.root)}
    if args.memory_command == "projects":
        return call_rpc(
            {"url": settings["url"]},
            "project_catalog",
            query=args.query,
            max_items=args.limit,
        )
    fields = {
        "selector": args.selector,
        "level": args.level,
        "release": args.release,
        "on_branch": git(args.root, "branch", "--show-current") if bound else "",
        "max_items": args.limit,
    }
    if bound:
        outbox = open_outbox(args.root, settings)
        flush_outbox(outbox, settings)
        start_outbox_worker(args.root, outbox)
        return cached_rpc(outbox, settings, "project_profile", **fields)
    return call_rpc(settings, "project_profile", **fields)


def publish_profile(args: argparse.Namespace, settings, outbox):
    root = Path(git(args.root, "rev-parse", "--show-toplevel")).resolve()
    revision = git(root, "rev-parse", "--verify", "HEAD")
    if args.memory_command == "dependency":
        action, key = "dependency", args.name.strip().lower()
        if not args.project.strip():
            raise ValueError("A dependency needs a canonical project ID.")
        source = "enki memory dependency"
        if args.source is not None:
            raw = repository_path(root, args.source).read_bytes()
            source = export_source(root, args.source, revision, raw)
        data = {
            "project": args.project,
            "release": args.release,
            "source": source,
        }
    else:
        action = args.kind
        key = "card" if action == "reference" else args.release
        if action == "reference" and not (args.name or "").strip():
            raise ValueError("A reference profile needs --name.")
        if action == "integration" and args.name is not None:
            raise ValueError("Use --name with a reference profile.")
        path = Path(os.path.abspath(args.file))
        if path.is_relative_to(root):
            relative = path.relative_to(root)
            raw = repository_path(root, relative).read_bytes()
            source = export_source(root, relative, revision, raw)
        else:
            raw = path.read_bytes()
            source = f"{path.name} (snapshot, sha256={fingerprint(raw)})"
        body = raw.decode("utf-8")
        if not body.strip() or "\0" in body:
            raise ValueError("A profile needs nonempty UTF-8 text without NUL bytes.")
        data = {"source": source, "body": body}
        if action == "reference":
            data["name"] = args.name.strip()
            if args.release is not None:
                data["release"] = args.release
    if not (key or "").strip() or args.expected < 0:
        raise ValueError(
            "A profile update needs a key and a nonnegative expected version."
        )
    if args.release is not None and not args.release.strip():
        raise ValueError("A release version cannot be blank.")
    operation = str(uuid4())
    request = {
        "operation": operation,
        "action": action,
        "key": key,
        "expected": args.expected,
        "data": {**data, "revision": revision},
    }
    outbox.enqueue(f"profile:{action}:{key}", "profile_apply", request, key=operation)
    flush_outbox(outbox, settings)
    start_outbox_worker(root, outbox)
    return synced_result(outbox, operation)


def repository_snapshot(outbox, settings):
    snapshot = cached_rpc(
        outbox, settings, "repository_read", allow_missing_cache=True
    ) or {"tasks": [], "documents": []}
    tasks = {item["key"]: item for item in snapshot["tasks"]}
    documents = {(item["kind"], item["key"]): item for item in snapshot["documents"]}
    identities = {item["id"]: key for key, item in tasks.items()}
    aliases = {alias: key for key, item in tasks.items() for alias in (key, *item.get("aliases", []))}
    projectable = outbox.projectable()
    for entry in outbox.entries():
        if entry["operation"] != "repository_apply":
            continue
        request = entry["payload"]
        action, key, data = request["action"], request["key"], request["data"]
        if action not in {
            "task-create",
            "task-update",
            "milestone",
            "state",
            "claim",
            "archive",
        }:
            continue
        if entry["state"] == "applied":
            row = entry["result"]
        elif entry["key"] in projectable:
            kind = "task" if action.startswith("task-") else action
            data = data["record"] if kind == "task" else data
            row = {
                "kind": kind,
                "id": data.get("id", key),
                "key": key,
                "version": request["expected"] + 1,
                "data": data,
                "sync": "queued",
                "operation": entry["key"],
            }
        else:
            continue
        if action.startswith("task-"):
            match = identities.get(row["id"])
            if match is None:
                match = aliases.get(row["key"], key)
                if match in tasks and tasks[match]["id"] != row["id"]:
                    continue
            previous = tasks.get(match, {})
            updated = {**previous, **row} if row["version"] > previous.get("version", 0) else dict(previous)
            if entry["state"] == "applied":
                confirmed = dict.fromkeys([*previous.get("aliases", []), *row.get("aliases", [])])
                if confirmed:
                    updated["aliases"] = [alias for alias in confirmed if alias not in aliases or aliases[alias] == match]
            tasks[match] = updated
            identities[row["id"]] = match
            for alias in (match, updated["key"], *updated.get("aliases", [])):
                aliases.setdefault(alias, match)
        elif row["version"] > documents.get((action, key), {}).get("version", 0):
            documents[action, key] = row
    return {"tasks": list(tasks.values()), "documents": list(documents.values())}


def shared_milestone(snapshot, selector):
    matches = []
    for row in snapshot["documents"]:
        if row["kind"] != "milestone":
            continue
        path = Path(row["key"])
        prefix = re.match(r"([0-9]+)-", path.stem)
        if selector in {row["key"], path.name, path.stem} or (
            selector.isdecimal() and prefix and int(selector) == int(prefix[1])
        ):
            matches.append(row["key"])
    if len(matches) != 1:
        raise ValueError(
            f"Shared milestone selector {selector!r} matches {len(matches)} records."
        )
    return matches[0]


def plan_repository_import(args, root, source, revision, branch):
    if __package__:
        from .tasks import load_store, local_task_location, validate_record
    else:
        from tasks import load_store, local_task_location, validate_record

    primary, _ = local_task_location(root)
    staged = []
    parents = {}

    def stage(action, key, data, after=()):
        operation = str(
            uuid5(NAMESPACE_URL, json.dumps([action, key, data], sort_keys=True))
        )
        staged.append((action, key, data, operation, after))
        return operation

    milestones = set()
    for checkout in dict.fromkeys((primary, root)):
        directory = repository_path(checkout, Path("docs/llm/milestones"))
        for path in sorted(directory.glob("*.md")):
            if path.name == "00-template.md":
                continue
            relative = path.relative_to(checkout)
            body = repository_path(checkout, relative).read_text(encoding="utf-8")
            if not body.strip():
                continue
            key = relative.with_stem(
                f"{relative.stem}--{fingerprint(body.encode())[:16]}"
            ).as_posix()
            if key not in milestones:
                operation = stage("milestone", key, {"body": body, "source": relative.as_posix()})
                parents.setdefault(relative.as_posix(), (key, operation))
                milestones.add(key)

    for ident, original in sorted(load_store(repository_path(primary, Path("docs/llm/tasks"))).items()):
        alias = "T-" + str(int(fingerprint(f"{source}:{ident}".encode()), 16) + 2**256)
        parent = original["milestone"]
        if parent is not None and parent not in parents:
            stage(
                "archive",
                f"{source}:task:{ident}:{fingerprint(json.dumps(original, sort_keys=True).encode())}",
                {
                    "reason": "Missing milestone in original checkout",
                    "source": source,
                    "record": original,
                },
            )
            continue
        record = {**original, "id": alias}
        dependencies = ()
        if parent is not None:
            record["milestone"], operation = parents[parent]
            dependencies = (operation,)
        if record["status"] == "in_progress":
            event = {
                **record["history"][-1],
                "from": "in_progress",
                "to": "blocked",
                "reason": "Imported local run; claim a new shared run to resume.",
                "verification": [],
            }
            record.update(
                status="blocked", history=[*record["history"], event], verification=[]
            )
        validate_record(record, alias)
        stage(
            "task-create", alias, {"record": record, "original": original}, dependencies
        )

    local_state = repository_path(root, Path("docs/llm/STATE.md"))
    if local_state.is_file():
        body = local_state.read_text(encoding="utf-8")
        if body.strip():
            stage(
                "state",
                f"import/{branch}/{source}/{fingerprint(body.encode())}",
                {"body": body},
            )

    knowledge = list(document_exports(root, revision, []))
    if args.coordinator is not None:
        for item in coordinator_exports(root, revision, args.coordinator):
            if "claim" in item:
                claim = item["claim"]
                stage(
                    "claim",
                    claim["key"],
                    {field: value for field, value in claim.items() if field != "key"},
                )
    for item in knowledge:
        if "skip" not in item:
            content = {"body": item["body"]}
            key = (
                item["key"]
                + "-"
                + fingerprint(json.dumps(content, sort_keys=True).encode())
            )
            stage("export", key, {**item, "key": key})
    return staged


def import_repository(args, settings, outbox):
    root = Path(git(args.root, "rev-parse", "--show-toplevel")).resolve()
    revision = git(root, "rev-parse", "--verify", "HEAD")
    source = outbox.source_id()
    branch = git(root, "branch", "--show-current") or revision
    staged = plan_repository_import(args, root, source, revision, branch)
    result = {
        "project": settings["project"],
        "source": source,
        "entries": [
            {"kind": action, "key": key, "operation": op}
            for action, key, _, op, _ in staged
        ],
    }
    if args.dry_run:
        return {**result, "dry_run": True}
    for action, key, data, operation, after in staged:
        if action == "export":
            outbox.enqueue(f"export:{key}", "export", data, key=operation)
        else:
            enqueue_repository(outbox, action, key, 0, data, operation, after=after)
    result["sync"] = flush_outbox(outbox, settings)
    start_outbox_worker(root, outbox)
    for row in result["entries"]:
        row["result"] = synced_result(outbox, row["operation"])
    return result


def export_knowledge(args: argparse.Namespace, settings: dict[str, str]) -> dict:
    root = Path(git(args.root, "rev-parse", "--show-toplevel")).resolve()
    revision = git(root, "rev-parse", "--verify", "HEAD")
    records = list(document_exports(root, revision, args.file))
    if args.coordinator is not None:
        records.extend(coordinator_exports(root, revision, args.coordinator))

    entries = []
    outbox = None if args.dry_run else open_outbox(root, settings)
    pending = []
    for record in records:
        item = {"id": record["key"], "source": record["label"]}
        if "skip" in record:
            item.update(status="skipped", reason=record["skip"])
        elif args.dry_run:
            item["status"] = "ready"
        else:
            operation = outbox.enqueue(f"export:{record['key']}", "export", record, reuse_unresolved=True)
            pending.append((operation, item))
        entries.append(item)
    if outbox is not None:
        flush_outbox(outbox, settings)
        for operation, item in pending:
            entry = outbox.get(operation)
            blocker = outbox.resource_blocker(operation)
            if blocker:
                item.update(status=blocker["state"], error=blocker["error"])
                continue
            item["status"] = (
                entry["result"] if entry["state"] == "applied" else entry["state"]
            )
            if entry["error"]:
                item["error"] = entry["error"]
        start_outbox_worker(root, outbox)
    return {"project": settings["project"], "dry_run": args.dry_run, "entries": entries}


def verified_revision(root: Path, remote: str, ref: str) -> str:
    if not ref.startswith("refs/heads/"):
        raise ValueError("Use a full published branch ref under refs/heads/.")
    git(root, "check-ref-format", ref)
    if git(
        root,
        "status",
        "--porcelain",
        "--untracked-files=normal",
        "--ignore-submodules=none",
    ):
        raise ValueError("A completion needs a clean Git worktree.")
    revision = git(root, "rev-parse", "--verify", "HEAD")
    if not git(
        root, "config", "--local", "--get", f"remote.{remote}.url", allow_missing=True
    ):
        raise ValueError(f"Git remote {remote!r} must be configured locally.")
    try:
        advertised = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "-c",
                "credential.interactive=never",
                "ls-remote",
                "--refs",
                "--exit-code",
                "--",
                remote,
                ref,
            ],
            env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
            capture_output=True,
            text=True,
            check=False,
            timeout=15,
        )
    except subprocess.TimeoutExpired as error:
        raise ValueError(
            f"Timed out checking {ref} on Git remote {remote!r}."
        ) from error
    if advertised.returncode or advertised.stdout.splitlines() != [
        f"{revision}\t{ref}"
    ]:
        raise ValueError(
            f"HEAD is not the published tip of {ref} on Git remote {remote!r}."
        )
    return revision


def complete_task(args: argparse.Namespace, settings: dict[str, str], outbox) -> dict:
    request = json.loads(args.request.read_bytes())
    required = {"run_key", "event_key", "expected", "detail", "verification"}
    if not isinstance(request, dict) or not required <= request.keys() <= required | {
        "publications"
    }:
        raise ValueError(
            "Completion JSON needs run_key, event_key, expected, detail, verification, and optional publications."
        )
    revision = verified_revision(args.root, args.remote, args.published_ref)
    payload = {**request, "revision": revision, "evidence_ref": args.published_ref}
    operation = outbox.enqueue(
        f"run:{request['run_key']}",
        "complete_task",
        payload,
        key=f"complete:{request['event_key']}",
    )
    flush_outbox(outbox, settings)
    receipt = synced_result(outbox, operation)
    if isinstance(receipt, dict) and "sync" in receipt:
        start_outbox_worker(args.root, outbox)
        return receipt
    if not isinstance(receipt, dict) or receipt.get("status") != "done":
        raise ValueError("External memory returned an invalid completion receipt.")
    return receipt


def memory_operation(args: argparse.Namespace):
    if args.memory_command == "server":
        return configure_server(args)
    if args.memory_command == "use":
        return select_mode(args)
    if args.memory_command in {"projects", "profile"}:
        return profile_read(args)
    if (
        args.memory_command == "flush"
        and args.url is not None
        and args.project is not None
    ):
        settings = external_settings(args.url, args.project)
    else:
        settings = load_settings(args.root)
    if args.memory_command == "status":
        return settings
    if settings["mode"] != "external":
        raise ValueError(
            "External memory is disabled. Select it with enki memory use external."
        )
    if args.memory_command == "export":
        return export_knowledge(args, settings)
    if args.memory_command == "flush":
        settings = external_settings(
            args.url or settings["url"], args.project or settings["project"]
        )
    outbox = open_outbox(args.root, settings)
    if args.memory_command in {"profile-publish", "dependency"}:
        return publish_profile(args, settings, outbox)
    if args.memory_command == "flush":
        return (
            watch_outbox(outbox, settings)
            if args.watch
            else flush_outbox(outbox, settings)
        )
    if args.memory_command == "queue":
        return {
            **outbox.summary(),
            "entries": [
                item for item in outbox.entries() if item["state"] != "applied"
            ],
        }
    if args.memory_command == "discard":
        return {"discarded": outbox.discard(args.operation)}
    if args.memory_command == "import":
        return import_repository(args, settings, outbox)
    if args.memory_command == "put":
        body = args.file.read_text(encoding="utf-8")
        if not body.strip() or args.expected < 0 or not args.key.strip():
            raise ValueError(
                "A shared record needs a key, text and a nonnegative expected version."
            )
        action, data = args.kind, {"body": body}
        if args.kind in {"adr", "experiment", "finding"}:
            action = "publish_knowledge"
            defaults = {
                "adr": "proposed",
                "experiment": "inconclusive",
                "finding": "observed",
            }
            branch = (
                git(args.root, "branch", "--show-current")
                if args.scope == "branch"
                else ""
            )
            data.update(
                kind=args.kind,
                scope=args.scope,
                branch=branch,
                disposition=args.disposition or defaults[args.kind],
                revision=git(args.root, "rev-parse", "--verify", "HEAD"),
                source=f"{args.file.name} (snapshot, sha256={fingerprint(body.encode())})",
            )
        elif args.disposition is not None or args.scope != "project":
            raise ValueError(
                "Scope and disposition apply to ADRs, experiments and findings."
            )
        operation = enqueue_repository(outbox, action, args.key, args.expected, data)
        flush_outbox(outbox, settings)
        start_outbox_worker(args.root, outbox)
        return synced_result(outbox, operation)
    if args.memory_command == "complete":
        return complete_task(args, settings, outbox)
    if args.memory_command == "approve-adr":
        operation = enqueue_repository(
            outbox,
            "approve_adr",
            args.key,
            args.expected,
            {
                "decision": args.decision,
                "approval_ref": args.approval_ref,
                "approver": args.approver,
            },
        )
        flush_outbox(outbox, settings)
        start_outbox_worker(args.root, outbox)
        return synced_result(outbox, operation)
    flush_outbox(outbox, settings)
    start_outbox_worker(args.root, outbox)
    if args.memory_command == "records":
        return [
            row
            for row in repository_snapshot(outbox, settings)["documents"]
            if row["kind"] == args.kind and (args.key is None or row["key"] == args.key)
        ]
    if args.memory_command == "recall":
        records = cached_rpc(
            outbox,
            settings,
            "recall",
            on_branch=git(args.root, "branch", "--show-current"),
            include_other_branches=args.all_branches,
        )
        if not isinstance(records, list):
            raise TypeError("External memory recall returned an unexpected response.")
        return records
    context = cached_rpc(outbox, settings, "context", task_key=args.task)
    if context is None:
        raise ValueError(f"Task not found in external memory: {args.task}")
    if not isinstance(context, dict):
        raise TypeError("External memory context returned an unexpected response.")
    return context


def run_command(args: argparse.Namespace) -> int:
    try:
        result = memory_operation(args)
    except (OSError, sqlite3.Error, TypeError, ValueError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps(result, ensure_ascii=False))
    if args.memory_command == "export" and any(
        item["status"] in {"conflict", "failed"} for item in result["entries"]
    ):
        return 2
    if isinstance(result, dict) and result.get("sync") in ("conflict", "failed"):
        return 2
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    add_operations(parser)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
