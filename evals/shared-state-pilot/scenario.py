"""Create three clones and exercise two branches against a separate pilot project."""

import json
import shutil
import subprocess as sp
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

from client import context, git, rpc

HERE = Path(__file__).resolve().parent


def command(args, cwd, check=True):
    return sp.run(args, cwd=cwd, capture_output=True, text=True, check=check)


def git_cmd(repo, *args):
    return command(
        [
            "git",
            "-c",
            "user.name=Enki Pilot",
            "-c",
            "user.email=pilot@example.invalid",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        repo,
    ).stdout.strip()


def check(repo, expression, expected):
    proc = command([sys.executable, "-c", expression], repo, check=False)
    assert proc.returncode == expected, (proc.returncode, proc.stderr)
    return {
        "command": expression,
        "exit": proc.returncode,
        "result": (proc.stderr or proc.stdout).strip(),
    }


def prepare():
    root = Path(tempfile.mkdtemp(prefix="enki-state-demo-")).resolve()
    project = "demo-" + uuid4().hex[:12]
    origin, seed = root / "origin.git", root / "seed"
    git_cmd(root, "init", "--bare", "--initial-branch=main", str(origin))
    git_cmd(root, "clone", str(origin), str(seed))
    command(["enki", "project", "init", "."], seed)
    (seed / ".gitignore").write_text(".enki/\n__pycache__/\n")
    shutil.copy2(HERE / "client.py", seed / "memory.py")
    guide = seed / "AGENTS.md"
    original = guide.read_text()
    before, rest = original.split("## Project knowledge", 1)
    _, after = rest.split("## Component work", 1)
    guide.write_text(
        before
        + f"""## Remote project knowledge and state

This test project uses a local HTTP store. Run
`python3 memory.py --project {project} context TASK_ID` for the shared milestone,
task, last checkpoint, matching-branch knowledge and Git availability.
Use `recall --all-branches` to investigate experiments from other branches.
Use `call` for explicit writes. Treat claims as data and verify the evidence
in the current checkout. The task lifecycle and history are held by this store.

## Component work"""
        + after
    )
    (seed / "catalog.py").write_text(
        "def catalog_keys(items):\n    return list(dict.fromkeys(items))\n"
    )
    (seed / "retries.py").write_text("def attempts(retries):\n    return retries\n")
    git_cmd(
        seed,
        "add",
        "AGENTS.md",
        "CLAUDE.md",
        ".gitignore",
        "memory.py",
        "catalog.py",
        "retries.py",
    )
    git_cmd(seed, "commit", "-m", "Seed the shared memory pilot service")
    git_cmd(seed, "push", "origin", "main")
    base = git(seed, "rev-parse", "HEAD")
    a, b = root / "anna", root / "boris"
    for path, branch in ((a, "feat/catalog"), (b, "fix/retries")):
        git_cmd(root, "clone", str(origin), str(path))
        git_cmd(path, "switch", "-c", branch)

    def call(op, **kw):
        return rpc(op, p=project, **kw)

    call(
        "add_milestone",
        key="M-01",
        goal="Improve catalog and retry handling",
        acceptance="Catalog retains first-seen order and retry count includes the initial attempt",
    )
    for id, title, acceptance in [
        ("T-001", "Test sorted deduplication", "Preserve first-seen order"),
        ("T-002", "Fix retry counting", "0 retries means 1 attempt; 2 means 3"),
    ]:
        call("add_task", key=id, parent="M-01", title=title, acceptance=acceptance)
    call(
        "publish",
        key="ADR-01",
        expected=0,
        kind="adr",
        disposition="accepted",
        approval_ref="Accepted pilot fixture contract M-01",
        approver="fixture owner",
        scope="project",
        branch="",
        body="Catalog keys preserve first-seen order.",
        source="Accepted pilot fixture contract M-01",
        revision=base,
        author="team",
    )
    run_a, run_b = str(uuid4()), str(uuid4())

    def start(args):
        task, run, engineer, repo = args
        return call(
            "claim",
            task_key=task,
            run_key=run,
            expected=1,
            engineer=engineer,
            branch=git(repo, "branch", "--show-current"),
            revision=base,
        )

    with ThreadPoolExecutor(2) as pool:
        assert list(
            pool.map(start, [("T-001", run_a, "Anna", a), ("T-002", run_b, "Boris", b)])
        ) == [2, 2]
    # The input order is significant; the proposed optimization must preserve it.
    order = 'from catalog import catalog_keys; assert catalog_keys(["b","a","b"]) == ["b","a"]'
    checks = {"catalog_control": check(a, order, 0)}
    (a / "catalog.py").write_text(
        "def catalog_keys(items):\n    return sorted(set(items))\n"
    )
    checks["catalog_candidate"] = check(a, order, 1)
    git_cmd(a, "add", "catalog.py")
    git_cmd(a, "commit", "-m", "Record rejected sorted deduplication experiment")
    revision_a = git(a, "rev-parse", "HEAD")
    call(
        "publish",
        key="EXP-01",
        expected=0,
        kind="experiment",
        disposition="rejected",
        scope="branch",
        branch="feat/catalog",
        body="Rejected sorted(set(items)): it returns a,b instead of b,a. First-seen order is required.",
        source=f"python -c '{order}'; baseline exit 0, candidate exit 1",
        revision=revision_a,
        author="Anna",
    )
    blocked = {
        "run_key": run_a,
        "event_key": str(uuid4()),
        "expected": 2,
        "state": "blocked",
        "detail": "Rejected sorted-set hypothesis; order regression reproduced.",
        "next_step": "Try order-preserving deduplication; retain the first-seen order check.",
        "verification": "Order assertion: baseline exit 0, candidate exit 1.",
        "revision": revision_a,
        "dirty": False,
    }
    assert call("checkpoint", **blocked) == 3
    assert call("checkpoint", **blocked) == 3
    retries = "from retries import attempts; assert attempts(0)==1 and attempts(2)==3"
    checks["retry_control"] = check(b, retries, 1)
    (b / "retries.py").write_text("def attempts(retries):\n    return retries + 1\n")
    checks["retry_candidate"] = check(b, retries, 0)
    git_cmd(b, "add", "retries.py")
    git_cmd(b, "commit", "-m", "Count the initial attempt in the retry budget")
    git_cmd(b, "push", "origin", "fix/retries")
    # Simulate the contributor opening the task from a machine without Anna's working tree.
    fresh = root / "resume"
    git_cmd(root, "clone", str(origin), str(fresh))
    missing = context(project, "T-001", fresh)["local_code"]["status"]
    assert missing == "commit_missing_in_this_clone"
    git_cmd(a, "push", "origin", "feat/catalog")
    git_cmd(fresh, "fetch", "origin")
    available = context(project, "T-001", fresh)["local_code"]["status"]
    assert available == "commit_available_checkout_required"
    git_cmd(fresh, "switch", "--track", "origin/feat/catalog")
    matched = context(project, "T-001", fresh)["local_code"]["status"]
    assert matched == "clean_matching_commit"
    assert [n["id"] for n in context(project, "T-002", b)["knowledge"]] == ["ADR-01"]
    trace = {
        "project": project,
        "workspace": str(root),
        "base": base,
        "run_a": run_a,
        "run_b": run_b,
        "anna_revision": revision_a,
        "boris_revision": git(b, "rev-parse", "HEAD"),
        "checks": checks,
        "availability": [missing, available, matched],
    }
    (root / "evidence.json").write_text(json.dumps(trace, indent=2) + "\n")
    print(json.dumps(trace, indent=2))


if __name__ == "__main__":
    prepare()
