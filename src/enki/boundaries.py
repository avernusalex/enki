"""Semantic invocation boundaries and persisted Git/filesystem delta verification."""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tomllib


POLICY = "docs/llm/ownership.toml"
DOMAINS = {
    "application_source": {"application"},
    "tests": {"application", "iac"},
    "test_support": {"application", "iac"},
    "manifests_build": {"application", "iac", "deployment"},
    "deployment_iac": {"iac", "deployment"},
    "documentation": {"application"},
    "agent_configuration": {"application"},
}
GRANTS = {
    "developer": {("application_source", "application"), ("manifests_build", "application")},
    "developer-junior": {("application_source", "application")},
    "test-writer": {("tests", "application"), ("test_support", "application")},
    "test-writer-junior": {("tests", "application")},
    "iac-test-writer": {("tests", "iac"), ("test_support", "iac")},
    "iac-developer": {("deployment_iac", "iac"), ("manifests_build", "iac")},
    "devops": {("deployment_iac", "iac"), ("deployment_iac", "deployment"), ("manifests_build", "deployment")},
    "architect": set(), "auditor": set(), "planner": set(),
    "reviewer": set(), "security-reviewer": set(), "validator": set(), "fixer": set(),
}
CHAINS = {"code-only", "deploy-only", "iac"}


class Invalid(ValueError):
    pass


class Denied(ValueError):
    pass


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalized(value: str, *, pattern: bool = False) -> tuple[str, ...]:
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        raise Invalid("Expected a normalized repository-relative POSIX path")
    parts = tuple(value.split("/"))
    if any(part in {"", ".", ".."} for part in parts):
        raise Invalid("Unsafe path component")
    if pattern:
        if any("**" in part and part != "**" for part in parts):
            raise Invalid("Recursive wildcard must occupy an entire component")
    return parts


def matches(pattern: str, path: str) -> bool:
    pattern_parts, path_parts = pattern.split("/"), path.split("/")
    positions = {0}
    for component in pattern_parts:
        if not positions:
            return False
        if component == "**":
            positions = set(range(min(positions), len(path_parts) + 1))
        else:
            positions = {start + 1 for start in positions if start < len(path_parts)
                         and fnmatch.fnmatchcase(path_parts[start], component)}
    return len(path_parts) in positions


def label(item: dict) -> tuple[str, str]:
    category = item.get("category")
    domain = item.get("domain", "application")
    if not isinstance(category, str) or category not in DOMAINS or domain not in DOMAINS[category]:
        raise Invalid("Unsupported category/domain")
    return category, domain


def load_policy(data: bytes) -> list[dict]:
    policy = tomllib.loads(data.decode("utf-8"))
    if type(policy.get("schema_version")) is not int or policy["schema_version"] != 1:
        raise Invalid("Unsupported ownership schema")
    if set(policy) != {"schema_version", "rules"} or not isinstance(policy["rules"], list):
        raise Invalid("Ownership must contain rules")
    for rule in policy["rules"]:
        if not isinstance(rule, dict) or set(rule) - {"category", "domain", "include", "exclude"}:
            raise Invalid("Malformed ownership rule")
        label(rule)
        for field in ("include", "exclude"):
            patterns = rule.get(field, [] if field == "exclude" else None)
            if not isinstance(patterns, list) or (field == "include" and not patterns):
                raise Invalid("Rule patterns must be lists")
            for pattern in patterns:
                normalized(pattern, pattern=True)
    return policy["rules"]


def classify(rules: list[dict], path: str) -> tuple[str, str]:
    labels = {label(rule) for rule in rules
              if any(matches(pattern, path) for pattern in rule["include"])
              and not any(matches(pattern, path) for pattern in rule.get("exclude", []))}
    if len(labels) != 1:
        raise Denied("Unknown ownership" if not labels else "Ambiguous ownership")
    return labels.pop()


def protected(path: str) -> bool:
    parts = path.split("/")
    return (parts[0] in {".git", ".enki", ".codex", ".claude", ".opencode"}
            or path in {"AGENTS.md", "CLAUDE.md", POLICY}
            or (path.startswith("docs/llm/") and not path.startswith(("docs/llm/decisions/", "docs/llm/audit/", "docs/llm/ops/"))
                and path not in {"docs/llm/tech-debt.md"}))


def safe_path(root: Path, path: str) -> None:
    inspect_path(root, path, allow_leaf_symlink=False)


def inspect_path(root: Path, path: str, *, allow_leaf_symlink=True):
    parts = normalized(path)
    current = root
    for part in parts[:-1]:
        current /= part
        try:
            mode = current.lstat().st_mode
        except FileNotFoundError:
            return None
        if stat.S_ISREG(mode):
            return None
        if stat.S_ISLNK(mode):
            raise Denied("Symlink paths and ancestors are not authorized")
        if not stat.S_ISDIR(mode):
            raise Invalid("Unsupported filesystem ancestor: " + str(current))
    try:
        info = (current / parts[-1]).lstat()
    except FileNotFoundError:
        return None
    if not allow_leaf_symlink and stat.S_ISLNK(info.st_mode):
        raise Denied("Symlink paths and ancestors are not authorized")
    return info


def grant(role: str, chain: str, path: str, pair: tuple[str, str]) -> bool:
    if protected(path):
        return False
    if role == "architect":
        return pair == ("documentation", "application") and path.startswith("docs/llm/decisions/")
    if role == "auditor":
        return pair == ("documentation", "application") and (path.startswith(("docs/llm/audit/", "docs/llm/ops/")) or path == "docs/llm/tech-debt.md")
    if role == "fixer":
        role = {"code-only": "developer", "iac": "iac-developer", "deploy-only": "devops"}[chain]
    if role in {"iac-developer", "iac-test-writer"} and chain != "iac":
        return False
    if role in {"developer", "developer-junior", "test-writer", "test-writer-junior"} and chain != "code-only":
        return False
    if role == "devops" and chain not in {"deploy-only", "iac"}:
        return False
    if role == "devops" and pair == ("documentation", "application"):
        return not path.startswith("docs/llm/")
    return pair in GRANTS[role]


def load_plan(data: bytes, rules: list[dict], root: Path) -> dict:
    plan = json.loads(data)
    if not isinstance(plan, dict) or set(plan) != {"schema_version", "role", "chain", "allowed"}:
        raise Invalid("Malformed invocation plan")
    if type(plan["schema_version"]) is not int or plan["schema_version"] != 1:
        raise Invalid("Unsupported plan schema")
    if not isinstance(plan["role"], str) or plan["role"] not in GRANTS or plan["chain"] not in CHAINS:
        raise Invalid("Unsupported invocation role or chain")
    if not isinstance(plan["allowed"], list):
        raise Invalid("Plan allowed must be a list")
    entries = {}
    for item in plan["allowed"]:
        if not isinstance(item, dict) or set(item) - {"path", "category", "domain", "literal"} or "path" not in item:
            raise Invalid("Malformed plan entry")
        path = item["path"]
        normalized(path)
        if "literal" in item and item["literal"] is not True:
            raise Invalid("The literal marker must be true")
        if any(char in path for char in "*?") or "[" in path and "literal" not in item:
            raise Invalid("Invocation paths must be exact, without globs")
        pair = label(item)
        if path in entries and entries[path] != pair:
            raise Invalid("Inconsistent duplicate plan path")
        entries[path] = pair
    for path, pair in entries.items():
        safe_path(root, path)
        if classify(rules, path) != pair:
            raise Denied("Plan category does not match ownership")
        if not grant(plan["role"], plan["chain"], path, pair):
            raise Denied("Plan exceeds role category/domain ceiling")
    plan["entries"] = entries
    return plan


def decision(root: Path, rules: list[dict], plan: dict, path: str) -> dict:
    result = {"allowed": False, "path": path, "category": None, "domain": None, "reason": ""}
    try:
        safe_path(root, path)
        pair = classify(rules, path)
        result.update(category=pair[0], domain=pair[1])
        if not grant(plan["role"], plan["chain"], path, pair):
            raise Denied("Role category/domain ceiling forbids this path")
        if plan["entries"].get(path) != pair:
            raise Denied("Path is absent from exact invocation plan")
        result.update(allowed=True, reason="Classified and authorized by role and exact plan")
    except Denied as error:
        result["reason"] = str(error)
    return result


def git(root: Path, *args: str) -> bytes:
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=False)
    if result.returncode:
        raise Invalid("Git inspection failed: " + result.stderr.decode(errors="replace").strip())
    return result.stdout


def repository(root_arg: str) -> tuple[Path, dict]:
    requested = Path(root_arg).resolve(strict=True)
    root = Path(os.fsdecode(git(requested, "rev-parse", "--show-toplevel")).rstrip("\n")).resolve()
    if requested != root:
        raise Invalid("Root must be the Git repository root")
    git_dir = os.fsdecode(git(root, "rev-parse", "--absolute-git-dir")).rstrip("\n")
    head = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "HEAD"], capture_output=True)
    symbolic = subprocess.run(["git", "-C", str(root), "symbolic-ref", "-q", "HEAD"], capture_output=True)
    if head.returncode and symbolic.returncode:
        raise Invalid("Cannot inspect HEAD identity")
    return root, {"root": str(root), "git_dir": str(Path(git_dir).resolve()),
                  "head": head.stdout.decode().strip() if head.returncode == 0 else None,
                  "symbolic_head": symbolic.stdout.decode().strip() if symbolic.returncode == 0 else None}


def external(root: Path, value: str) -> Path:
    path = Path(value).resolve()
    if path.is_relative_to(root):
        raise Invalid("Plan and snapshot must reside outside the repository")
    return path


def fail_walk(error):
    raise error


def inventory(root: Path) -> dict:
    index = {}
    for record in git(root, "ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        header, name = record.split(b"\t", 1)
        mode, oid, stage = header.decode("ascii").split()
        path = os.fsdecode(name)
        normalized(path)
        if stage != "0" or path in index:
            raise Invalid("Unresolved or duplicate index entries")
        if mode == "160000":
            raise Invalid("Submodule/gitlink inspection is unsupported")
        index[path] = [mode, oid, stage]
    paths = set(index)
    # Git's unfiltered inventory includes ignored paths; walk also detects empty nested repos.
    paths.update(os.fsdecode(path) for path in git(root, "ls-files", "--others", "-z").split(b"\0") if path)
    for directory, dirs, files in os.walk(root, followlinks=False, onerror=fail_walk):
        parent = Path(directory)
        if parent == root:
            dirs[:] = [name for name in dirs if name != ".git"]
            files = [name for name in files if name != ".git"]
        elif ".git" in dirs or ".git" in files:
            raise Invalid("Nested repositories are unsupported")
        for name in list(dirs):
            if (parent / name).is_symlink():
                paths.add((parent / name).relative_to(root).as_posix())
                dirs.remove(name)
        paths.update((parent / name).relative_to(root).as_posix() for name in files)
    paths.add(POLICY)
    worktree = {}
    for path in sorted(paths):
        normalized(path)
        target = root / path
        info = inspect_path(root, path)
        if info is None or stat.S_ISDIR(info.st_mode):
            continue
        mode = stat.S_IMODE(info.st_mode)
        if stat.S_ISLNK(info.st_mode):
            worktree[path] = {"type": "symlink", "mode": mode, "digest": digest(os.fsencode(os.readlink(target)))}
        elif stat.S_ISREG(info.st_mode):
            with os.fdopen(os.open(target, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
                worktree[path] = {"type": "file", "mode": mode, "digest": hashlib.file_digest(stream, "sha256").hexdigest()}
        else:
            raise Invalid("Unsupported filesystem entry: " + path)
    return {"index": index, "worktree": worktree}


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    commands = result.add_subparsers(dest="command", required=True)
    for command in ("check", "snapshot", "audit"):
        sub = commands.add_parser(command)
        sub.add_argument("--root", required=True)
        sub.add_argument("--plan", required=True)
        if command == "check":
            sub.add_argument("--path", required=True)
        elif command == "snapshot":
            sub.add_argument("--output", required=True)
        else:
            sub.add_argument("--snapshot", required=True)
            sub.add_argument("--snapshot-sha256", required=True)
    return result


def main(argv=None, *, observation=None) -> int:
    payload = {"allowed": False, "reason": "", "changes": [], "violations": []}
    try:
        try:
            args = parser().parse_args(argv)
        except SystemExit as error:
            raise Invalid("Invalid command arguments") from error
        if args.command == "check":
            payload.update(path=args.path, category=None, domain=None)
            normalized(args.path)
        root, identity = repository(args.root)
        plan_path = external(root, args.plan)
        plan_bytes = plan_path.read_bytes()
        safe_path(root, POLICY)
        policy_bytes = (root / POLICY).read_bytes()
        baseline = None
        if args.command == "audit":
            baseline_bytes = external(root, args.snapshot).read_bytes()
            if digest(baseline_bytes) != args.snapshot_sha256:
                raise Invalid("Snapshot digest mismatch")
            baseline = json.loads(baseline_bytes)
            if (baseline["schema_version"] != 1 or baseline["identity"] != identity
                    or baseline["policy_sha256"] != digest(policy_bytes)
                    or baseline["plan_sha256"] != digest(plan_bytes)
                    or baseline["plan_path"] != str(plan_path)):
                raise Invalid("Repository, HEAD, policy or invocation plan changed")
        rules = load_policy(policy_bytes)
        plan = load_plan(plan_bytes, rules, root)
        if args.command == "check":
            payload = decision(root, rules, plan, args.path)
            code = 0 if payload["allowed"] else 1
        elif args.command == "snapshot":
            output = external(root, args.output)
            if output == plan_path:
                raise Invalid("Snapshot cannot overwrite the plan")
            baseline = {"schema_version": 1, "identity": identity,
                        "policy_sha256": digest(policy_bytes), "plan_sha256": digest(plan_bytes),
                        "policy_bytes": policy_bytes.decode("utf-8"), "plan_bytes": plan_bytes.decode("utf-8"),
                        "plan_path": str(plan_path), "state": inventory(root)}
            if observation is not None:
                observation.update(identity=identity, inventory=baseline["state"])
            data = (json.dumps(baseline, sort_keys=True, ensure_ascii=True) + "\n").encode()
            output.write_bytes(data)
            payload = {"allowed": True, "snapshot_sha256": digest(data)}
            code = 0
        else:
            before, after = baseline["state"], inventory(root)
            if observation is not None:
                observation.update(identity=identity, inventory=after)
            changes = []
            paths = set(before["index"]) | set(after["index"]) | set(before["worktree"]) | set(after["worktree"])
            for path in sorted(paths):
                wc = before["worktree"].get(path) != after["worktree"].get(path)
                ic = before["index"].get(path) != after["index"].get(path)
                if not wc and not ic:
                    continue
                change = decision(root, rules, plan, path)
                if (any(state["worktree"].get(path, {}).get("type") == "symlink" for state in (before, after))
                        or any(state["index"].get(path, [None])[0] == "120000" for state in (before, after))):
                    change.update(allowed=False, reason="Changed symlink is not authorized")
                change.update(worktree_changed=wc, index_changed=ic)
                changes.append(change)
            violations = [change for change in changes if not change["allowed"]]
            payload = {"allowed": not violations, "changes": changes, "violations": violations}
            code = 1 if violations else 0
    except Denied as error:
        payload.update(allowed=False, reason=str(error))
        code = 1
    except (Invalid, OSError, ValueError, KeyError, TypeError, UnicodeError) as error:
        payload.update(allowed=False, reason=str(error))
        code = 2
    print(json.dumps(payload, sort_keys=True, ensure_ascii=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
