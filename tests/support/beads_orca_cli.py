"""Disposable subprocess doubles for the local Beads and Orca CLI contracts."""

from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys


class Arguments:
    def __init__(self, values):
        self.values = list(values)

    def flag(self, name):
        if name in self.values:
            self.values.remove(name)
            return True
        return False

    def option(self, name, default=None):
        for index, value in enumerate(self.values):
            if value == name:
                self.values.pop(index)
                return self.values.pop(index)
            if value.startswith(f"{name}="):
                self.values.pop(index)
                return value.split("=", 1)[1]
        return default

    def options(self, name):
        found = []
        while (value := self.option(name)) is not None:
            found.append(value)
        return found

    def command(self):
        return self.values.pop(0)


def repo_for(state, selector):
    if selector.startswith("path:"):
        return next(repo for repo in state["repos"].values() if repo["path"] == selector[5:])
    return state["repos"][selector.removeprefix("id:")]


def worktree_row(repo, path, branch, *, primary=False):
    head = subprocess.check_output(["git", "-C", path, "rev-parse", "HEAD"], text=True).strip()
    return {"id": f"{repo['id']}::{path}", "repoId": repo["id"], "hostId": "local", "path": str(path),
            "branch": f"refs/heads/{branch}", "head": head, "isMainWorktree": primary}


def orca_receipt(state, args, effect, flag, id_field):
    replay_id = args.option(flag)
    invocation = {"cwd": str(Path.cwd()), "args": list(args.values)}
    receipts = state["receipts"]
    if state["faults"].pop(f"receipt_{effect}", False):
        receipt_id = f"safe-{effect}-1"
        receipts[effect] = {"id": receipt_id, "invocation": invocation, "replays": []}
        return {"error": {"code": "connection_interrupted", "message": "Original request pending",
                          "data": {"retrySafe": True, id_field: receipt_id}}}, 1
    if replay_id is None:
        return None
    receipt = receipts.get(effect)
    if receipt is not None:
        receipt["replays"].append({"id": replay_id, **invocation})
        if (replay_id == receipt["id"] and invocation == receipt["invocation"]
                and not state["faults"].get(f"expire_{effect}")):
            if "result" in receipt:
                return receipt["result"], None
            return None
    return {"error": {"code": "retry_not_replayable", "message": "Receipt unavailable"}}, 1


def chat_send_result(session, request, delivery, *, replayed):
    return {
        "status": "accepted",
        "receipt": {
            "v": 1,
            "kind": "chat",
            "orcaSessionId": session,
            "requestId": request,
            "delivery": delivery,
            "chat": {"sessionId": session},
        },
        "mutation": {"requestId": request, "replayed": replayed},
    }


def orca(state, args):
    args.option("--environment")
    command = args.command()
    if command in {"--version", "version"}:
        return "1.4.304", None
    if command == "status":
        return {
            "app": {"running": True, "pid": state.get("orca_pid", 101)},
            "runtime": {"state": "ready", "appVersion": "1.4.304",
                        "runtimeId": state.get("orca_runtime_id", "test-orca-runtime")},
            "graph": {"state": "ready"},
            "target": {"kind": "local"},
        }, None
    subcommand = args.command()
    if (command, subcommand) == ("agent", "installed"):
        return {"agents": [{"id": "codex", "name": "Codex", "default": True},
                           {"id": "claude", "name": "Claude Code"}]}, None
    if (command, subcommand) == ("repo", "list"):
        return {"repos": list(state["repos"].values())}, None
    if (command, subcommand) == ("repo", "show"):
        selector = args.option("--repo")
        try:
            return {"repo": repo_for(state, selector)}, None
        except (KeyError, StopIteration):
            return {"error": {"code": "not_found", "message": "Orca repository not registered"}}, 1
    if command == "worktree" and subcommand in {"list", "ps"}:
        repo_selector = args.option("--repo")
        repos = [repo_for(state, repo_selector)] if repo_selector else state["repos"].values()
        rows = [worktree_row(repo, repo["path"], "main", primary=True) for repo in repos]
        rows.extend(item for item in state["worktrees"].values()
                    if any(repo["id"] == item["repoId"] for repo in repos))
        return {"worktrees": rows, "totalCount": len(rows), "truncated": False,
                "hostScope": {"hostIds": ["local"], "omittedHostIds": []}}, None
    if (command, subcommand) == ("worktree", "show"):
        selector = args.option("--worktree").removeprefix("id:")
        return {"worktree": state["worktrees"][selector]}, None
    if (command, subcommand) == ("worktree", "create"):
        response = orca_receipt(state, args, "create", "--retry-request", "requestId")
        if response is not None:
            return response
        repo = repo_for(state, args.option("--repo"))
        requested_branch = args.option("--branch")
        name = args.option("--name")
        base = args.option("--base-branch", "main")
        branch = requested_branch or name
        path = Path(repo["path"]).parent / "worktrees" / repo["id"] / branch
        suffix = 2
        while path.exists():
            branch = f"{requested_branch or name}-{suffix}"
            path = Path(repo["path"]).parent / "worktrees" / repo["id"] / branch
            suffix += 1
        path.parent.mkdir(parents=True, exist_ok=True)
        created = subprocess.run(["git", "-C", repo["path"], "worktree", "add", "--quiet",
                                  "-b", branch, path, base], text=True, capture_output=True)
        if created.returncode:
            return {"error": {"code": "create_failed", "message": created.stderr}}, 1
        row = worktree_row(repo, path, branch)
        row["displayName"] = name
        state["worktrees"][row["id"]] = row
        result = {"worktree": row}
        if "create" in state["receipts"]:
            state["receipts"]["create"]["result"] = result
        return result, "create"
    if (command, subcommand) == ("agent", "list"):
        selector = args.option("--worktree", "").removeprefix("id:")
        agents = [item for item in state.get("agents", [])
                  if not selector or selector == item["worktreeId"]]
        return {"agents": agents, "truncated": False,
                "hostScope": {"hostIds": ["local"], "omittedHostIds": []}}, None
    if (command, subcommand) in {("agent", "show"), ("agent", "send")}:
        selector = (args.option("--id") or args.command()).removeprefix("orca_session_id:")
        places = [item for item in state.get("agents", []) if selector == item["orcaSessionId"]]
        if len(places) != 1:
            return {"error": {"code": "not_found", "message": "Chat session unavailable"}}, 1
        if subcommand == "show":
            return {"orcaSessionId": selector, "kind": "chat", "places": places}, None
        message = args.option("--text") or args.command()
        sends = state.setdefault("sends", [])
        request = args.option("--retry-request")
        if request is not None:
            previous = next((send for send in sends if send["requestId"] == request), None)
            if previous is None or (previous["recipient"], previous["text"]) != (selector, message):
                return {"error": {"code": "retry_not_replayable", "message": "Unknown send receipt"}}, 1
            return chat_send_result(selector, request, previous["delivery"], replayed=True), None
        request = f"test-send-{len(sends) + 1}"
        delivery = "admitted_queued" if places[0]["state"] == "working" else "admitted_submitted"
        sends.append({"recipient": selector, "text": message, "requestId": request, "delivery": delivery})
        return chat_send_result(selector, request, delivery, replayed=False), "send"
    if (command, subcommand) == ("terminal", "list"):
        return {"terminals": []}, None
    if (command, subcommand) == ("agent", "launch"):
        response = orca_receipt(state, args, "launch", "--retry-launch", "operationId")
        if response is not None:
            return response
        selector = args.option("--worktree").removeprefix("id:")
        row = state["worktrees"].get(selector)
        if row is None:
            row = next(item for item in state["worktrees"].values() if item["path"] == selector.removeprefix("path:"))
        number = len(state["launches"]) + 1
        launch = {"worktree": row["id"], "prompt": args.option("--prompt"),
                  "agent": args.option("--agent"),
                  "model": args.option("--model"), "effort": args.option("--effort"),
                  "prepared": (Path(row["path"]) / ".enki/tasks.py").is_file()}
        surface = args.option("--surface")
        if surface is not None:
            launch["surface"] = surface
        state["launches"].append(launch)
        receipt = state["receipts"].get("launch")
        result = {"worktreeId": row["id"], "operationId": receipt["id"] if receipt else f"test-operation-{number}",
                  "outcome": {"kind": "terminal", "handle": f"test-terminal-{number}"}}
        if surface == "chat" and not state["faults"].pop("chat_fallback", False):
            session = f"test-chat-{number}"
            result["outcome"] = {"kind": "structured", "sessionId": session,
                                 "handle": f"structured-agent-session-{session}"}
            state.setdefault("agents", []).append({"agent": launch["agent"], "kind": "chat",
                                                  "orcaSessionId": session, "worktreeId": row["id"],
                                                  "hostId": "local", "state": "waiting"})
        if receipt is not None:
            receipt["result"] = result
        return result, "launch"
    raise ValueError(f"Unsupported Orca request: {command} {subcommand} {args.values}")


def ready_cards(state, labels, excluded):
    return [card for card in state["cards"].values()
            if card["status"] == "open" and not card.get("assignee")
            and set(labels) <= set(card["labels"])
            and not set(excluded).intersection(card["labels"])
            and all(state["cards"][item]["status"] == "closed" for item in card.get("blockers", []))]


def beads(state, args):
    actor = args.option("--actor", "fixture-user")
    tracker = args.option("-C") or args.option("--directory") or str(Path.cwd())
    args.flag("--sandbox")
    command = args.command()
    if command in {"version", "--version"}:
        return "bd version 1.3.2", None
    if Path(tracker) != Path(state["tracker"]):
        return {"error": "No Beads project in the selected directory"}, 1
    database = str(Path(tracker) / ".beads/dolt")
    if command == "where":
        return {"path": str(Path(tracker) / ".beads"), "database_path": database, "schema_version": 1}, None
    if command == "info":
        return {"database_path": database, "mode": "standalone", "issue_count": len(state["cards"]),
                "config": {"dolt_backend": "embedded"}, "schema_version": 1}, None
    if command == "status":
        return {"schema_version": 1, "summary": {"total_issues": len(state["cards"])}}, None
    if command == "dolt" and args.values == ["remote", "list"]:
        return [], None
    if command == "dolt" and args.values == ["show", "--readonly"]:
        return state["dolt"], None
    if command == "ready":
        labels = [*args.options("--label"), *args.options("-l")]
        excluded = args.options("--exclude-label")
        limit = args.option("--limit")
        cards = ready_cards(state, labels, excluded)
        if args.flag("--claim") and cards:
            card = cards[0]
            card.update(status="in_progress", assignee=actor)
            return [card], "claim"
        return cards[:int(limit)] if limit else cards, None
    if command == "list":
        assignee = args.option("--assignee")
        status = args.option("--status")
        return [card for card in state["cards"].values()
                if (assignee is None or card.get("assignee") == assignee)
                and (status is None or card["status"] in status.split(","))], None
    if command == "show":
        return [state["cards"][args.command()]], None
    if command == "update":
        card = state["cards"][args.command()]
        expected_assignee = args.option("--if-assignee")
        expected_status = args.option("--if-status")
        status = args.option("--status")
        if state["faults"].pop("reassign_on_update", False):
            card["assignee"] = "different-owner"
        if card.get("assignee") != expected_assignee or card["status"] != expected_status:
            return {"error": "Beads conditional update precondition failed"}, 13
        card["status"] = status
        notes = args.option("--append-notes") or args.option("--notes")
        if notes:
            card["notes"] = "\n".join(filter(None, (card.get("notes"), notes)))
        for entry in args.options("--set-metadata"):
            key, value = entry.split("=", 1)
            card.setdefault("metadata", {})[key] = value
        return [card], "update"
    raise ValueError(f"Unsupported Beads request: {command} {args.values}")


def main():
    fixture = Path(os.environ["ENKI_TEST_BEADS_ORCA_STATE"])
    tool = Path(sys.argv[0]).name
    args = Arguments(sys.argv[1:])
    args.flag("--json")
    with fixture.open("r+") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        raw = stream.read()
        state = json.loads(raw)
        result, effect = (beads if tool == "bd" else orca)(state, args)
        lost = isinstance(effect, str) and state["faults"].pop(f"lose_{effect}", False)
        updated = json.dumps(state, sort_keys=True)
        if updated != raw:
            stream.seek(0)
            stream.write(updated)
            stream.truncate()
        if lost:
            print("Local command connection ended before a receipt was returned", file=sys.stderr)
            return 1
        if isinstance(result, str):
            print(result)
        elif tool == "orca":
            print(json.dumps({"ok": False, **result} if isinstance(effect, int)
                             else {"ok": True, "result": result}))
        else:
            print(json.dumps(result))
        return effect if isinstance(effect, int) else 0


if __name__ == "__main__":
    sys.exit(main())
