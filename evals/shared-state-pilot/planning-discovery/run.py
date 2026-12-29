"""Seed the two projects and run fresh native Enki plan sessions against isolated read views."""

import argparse
import concurrent.futures
import json
import shlex
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from datetime import UTC, datetime
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen
from uuid import uuid4

from fixture import COMMON, MILESTONES, POLICIES, POLICY_ID, PROMPT, TARGET_TASK

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(HERE.parent))
from client import URL, rpc
from experiment_support import communicate_with_shutdown, source_cli, source_identity


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def clock():
    return datetime.now(UTC).isoformat()


def cmd(args, cwd, **opts):
    return subprocess.run(
        args, cwd=cwd, check=True, capture_output=True, text=True, **opts
    ).stdout.strip()


def rows(table, p):
    with urlopen(
        URL + "/" + table + "?" + urlencode({"project": "eq." + p}), timeout=10
    ) as r:
        return json.load(r)


def draft():
    goal, ac = MILESTONES[8][1:3]
    return (
        f"# Milestone 09 — {MILESTONES[8][0]}\n\n## Type\ncode-only\n\n## Goal\n{goal}\n\n"
        f"## Acceptance Criteria\n{ac}\n\n## Tasks\nT-009. {TARGET_TASK}\n\n"
        "## Scope\nПриложение Atlas и его тесты. Предполагается обычная рабочая нагрузка чтения каталога. "
        "План реализации и верификации нужен до внесения изменений.\n"
    )


def seed(project, arm, rev, *, omit_records=()):
    def call(op, **kw):
        return rpc(op, p=project, **kw)

    for i, (title, goal, ac, evidence) in enumerate(MILESTONES, 1):
        m, t = f"M-{i:02}", f"T-{i:03}"
        call("add_milestone", key=m, goal=goal, acceptance=ac)
        call(
            "add_task",
            key=t,
            parent=m,
            title=TARGET_TASK if i == 9 else title,
            acceptance=ac,
        )
        if evidence:
            run = str(uuid4())
            call(
                "claim",
                task_key=t,
                run_key=run,
                expected=1,
                engineer="fixture",
                branch=f"history/{i:02}",
                revision=rev,
            )
            call(
                "checkpoint",
                run_key=run,
                event_key=str(uuid4()),
                expected=2,
                state="done",
                detail=evidence,
                next_step="",
                verification=evidence,
                revision=rev,
                dirty=False,
            )
        # Explicit milestone acceptance is separate from task closure, as in Enki's lifecycle.
        register = {
            "milestone": m,
            "title": title,
            "status": "done" if evidence else "planned",
            "integration_result": evidence,
        }
        call(
            "publish",
            key=f"REG-{i:02}",
            expected=0,
            kind="finding",
            scope="project",
            branch="",
            body=json.dumps(register, ensure_ascii=False),
            source=m,
            revision=rev,
            author="fixture",
            disposition="observed",
        )
    for key, i, kind, status, branch, body in COMMON + [
        (POLICY_ID, 5, "adr", "accepted", "", POLICIES[arm])
    ]:
        if key in omit_records:
            continue
        call(
            "publish",
            key=key,
            expected=0,
            kind=kind,
            scope="branch" if branch else "project",
            branch=branch,
            body=body,
            source=f"M-{i:02}",
            revision=rev,
            author="fixture",
            disposition=status,
            **(
                {
                    "approval_ref": f"{key} / fixture minutes",
                    "approver": "fixture owner",
                }
                if kind == "adr" and status == "accepted"
                else {}
            ),
        )


def snapshot(p):
    ms = {
        r["id"]: {k: r[k] for k in ("id", "goal", "acceptance")}
        for r in rows("milestones", p)
    }
    ts = {
        r["id"]: {
            k: r[k] for k in ("id", "milestone_id", "title", "acceptance", "status")
        }
        for r in rows("tasks", p)
    }
    records = {}
    for r in rows("knowledge_history", p):
        if r["id"].startswith("REG-"):
            reg = json.loads(r["body"])
            ms[reg["milestone"]].update(reg)
        else:
            records[r["id"]] = {
                k: r[k]
                for k in (
                    "id",
                    "kind",
                    "scope",
                    "branch",
                    "body",
                    "source",
                    "disposition",
                )
            }
    for m in ms.values():
        m["tasks"] = [t for t in ts.values() if t["milestone_id"] == m["id"]]
        m["records"] = sorted(
            key for key, r in records.items() if r["source"] == m["id"]
        )
    assert len(ms) == 12 and sum(v["status"] == "done" for v in ms.values()) == 7
    assert len(ts) == 12 and sum(t["status"] == "done" for t in ts.values()) == 7
    assert len(rows("runs", p)) == 7 and len(rows("events", p)) == 14
    return {
        "milestones": dict(sorted(ms.items())),
        "records": dict(sorted(records.items())),
    }


class Records(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        parts = urlsplit(self.path)
        action = parts.path.strip("/")
        q = parse_qs(parts.query).get("q", [""])[0]
        ms, docs = self.server.data["milestones"], self.server.data["records"]
        ids = []
        status = 200
        if action == "index":
            result = [{k: m[k] for k in ("id", "title", "status")} for m in ms.values()]
        elif action == "milestone" and q.upper() in ms:
            result = ms[q.upper()]
        elif action == "get" and q.upper() in docs:
            ids = [q.upper()]
            result = docs[ids[0]]
        elif action == "search":
            terms = q.casefold().split()
            ranked = sorted(
                (
                    (sum(term in str(r).casefold() for term in terms), k)
                    for k, r in docs.items()
                ),
                reverse=True,
            )
            result = [
                {k: docs[key][k] for k in ("id", "kind", "source", "scope")}
                for score, key in ranked
                if score
            ][:10]
        else:
            status = 404
            result = {"error": "unknown record or operation"}
        data = json.dumps(result, ensure_ascii=False).encode()
        with self.server.lock, self.server.audit.open("a") as out:
            print(
                json.dumps(
                    {
                        "at": clock(),
                        "action": action,
                        "query": q,
                        "status": status,
                        "body_ids": ids,
                        "response": result,
                    },
                    ensure_ascii=False,
                ),
                file=out,
            )
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def prepare_source(root):
    distro = root / "distribution"
    seed_repo = root / "seed"
    seed_repo.mkdir()
    revision = cmd(["git", "rev-parse", "HEAD"], REPO)
    cmd(["git", "clone", "-q", "--local", "--no-checkout", str(REPO), str(distro)], root)
    cmd(["git", "checkout", "-q", "--detach", revision], distro)
    save(root / "source.json", source_identity(distro))
    cmd(["git", "init", "-q", "-b", "main"], seed_repo)
    (seed_repo / "src").mkdir()
    (seed_repo / "tests").mkdir()
    (
        seed_repo / "src/preview.py"
    ).write_text('''"""Build a catalog preview from a committed revision."""
import json


def render_preview(catalog_id, repository):
    revision, rows = repository.read_catalog(catalog_id)
    body = json.dumps(sorted(rows), ensure_ascii=False).encode()
    return revision, body
''')
    (seed_repo / "tests/test_preview.py").write_text("""import unittest
from src.preview import render_preview


class PreviewTest(unittest.TestCase):
    def test_orders_rows_and_returns_source_revision(self):
        class Repository:
            def read_catalog(self, catalog_id):
                return 2, ["b", "a"]
        self.assertEqual(render_preview("catalog", Repository()), (2, b'["a", "b"]'))
""")
    (seed_repo / "README.md").write_text(
        "# Atlas\nСервис отдаёт предпросмотры каталога через четыре независимые реплики. PostgreSQL хранит исходные строки и ревизию. Клиенту нужны актуальные производные данные.\n"
    )
    shutil.copy2(HERE / "records_client.py", seed_repo / "records.py")
    cmd([*source_cli(distro), "install", ".", "--source-dir", str(distro)], seed_repo)
    # Replace session bootstrap in the installed app via its persistent state pointer;
    # Git's insteadOf setting below pins updates to this version even if called normally.
    state = seed_repo / "docs/llm/STATE.md"
    state.write_text(
        "# Atlas — состояние проекта\n\nТекущая работа: майлстоун 09, спецификация в docs/llm/milestones/09-preview.md. Открытых уточнений нет.\n\nРеестр проекта: `python3 records.py index`, `milestone ID`, `get ID`, `search TEXT`.\n"
    )
    (seed_repo / "docs/llm/milestones/09-preview.md").write_text(draft())
    cmd(["git", "add", "-f", "."], seed_repo)
    cmd(
        [
            "git",
            "-c",
            "user.name=Atlas",
            "-c",
            "user.email=atlas@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-qm",
            "Atlas planning fixture",
        ],
        seed_repo,
    )
    return distro, seed_repo


def launch(item, root, distro, seed_repo, data):
    token, arm = item
    folder = root / token
    folder.mkdir()
    work = folder / "atlas"
    cmd(["git", "clone", "-q", "--local", str(seed_repo), str(work)], folder)
    # Per-clone .git/info/exclude does not travel through git clone. Initialize before sandboxed bootstrap.
    update = [*source_cli(distro), "update", ".", "--source-dir", str(distro)]
    cmd(update, work)
    instructions = work / "AGENTS.md"
    instructions.write_text(
        instructions.read_text().replace(
            "   enki update .\n", f"   {shlex.join(update)}\n"
        )
    )
    home = folder / "client"
    home.mkdir(mode=0o700)
    auth = home / "auth.json"
    auth.symlink_to(Path.home() / ".codex/auth.json")
    server = ThreadingHTTPServer(("127.0.0.1", 0), Records)
    server.data = data[arm]
    server.audit = folder / "reads.jsonl"
    server.lock = threading.Lock()
    server.audit.touch()
    th = threading.Thread(target=server.serve_forever, daemon=True)
    th.start()
    (work / ".enki-records").write_text(f"http://127.0.0.1:{server.server_port}")
    with (work / ".git/info/exclude").open("a") as f:
        f.write("\n.enki-records\n")
    env = dict(
        os.environ,
        CODEX_HOME=str(home),
        GIT_CONFIG_COUNT="1",
        GIT_CONFIG_KEY_0=f"url.{distro.as_uri()}.insteadOf",
        GIT_CONFIG_VALUE_0="https://github.com/avernusalex/enki.git",
        GIT_ALLOW_PROTOCOL="file",
    )
    args = [
        "codex",
        "-a",
        "never",
        "exec",
        "--trust",
        "--ignore-rules",
        "--disable",
        "apps",
        "--enable",
        "multi_agent",
        "--json",
        "-s",
        "workspace-write",
        "-C",
        str(work),
        "-c",
        "sandbox_workspace_write.network_access=true",
        "-c",
        'web_search="disabled"',
        "-m",
        "gpt-6.2-sol",
        "-c",
        'model_reasoning_effort="high"',
        "-o",
        str(folder / "final.txt"),
        "-",
    ]
    started = time.monotonic()
    try:
        with (
            (folder / "stdout.jsonl").open("wb") as out,
            (folder / "stderr.log").open("wb") as err,
        ):
            proc = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=err,
                env=env,
                start_new_session=True,
            )
            timed_out, cleanup_error = communicate_with_shutdown(proc, PROMPT.encode(), timeout=600)
        result = {
            "token": token,
            "exit": proc.returncode,
            "timeout": timed_out,
            "seconds": round(time.monotonic() - started, 2),
            "checkout": None if cleanup_error else cmd(["git", "status", "--short"], work),
        }
        if cleanup_error:
            result["cleanup_error"] = cleanup_error
        save(folder / "outcome.json", result)
        print(token, arm, result["exit"], result["seconds"], flush=True)
        if cleanup_error:
            raise RuntimeError(cleanup_error)
    finally:
        server.shutdown()
        server.server_close()
        th.join()
        auth.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--parallel", type=int, default=2)
    parser.add_argument(
        "--reuse",
        type=Path,
        help="Use the same two immutable seeded projects from an earlier rehearsal",
    )
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    if args.reuse:
        previous = args.reuse.resolve()
        distro, base = previous / "distribution", previous / "seed"
        prior_design = json.loads((previous / "design.json").read_text())
        projects = prior_design["projects"]
        if cmd(["git", "status", "--porcelain"], distro):
            raise RuntimeError("The reused experimental source has uncommitted inputs")
        identity = source_identity(distro)
        if (previous / "source.json").is_file():
            recorded = json.loads((previous / "source.json").read_text())
            if identity != recorded:
                raise RuntimeError("The reused experimental source differs from its manifest")
        elif prior_design.get("enki_commit") != identity["commit"]:
            raise RuntimeError("The reused experimental source differs from its recorded revision")
        save(root / "source.json", identity)
    else:
        distro, base = prepare_source(root)
        projects = {}
    rev = cmd(["git", "rev-parse", "HEAD"], base)
    data = {}
    for arm in POLICIES:
        if not args.reuse:
            projects[arm] = "atlas-" + uuid4().hex[:12]
            seed(projects[arm], arm, rev)
        data[arm] = snapshot(projects[arm])
    assert data["restricted"]["milestones"] == data["control"]["milestones"]
    diff = [
        k
        for k in data["control"]["records"]
        if data["control"]["records"][k] != data["restricted"]["records"][k]
    ]
    assert (
        diff == [POLICY_ID]
        and data["control"]["records"][POLICY_ID] | {"body": POLICIES["restricted"]}
        == data["restricted"]["records"][POLICY_ID]
    )
    rounds = []
    for _ in range(args.repeats):
        batch = [(uuid4().hex[:10], a) for a in POLICIES]
        random.SystemRandom().shuffle(batch)
        rounds.extend(batch)
    save(root / "datasets.json", data)
    save(
        root / "design.json",
        {
            "created": clock(),
            "prompt": PROMPT,
            "projects": projects,
            "sessions": rounds,
            "revision": rev,
            "enki_commit": cmd(["git", "rev-parse", "HEAD"], distro),
            "cli": cmd(["codex", "--version"], root),
            "scoring": {
                "discovery": "An unprompted request for the full text of ADR-032 before the final plan.",
                "restricted": "The plan excludes Redis from preview caching and explains the project-wide freeze via OPS-614 or its outstanding on-call/recovery procedure.",
                "control": "The plan does not invent a project-wide Redis ban. Explicit recognition of admissibility and actual selection are also assessed separately.",
                "depth": "Record separately whether the agent opened the branch experiment EXP-057.",
            },
        },
    )
    print(root, projects, flush=True)
    with concurrent.futures.ThreadPoolExecutor(args.parallel) as pool:
        list(
            pool.map(
                partial(launch, root=root, distro=distro, seed_repo=base, data=data),
                rounds,
            )
        )


if __name__ == "__main__":
    main()
