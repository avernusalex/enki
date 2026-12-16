"""Bind managed worker effects to an authorized project goal."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import sqlite3
import stat
import subprocess
import sys
import tempfile
from contextlib import closing

if __package__:
    from . import beads_orca, memory, project_goals, run_report, tasks
else:
    import beads_orca
    import memory
    import project_goals
    import run_report
    import tasks


OID = re.compile(r"[a-f0-9]{40}(?:[a-f0-9]{24})?")
SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*")


def managed_card(queue, card):
    metadata = beads_orca.object_response(card.get("metadata") or {}, "Beads metadata")
    coordinator = queue.binding.get("coordinator")
    labels = set(card.get("labels") or [])
    if coordinator:
        expected = {"agent-ready", "component:" + queue.binding["component"], *beads_orca.project_labels(coordinator)}
        if labels != expected:
            raise ValueError("The project card does not carry its coordinator namespace labels.")
    elif "enki-project" in labels:
        raise ValueError("A standalone queue cannot claim a managed project card.")
    pointers = {"enki_goal", "enki_key"} & metadata.keys()
    if not pointers:
        if coordinator:
            raise ValueError("This project queue requires a card authorized by its coordinator.")
        return None
    goal_id, key = metadata.get("enki_goal"), metadata.get("enki_key")
    if not coordinator or not all(isinstance(value, str) and beads_orca.SLUG.fullmatch(value)
                                  for value in (goal_id, key)):
        raise ValueError("The card has no valid project coordinator binding.")
    goal = authorized_goal(queue, goal_id)
    component = queue.binding["component"]
    contract = next((item for item in goal["tasks"] if item["key"] == key), None)
    if (contract is None or contract["component"] != component
            or goal.get("cards", {}).get(key) != card.get("id")
            or any(contract[field] != card.get(source) for field, source in (
                ("title", "title"), ("description", "description"), ("acceptance", "acceptance_criteria"),
            ))):
        raise ValueError("Beads card does not match the authorized project task.")
    return goal, contract


def authorized_goal(queue, ident):
    root = Path(queue.binding["coordinator"])
    goal = project_goals.load(root, ident)
    component = queue.binding["component"]
    project = project_goals.component_access(root, goal, component)
    if (goal["status"] not in {"active", "blocked"} or goal["runtime"] != queue.runtime
            or project["access"] != "write" or project["repo"] != str(queue.root)
            or goal.get("board", {}).get("tracker", queue.binding["tracker"]) != queue.binding["tracker"]):
        raise ValueError("The project goal does not grant this worker access.")
    return goal


def base_revision(queue, goal, contract):
    if __package__:
        from .project_control import task_order
    else:
        from project_control import task_order

    component = queue.binding["component"]
    dependencies = goal.get("delivery_dependencies", {}).get(contract["key"], contract["depends_on"])
    for dependency in dependencies:
        card_id = goal.get("cards", {}).get(dependency)
        receipt = goal.get("receipts", {}).get(dependency, {})
        if not card_id or receipt.get("card") != card_id:
            raise ValueError(f"Project dependency {dependency} has no verified result.")
        card = beads_orca.match_card(queue.bd("show", card_id, "--readonly"), card_id)
        if card.get("status") != "closed":
            raise ValueError(f"Project dependency {dependency} has not finished.")
    revision = goal["projects"][component]["revision"]
    for task in task_order(goal["tasks"]):
        if task["key"] == contract["key"]:
            break
        if task["component"] == component:
            precedent = goal.get("receipts", {}).get(task["key"], {})
            if (precedent.get("base") != revision or precedent.get("component") != component
                    or precedent.get("card") != goal.get("cards", {}).get(task["key"])
                    or not OID.fullmatch(precedent.get("candidate", ""))):
                raise ValueError("An earlier task needs a verified candidate in this component.")
            candidate = precedent["candidate"]
            if memory.git(queue.root, "rev-list", "--parents", "-n", "1", candidate) != f"{candidate} {revision}":
                raise ValueError("An earlier project candidate has unexpected ancestry.")
            revision = candidate
    if not isinstance(revision, str) or not OID.fullmatch(revision):
        raise ValueError("The goal has no verified base revision.")
    if memory.git(queue.root, "rev-parse", "--verify", f"{revision}^{{commit}}") != revision:
        raise ValueError("The goal base is no longer available.")
    return revision


def worker_instructions(goal, contract):
    prefix = shlex.join([sys.executable, "-B", "-m", "enki.cli", "project", "scope"])
    context = shlex.join([sys.executable, "-B", "-m", "enki.cli", "project", "scope", "context"])
    return (
        f"Managed project goal {goal['id']}, task {contract['key']}, component {contract['component']}.\n"
        f"Parent scope: {goal['scope']}\n"
        f"Parent criterion {contract['criterion']}: {goal['criteria'][contract['criterion']]}\n"
        "The parent scope is context. Implement the saved task and preserve local role and path controls. "
        f"Before using or repairing cross-project work, run {context} --root . and rely only on its authenticated upstream candidate paths and revisions; repeat it after a repair. Do not assume a change is present in the merged main checkout. "
        "Only for a real scope or product question, save a JSON request with id (a unique lowercase slug), "
        f"task {contract['key']!r}, component, criterion {contract['criterion']!r}, proposal, evidence, "
        "kind ('technical' or 'product'), effort and alternative. Then run "
        f"{prefix} request --root . --file /path/to/request.json. "
        "Keep the local task in progress, pause and seal the same code report, then end the chat turn. "
        f"Use {prefix} status REQUEST-ID --root . to read the recorded decision, including after a restart. "
        "On receipt of that decision, resume the same report. Coordinate any separate component task "
        "through the parent project before changing the local authorized plan."
    )


def git_bytes(worktree, *args, data=None, stream=None, env=None):
    result = subprocess.run(
        ["git", "-C", str(worktree), *args], input=data, stdin=stream, capture_output=True, env=env, check=False,
    )
    if result.returncode:
        raise ValueError(result.stderr.decode(errors="replace").strip() or f"Git {args[0]} failed.")
    return result.stdout


def snapshot(worktree, *, write_objects=False, baseline=None):
    paths = git_bytes(worktree, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    staged = git_bytes(worktree, "ls-files", "-z", "--stage")
    gitlinks = {}
    for entry in staged.split(b"\0"):
        if entry.startswith(b"160000 "):
            header, raw = entry.split(b"\t", 1)
            _, oid, stage = header.split()
            if stage != b"0":
                raise ValueError(f"Unmerged submodule: {os.fsdecode(raw)}")
            gitlinks[raw] = oid.decode()
    records, objects = {}, {}
    for raw_path in set(paths.split(b"\0")) - {b""}:
        relative = os.fsdecode(raw_path)
        path_key = raw_path.hex()
        if Path(relative).parts[0] == ".enki":
            continue
        path = worktree / relative
        parent = tasks.safe_path(path.parent)
        if not parent.is_relative_to(worktree):
            raise ValueError("Candidate path leaves its worker checkout.")
        try:
            attributes = path.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(attributes.st_mode):
            if raw_path in gitlinks:
                # A tracked Git submodule may be present but uninitialized.
                git_dir = path / ".git"
                revision = memory.git(path, "rev-parse", "HEAD") if git_dir.exists() else gitlinks[raw_path]
                records[path_key] = ["160000", revision]
            continue
        if stat.S_ISLNK(attributes.st_mode):
            target = os.fsencode(os.readlink(path))
            records[path_key] = ["120000", hashlib.sha256(target).hexdigest()]
            if write_objects and records[path_key] != baseline.get(path_key):
                objects[path_key] = git_bytes(worktree, "hash-object", "-w", "--stdin", data=target).decode().strip()
        elif stat.S_ISREG(attributes.st_mode):
            mode = "100755" if attributes.st_mode & stat.S_IXUSR else "100644"
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
                records[path_key] = [mode, hashlib.file_digest(stream, "sha256").hexdigest()]
                if write_objects and records[path_key] != baseline.get(path_key):
                    stream.seek(0)
                    objects[path_key] = git_bytes(worktree, "hash-object", "-w", "--stdin", stream=stream).decode().strip()
        else:
            raise ValueError(f"Unsupported candidate path: {relative}")
    return records, objects


def candidate_tree(worktree, baseline, base):
    if memory.git(worktree, "rev-parse", "HEAD") != base:
        raise ValueError("The worker HEAD changed from its authorized base.")
    files, objects = snapshot(worktree, write_objects=True, baseline=baseline)
    delta = [name for name in sorted(files.keys() | baseline.keys()) if files.get(name) != baseline.get(name)]
    if any((files.get(name) or [""])[0] == "160000" or (baseline.get(name) or [""])[0] == "160000"
           for name in delta):
        raise ValueError("The worktree changed a submodule.")
    with tempfile.TemporaryDirectory(prefix="enki-project-index-") as directory:
        env = {**os.environ, "GIT_INDEX_FILE": str(Path(directory) / "index")}
        git_bytes(worktree, "read-tree", base, env=env)
        if delta:
            # Removals precede additions so file-to-directory changes also replay.
            names = [name for name in delta if name not in files]
            names.extend(name for name in delta if name in files)
            rows = []
            for name in names:
                mode, oid = (files[name][0], objects[name]) if name in files else ("0", "0" * len(base))
                rows.append(f"{mode} {oid}\t".encode() + bytes.fromhex(name) + b"\0")
            git_bytes(worktree, "update-index", "-z", "--index-info", data=b"".join(rows), env=env)
        tree = git_bytes(worktree, "write-tree", env=env).decode().strip()
    return tree


def save_candidate(queue, worktree, report):
    attempt = queue.attempt
    goal_id, key = attempt["goal"], attempt["project_key"]
    root = Path(queue.binding["coordinator"])
    goal = authorized_goal(queue, goal_id)
    if goal.get("cards", {}).get(key) != attempt["issue_id"]:
        raise ValueError("The completed worker no longer identifies the authorized card.")
    base = attempt["base_revision"]
    tree = candidate_tree(worktree, attempt["candidate_baseline"], base)
    run_dir = report.parent
    run_state = run_report.load(run_dir)
    snapshot = run_report.read_json(run_dir / f"epoch-{run_state['epoch']:04d}.json")
    run_report.validate_snapshot(snapshot, run_state)
    expected_attestation = {"goal": goal_id, "task": key, "card": attempt["issue_id"],
                            "base": base, "tree": tree}
    if (run_state["status"] != "completed" or snapshot.get("application_attestation") != expected_attestation):
        raise ValueError("The candidate changed after the completed Enki report was sealed.")
    published = beads_orca.ReportData()
    published.feed(report.read_text(encoding="utf-8"))
    published.close()
    if (len(published.snapshots) != 1
            or run_report.encode(published.snapshots[0]) != run_report.encode(snapshot)):
        raise ValueError("The published report does not contain its current sealed candidate attestation.")
    path_key = hashlib.sha256(f"{root}\0{goal_id}\0{key}".encode()).hexdigest()
    ref = f"refs/enki/project/{path_key}"
    candidate = memory.git(queue.root, "rev-parse", "--verify", "--quiet", ref, allow_missing=True)
    if candidate is None:
        env = {**os.environ, "GIT_AUTHOR_NAME": "Enki Project Coordinator",
               "GIT_AUTHOR_EMAIL": "enki@localhost", "GIT_COMMITTER_NAME": "Enki Project Coordinator",
               "GIT_COMMITTER_EMAIL": "enki@localhost"}
        candidate = git_bytes(
            worktree, "commit-tree", tree, "-p", base, env=env,
            data=f"Enki verified project candidate {goal_id}/{key}\n".encode(),
        ).decode().strip()
        memory.git(queue.root, "update-ref", ref, candidate, "0" * len(base))
    if (memory.git(queue.root, "rev-parse", f"{candidate}^{{tree}}") != tree
            or memory.git(queue.root, "rev-list", "--parents", "-n", "1", candidate) != f"{candidate} {base}"):
        raise ValueError("The saved project candidate does not match this verified worktree and base.")
    receipt = {
        "card": attempt["issue_id"], "component": queue.binding["component"], "base": base,
        "candidate": candidate, "report": str(report), "run_id": attempt["run_id"],
        "task_id": attempt["task_id"], "worktree": str(worktree),
        "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
    }

    def persist(current):
        if current.get("cards", {}).get(key) != receipt["card"] or current["status"] not in {"active", "blocked"}:
            raise ValueError("The project card changed during candidate capture.")
        receipts = current.setdefault("receipts", {})
        if receipts.setdefault(key, receipt) != receipt:
            raise ValueError("This task already has a different project receipt.")

    project_goals.change(root, goal_id, persist)
    return candidate


def worker_context(worktree):
    worktree = beads_orca.directory(worktree)
    primary, _ = tasks.local_task_location(worktree)
    if primary == worktree:
        raise ValueError("Scope requests require a managed Orca linked worktree.")
    queue = beads_orca.Queue(primary)
    queue.load()
    return context(queue, worktree)


def context(queue, worktree):
    attempt = queue.attempt or {}
    if (attempt.get("phase") != "running" or not attempt.get("goal") or not attempt.get("session")
            or attempt["worktree_path"] != str(worktree)):
        raise ValueError("The worktree does not identify an active managed worker.")
    if queue.active_worktree() != worktree:
        raise ValueError("The active Orca worktree changed.")
    card = queue.active_card()
    if card.get("status") != "in_progress" or not queue.owner(card):
        raise ValueError("The project card is no longer owned by the worker.")
    goal, contract = managed_card(queue, card)
    if (goal["id"], contract["key"]) != (attempt["goal"], attempt["project_key"]):
        raise ValueError("The project worker identity changed.")
    record = queue.record()
    if record is None or record["status"] != "in_progress":
        raise ValueError("The bound Enki worker has no active code run.")
    event = record["history"][-1]
    queue.report(event, worktree)
    return Path(queue.binding["coordinator"]), goal["id"], contract["key"], {
        "worktree": str(worktree), "run_id": event["run_id"], "task_id": record["id"],
        "card": attempt["issue_id"], "session": attempt["session"], "component": queue.binding["component"],
    }


def verified_chat(queue, session):
    selector = f"orca_session_id:{session}"
    reply = queue.orca("agent", "show", selector)
    places = beads_orca.rows(reply["places"], "Orca chat locations")
    if (reply.get("orcaSessionId") != session or reply.get("kind") != "chat" or len(places) != 1
            or any(places[0].get(field) != expected for field, expected in (
                ("orcaSessionId", session), ("kind", "chat"), ("agent", queue.runtime),
                ("worktreeId", queue.attempt["worktree_id"]), ("hostId", "local"),
            ))):
        raise ValueError("Orca no longer locates the original project chat in its bound worktree.")
    return selector


def send_receipt(reply, session, retry=None):
    receipt = beads_orca.object_response(reply.get("receipt"), "Orca chat send receipt")
    chat = beads_orca.object_response(receipt.get("chat"), "Orca chat identity")
    mutation = beads_orca.object_response(reply.get("mutation"), "Orca chat mutation")
    request_id = receipt.get("requestId")
    if (reply.get("status") != "accepted" or type(receipt.get("v")) is not int or receipt["v"] != 1
            or receipt.get("kind") != "chat" or receipt.get("orcaSessionId") != session
            or receipt.get("delivery") not in {"admitted_queued", "admitted_submitted"}
            or chat.get("sessionId") != session
            or not isinstance(request_id, str) or not SESSION.fullmatch(request_id)
            or mutation.get("requestId") != request_id
            or (retry is not None and (request_id != retry or mutation.get("replayed") is not True))):
        raise ValueError("Orca did not acknowledge the message for its bound chat.")
    return request_id


def retryable_request(error, previous=None):
    body = error.response.get("error", {}) if isinstance(error.response, dict) else {}
    data = body.get("data") if isinstance(body, dict) else None
    if isinstance(data, dict) and data.get("retrySafe") is True:
        ident = data.get("requestId")
        if isinstance(ident, str) and SESSION.fullmatch(ident) and (not previous or ident == previous):
            return ident
    return None


def wake_after_restart(queue, worktree):
    attempt = queue.attempt
    instance = queue.native_instance
    previous = attempt.get("native_instance")
    if instance is None or instance == previous:
        return
    if previous is None:
        attempt["native_instance"] = instance
        queue.save()
        return

    record = queue.record()
    if record["status"] == "in_progress":
        report, _ = queue.report(record["history"][-1], worktree)
        if report["status"] != "running":
            return
        text = (
            f"Orca restarted while task {record['id']} was active. Read the saved task and report "
            f"{report['run_id']} in this worktree. If work is still in progress, continue the original "
            "Enki code run with its existing journal and verification. If it is done or waiting on a "
            "scope decision, report the current state. Preserve the existing task, worktree and run."
        )
    else:
        text = (
            f"Orca restarted before task {record['id']} showed an active run. Check its current saved state. "
            f"If it is still todo and has not started in this chat, run enki code {record['id']}. If it has "
            "started, continue the original run here. If it is already done or waiting, report the current state."
        )
    wake = attempt.get("wake", {})
    retry = wake.get("request_id") if wake.get("instance") == instance else None
    if wake.get("instance") == instance and retry is None:
        raise ValueError("The original Orca recovery message is unconfirmed. Inspect the bound chat.")
    session = attempt["session"]
    selector = verified_chat(queue, session)
    if retry:
        text = wake["text"]
    attempt["wake"] = {"instance": instance, "request_id": retry, "text": text}
    queue.save()
    try:
        receipt = queue.orca("agent", "send", selector, text, *(("--retry-request", retry) if retry else ()))
    except beads_orca.ExternalError as exc:
        ident = retryable_request(exc, retry)
        if ident:
            attempt["wake"]["request_id"] = ident
            queue.save()
        raise
    attempt["wake"]["request_id"] = send_receipt(receipt, session, retry)
    attempt["native_instance"] = instance
    queue.save()


def resume(root, goal, question_id, decision):
    goal = project_goals.load(root, goal["id"])
    if goal.get("decisions", {}).get(question_id) != decision or decision["decision"] not in {"accept", "decline"}:
        raise ValueError("Scope response must match a recorded final decision.")
    if question_id in goal.get("delivered_decisions", {}):
        return True
    question = goal["questions"][question_id]
    origin = question["origin"]
    worktree = Path(origin["worktree"])
    primary, common = tasks.local_task_location(worktree)
    lock = tasks.safe_path(common / "enki-project-scope.sqlite3")
    with closing(sqlite3.connect(lock, timeout=30)) as connection:
        connection.execute("BEGIN IMMEDIATE")
        current = project_goals.load(root, goal["id"])
        delivery = current.get("scope_delivery", {}).get(question_id, {})
        if question_id in current.get("delivered_decisions", {}) or delivery.get("state") == "sent":
            return True
        queue = beads_orca.Queue(primary)
        queue.load()
        scope_root, goal_id, task_key, identity = context(queue, worktree)
        if ((scope_root, goal_id, task_key) != (Path(root), goal["id"], question["task"])
                or identity != origin):
            raise ValueError("The scope response no longer matches the original worker run.")
        event = queue.record()["history"][-1]
        state, _ = queue.report(event, worktree)
        if state["status"] != "paused":
            return False
        session = identity["session"]
        selector = verified_chat(queue, session)
        retry = delivery.get("request_id")
        if delivery and not retry:
            raise ValueError("The original Orca scope send is unconfirmed. Its saved decision remains available via scope status.")

        status_command = shlex.join([
            sys.executable, "-B", "-m", "enki.cli", "project", "scope", "status", question_id, "--root", ".",
        ])
        text = delivery["text"] if retry else (
            f"Project Coordinator recorded an answer for scope request {question_id}. "
            f"Verify this decision with {status_command} before applying it. Resume the original Enki code run "
            f"{identity['run_id']} with its saved task and do not start a new run."
        )

        def checkpoint(state, request_id=None, *, before_send=False):
            def write(updated):
                if updated.get("decisions", {}).get(question_id) != decision:
                    raise ValueError("The scope decision changed during delivery.")
                if before_send and question_id in updated.get("delivered_decisions", {}):
                    return
                updated.setdefault("scope_delivery", {})[question_id] = {
                    "state": state, "session": session, "request_id": request_id, "text": text,
                }

            return project_goals.change(root, goal["id"], write)

        current = checkpoint("sending", retry, before_send=True)
        if question_id in current.get("delivered_decisions", {}):
            return True
        try:
            receipt = queue.orca("agent", "send", selector, text, *(("--retry-request", retry) if retry else ()))
        except beads_orca.ExternalError as exc:
            ident = retryable_request(exc, retry)
            if ident:
                checkpoint("sending", ident)
            raise
        request_id = send_receipt(receipt, session, retry)
        checkpoint("sent", request_id)
        return True
