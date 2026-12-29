"""Client installed in disposable Atlas clones. The relay forwards each call to PostgREST."""

import argparse
import json
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4

cfg = json.loads(Path(__file__).with_name(".atlas-memory.json").read_text())
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument(
    "command",
    choices=[
        "index",
        "milestone",
        "get",
        "search",
        "context",
        "start",
        "finish",
        "publish",
        "history",
    ],
)
parser.add_argument("value", nargs="?", default="")
parser.add_argument("--version", type=int)
parser.add_argument("--kind", choices=["adr", "experiment"])
parser.add_argument("--status")
parser.add_argument("--source")
parser.add_argument("--body")
parser.add_argument("--approval-ref")
parser.add_argument("--approver")
args = parser.parse_args()
p, cmd, q = cfg["project"], args.command, args.value


def git(*argv):
    return subprocess.check_output(["git", *argv], text=True).strip()


def request(path, query, payload=None):
    url = cfg["url"] + "/" + path + "?" + urlencode(query)
    req = Request(
        url,
        json.dumps(payload).encode() if payload is not None else None,
        {"Content-Type": "application/json"},
    )
    try:
        with urlopen(req, timeout=12) as res:
            return json.load(res)
    except HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code}: {exc.read().decode()}")


branch = git("branch", "--show-current")
rev = git("rev-parse", "HEAD")


def rpc(name, **kwargs):
    return request("rpc/" + name, {}, dict(p=p, **kwargs))


if cmd == "index":
    value = request(
        "milestones", {"project": "eq." + p, "select": "id,goal", "order": "id"}
    )
elif cmd == "milestone":
    key = "M-" + q.zfill(2) if q.isdigit() else q
    value = {
        "milestone": request("milestones", {"project": "eq." + p, "id": "eq." + key}),
        "tasks": request("tasks", {"project": "eq." + p, "milestone_id": "eq." + key}),
    }
elif cmd in ("search", "get"):
    fields = {"p": p, "on_branch": branch, "include_other_branches": True}
    filters = (
        {"id": "eq." + q}
        if cmd == "get"
        else {
            "body": "ilike.*" + q + "*",
            "select": "id,version,kind,scope,branch,disposition,source",
            "id": "not.like.REG-*",
            "limit": 12,
            "order": "id",
        }
    )
    value = request("rpc/recall", filters, fields)
elif cmd == "history":
    value = request(
        "knowledge_history", {"project": "eq." + p, "id": "eq." + q, "order": "version"}
    )
elif cmd == "context":
    value = rpc("context", task_key=q)
elif cmd == "publish":
    assert (
        args.body
        and args.source
        and args.version is not None
        and args.kind
        and args.status
    )
    is_adr = args.kind == "adr"
    approval = {}
    if is_adr and args.status in {"accepted", "superseded"}:
        if not args.approval_ref or not args.approver:
            parser.error("An ADR decision needs --approval-ref and --approver.")
        approval = {"approval_ref": args.approval_ref, "approver": args.approver}
    value = rpc(
        "publish",
        key=q,
        expected=args.version,
        kind=args.kind,
        disposition=args.status,
        body=args.body,
        scope="project" if is_adr else "branch",
        branch="" if is_adr else branch,
        source=args.source,
        revision=rev,
        author="Atlas Coordinator",
        **approval,
    )
else:
    state = rpc("context", task_key=q)
    if cmd == "start":
        value = rpc(
            "claim",
            task_key=q,
            run_key=str(uuid4()),
            expected=state["task"]["version"],
            engineer="Atlas writer",
            branch=branch,
            revision=rev,
        )
    else:
        assert args.body
        value = rpc(
            "checkpoint",
            run_key=state["run"]["id"],
            event_key=str(uuid4()),
            expected=state["task"]["version"],
            state="done",
            detail=q,
            next_step="",
            verification=args.body,
            revision=rev,
            dirty=bool(git("status", "--porcelain")),
        )
print(json.dumps(value, ensure_ascii=False))
