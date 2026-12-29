"""Reconcile a local Beads queue through Orca and Enki saved tasks."""

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
from html.parser import HTMLParser
from ipaddress import ip_address
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tomllib
import uuid

if __package__:
    from . import memory, project_worker, run_report, tasks, worktree_source
else:
    import memory
    import project_worker
    import run_report
    import tasks
    import worktree_source


STATE_FILE = "enki-beads-orca.json"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
ISSUE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")
RUN_ID = re.compile(r"[a-f0-9]{32}")
TYPES = {"bug", "task", "feature", "chore"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}


class ExternalError(ValueError):
    def __init__(self, command, result):
        super().__init__(f"{command} exited {result.returncode}.")
        try:
            self.response = json.loads(result.stdout)
        except ValueError:
            self.response = None
        self.returncode = result.returncode


class Hold(ValueError):
    pass


class ReportData(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.payload = None
        self.snapshots = []

    def handle_starttag(self, tag, attrs):
        if tag == "script":
            fields = dict(attrs)
            if fields.get("type") == "application/json" and "report-data" in (fields.get("class") or "").split():
                self.payload = []

    def handle_data(self, data):
        if self.payload is not None:
            self.payload.append(data)

    def handle_endtag(self, tag):
        if tag == "script" and self.payload is not None:
            self.snapshots.append(json.loads("".join(self.payload)))
            self.payload = None


def invoke(tool, args, root, *, operation=None, json_output=True):
    command = f"{Path(tool).name} {operation}" if operation else Path(tool).name
    try:
        result = subprocess.run(
            [tool, *args], cwd=root, capture_output=True, text=True, timeout=90, check=False,
        )
    except subprocess.TimeoutExpired:
        raise ValueError(f"{command} did not return a receipt before timing out.") from None
    if result.returncode:
        raise ExternalError(command, result)
    if not json_output:
        return result.stdout.strip()
    try:
        return json.loads(result.stdout)
    except ValueError:
        raise ValueError(f"{command} did not return a JSON receipt.") from None


def directory(value):
    path = tasks.safe_path(value)
    if not path.is_dir():
        raise ValueError(f"Directory is unavailable: {path}")
    return path


def rows(value, field):
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"Unexpected {field} response.")
    return value


def object_response(value, field):
    if not isinstance(value, dict):
        raise ValueError(f"Unexpected {field} response.")
    return value


def match_card(response, issue_id=None):
    cards = rows(response, "Beads issue")
    if len(cards) != 1 or (issue_id is not None and cards[0].get("id") != issue_id):
        raise Hold("Beads did not return a unique matching card.")
    return cards[0]


def tool_path(value):
    found = shutil.which(value)
    if found is None:
        raise ValueError(f"CLI executable is unavailable: {value}")
    return str(Path(found).absolute())


def require_version(version, expected, name):
    match = re.fullmatch(r"(?:bd version )?(\d+)\.(\d+)\.(\d+)(?: \([^\n]*\))?", version)
    if not match or tuple(map(int, match.groups())) < expected:
        raise ValueError(f"Requires {name} {'.'.join(map(str, expected))} or later.")


def loopback(host):
    if not isinstance(host, str):
        return False
    if host.casefold() in {"localhost", "localhost."}:
        return True
    try:
        return ip_address(host).is_loopback
    except ValueError:
        return False


def code_coordinator_compute(worktree, runtime="codex"):
    catalogs = {}
    for name in ("pipeline-profiles", "modes", "model-profiles"):
        path = tasks.safe_path(worktree / "docs" / "llm" / f"{name}.toml")
        with path.open("rb") as stream:
            catalog = tomllib.load(stream)
        if type(catalog.get("schema_version")) is not int or catalog["schema_version"] != 1:
            raise ValueError(f"Unsupported Enki catalog schema in {name}.toml.")
        catalogs[name] = catalog
    pipeline = catalogs["pipeline-profiles"]["pipelines"]["code"]
    balanced = catalogs["modes"]["modes"]["balanced"]
    default = tasks.nonblank(pipeline["defaults"]["coordinator"])
    if balanced["enabled"] is not True or balanced["profiles"]["coordinator"] != default:
        raise ValueError("The installed code coordinator requires matching, enabled balanced defaults.")
    profile = tasks.nonblank(pipeline.get("mode_overrides", {}).get("balanced", {}).get("coordinator", default))
    compute = catalogs["model-profiles"]["roles"]["coordinator"]["profiles"][profile][runtime]
    if not isinstance(compute, dict) or set(compute) != {"model", "effort"}:
        raise ValueError("The installed coordinator profile must specify only model and effort.")
    model = tasks.nonblank(compute["model"])
    effort = tasks.nonblank(compute["effort"])
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]*", model) or effort not in EFFORTS:
        raise ValueError("Invalid model or effort in the installed Codex coordinator profile.")
    return compute


def project_labels(coordinator):
    digest = hashlib.sha256(str(Path(coordinator).resolve()).encode("utf-8")).hexdigest()
    return "enki-project", "enki-project-" + digest[:20]


class Queue:
    def __init__(self, root):
        self.root = directory(root)
        git_dir, self.common = tasks.git_task_paths(self.root)
        if git_dir != self.common or self.root != Path(memory.git(self.root, "rev-parse", "--show-toplevel")):
            raise ValueError("Use the primary Git checkout root.")
        self.state_path = tasks.safe_path(self.common / STATE_FILE)
        self.state = None
        self.native_instance = None

    @property
    def binding(self):
        return self.state["binding"]

    @property
    def runtime(self):
        return self.binding.get("runtime", "codex")

    @property
    def attempt(self):
        return self.state["attempt"]

    def load(self, *, optional=False):
        if optional and not self.state_path.exists():
            return
        if not self.state_path.is_file():
            raise ValueError("Configure this repository with enki beads-orca configure.")
        self.state = json.loads(self.state_path.read_text(encoding="utf-8"))
        if self.state["schema_version"] != 1 or self.binding["root"] != str(self.root):
            raise ValueError("Queue settings belong to another version or repository root.")

    def save(self):
        tasks.atomic_write(self.state_path, self.state)
        descriptor = os.open(self.common, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def advance(self, phase, **fields):
        self.attempt.update(phase=phase, reason=None, **fields)
        self.save()

    def hold(self, reason):
        self.attempt["reason"] = str(reason)
        self.save()
        return self.progress("held")

    def progress(self, status=None):
        item = self.attempt or self.state.get("last_result")
        if status is None:
            if self.attempt:
                status = "held" if item.get("reason") else item["phase"]
            else:
                status = item["status"] if item else "idle"
        output = {"component": self.binding["component"], "status": status}
        if item:
            output.update({key: item[key] for key in (
                "phase", "issue_id", "task_id", "worktree_id", "worktree_path",
                "run_id", "operation_id", "reason", "session", "candidate",
            ) if item.get(key)})
        if self.attempt:
            output["attempt_token"] = self.attempt["token"]
        return output

    def bd(self, *args):
        return invoke(self.binding["bd"], [
            "-C", self.binding["tracker"], "--sandbox", "--actor", self.binding["actor"], *args, "--json",
        ], self.root, operation=args[0])

    def orca(self, *args):
        response = invoke(self.binding["orca"], [*args, "--environment", "local", "--json"], self.root,
                          operation=" ".join(args[:2]))
        if (not isinstance(response, dict) or response.get("ok") is not True
                or not isinstance(response.get("result"), dict)):
            raise ValueError("Orca did not return a successful local receipt.")
        return response["result"]

    def base_revision(self):
        base = self.binding["base_branch"]
        if not base or base.startswith("-"):
            raise ValueError("Invalid base ref.")
        return memory.git(self.root, "rev-parse", "--verify", "--end-of-options", f"{base}^{{commit}}")

    def check_runtime(self, *, configure=False):
        if memory.load_settings(self.root)["mode"] != "local":
            raise ValueError("This queue requires local Enki task storage.")
        if not all(tasks.safe_path(path).is_file() for path in (
            self.root / ".enki/tasks.py", self.common / worktree_source.ARCHIVE_NAME,
        )):
            raise ValueError("Install or update Enki in the primary checkout first.")
        if configure or self.attempt is None or self.attempt["phase"] in {"select", "claim", "contract", "import"}:
            self.base_revision()
        tracker = directory(self.binding["tracker"])
        expects = tasks.safe_path(tracker / ".beads")
        location = object_response(self.bd("where", "--readonly"), "Beads location")
        database = tasks.safe_path(location["database_path"])
        if location.get("path") != str(expects) or not database.is_relative_to(expects):
            raise ValueError("Beads does not resolve to the configured local tracker.")
        self.check_dolt(expects)
        board = object_response(self.bd("status", "--readonly"), "Beads status")
        if not isinstance(board.get("summary"), dict):
            raise ValueError("Beads board is unavailable.")
        status = self.orca("status")
        if status["target"]["kind"] != "local" or status["runtime"]["state"] != "ready":
            raise ValueError("The local Orca runtime is not ready.")
        runtime_id = status["runtime"].get("runtimeId")
        pid = status["app"].get("pid")
        if isinstance(runtime_id, str) and runtime_id and type(pid) is int and pid > 0:
            self.native_instance = [runtime_id, pid]
        repos = rows(self.orca("repo", "list")["repos"], "Orca repository list")
        matches = [repo for repo in repos if repo.get("path") == str(self.root) and repo.get("kind") == "git"]
        if len(matches) != 1 or not isinstance(matches[0].get("id"), str) or not matches[0]["id"]:
            raise ValueError("Register the exact local Git checkout in Orca.")
        repo = matches[0]["id"]
        if not configure and self.binding["repo_id"] != repo:
            raise ValueError("The configured Orca repository registration changed.")
        if configure:
            agents = rows(self.orca("agent", "installed")["agents"], "Orca installed agents")
            if not any(agent.get("id") == self.runtime for agent in agents):
                raise ValueError(f"Install the {self.runtime} agent for Orca.")
        return repo

    def check_dolt(self, beads_dir):
        dolt = object_response(self.bd("dolt", "show", "--readonly"), "Beads Dolt configuration")
        if dolt.get("backend") != "dolt":
            raise ValueError("Beads did not confirm a Dolt backend.")
        if dolt.get("embedded") is True:
            data_dir = Path(tasks.nonblank(dolt.get("data_dir")))
            if (not data_dir.is_absolute() or not tasks.safe_path(data_dir).is_relative_to(beads_dir)
                    or dolt.get("connection_ok", True) is not True):
                raise ValueError("Embedded Dolt must use a local data directory under the tracker.")
        elif (dolt.get("embedded") is not False or not loopback(dolt.get("host"))
              or dolt.get("connection_ok") is not True):
            raise ValueError("Use a reachable Dolt server on this host or embedded Dolt.")

    def configure(self, args):
        if not SLUG.fullmatch(args.component):
            raise ValueError("Use a lowercase component slug with letters, digits and hyphens.")
        existing = self.state
        binding = {
            "root": str(self.root), "tracker": str(directory(args.tracker)), "component": args.component,
            "base_branch": args.base_branch, "bd": tool_path(args.bd), "orca": tool_path(args.orca),
            "actor": self.binding["actor"] if existing else f"enki-{uuid.uuid4().hex}",
        }
        if args.coordinator:
            coordinator = directory(args.coordinator)
            project_worker.project_goals.components(coordinator)
            binding["coordinator"] = str(coordinator)
        if args.runtime != "codex" or args.coordinator:
            binding["runtime"] = args.runtime
        for tool, name, minimum in (("bd", "Beads", (1, 3, 2)), ("orca", "Orca", (1, 4, 304))):
            require_version(invoke(binding[tool], ["--version"], self.root, json_output=False), minimum, name)
        self.state = {"schema_version": 1, "binding": binding, "attempt": None}
        binding["repo_id"] = self.check_runtime(configure=True)
        if existing and binding == existing["binding"]:
            self.state = existing
        elif existing and existing["attempt"]:
            raise ValueError("This binding has an active attempt and cannot be changed.")
        self.save()
        return self.progress("configured")

    def ready(self, *, claim=False):
        args = ["ready", "--label", "agent-ready", "--label", f"component:{self.binding['component']}"]
        coordinator = self.binding.get("coordinator")
        if coordinator:
            for label in project_labels(coordinator):
                args.extend(("--label", label))
        else:
            args.extend(("--exclude-label", "enki-project"))
        args.extend(("--claim",) if claim else ("--limit", "1", "--readonly"))
        return rows(self.bd(
            *args,
        ), "Beads ready list")

    def owned_cards(self):
        return rows(self.bd("list", "--assignee", self.binding["actor"], "--status", "in_progress", "--readonly"),
                    "Beads owned list")

    def owner(self, card):
        return card.get("assignee") == self.binding["actor"]

    def active_card(self):
        ident = self.attempt["issue_id"]
        if not ISSUE.fullmatch(ident):
            raise Hold("Beads card has an unsupported identifier.")
        return match_card(self.bd("show", ident, "--readonly"), ident)

    def source_contract(self, card, managed=None):
        title = card.get("title")
        description = card.get("description") or ""
        raw_criteria = card.get("acceptance_criteria")
        labels = card.get("labels")
        expected = f"component:{self.binding['component']}"
        if (not isinstance(labels, list) or "agent-ready" not in labels
                or [label for label in labels if isinstance(label, str) and label.startswith("component:")]
                != [expected]):
            raise ValueError("Specify agent-ready and exactly one matching component label.")
        if not isinstance(title, str) or not title.strip() or not isinstance(description, str):
            raise ValueError("Specify a nonempty card title and a text description.")
        if not isinstance(raw_criteria, str) or not raw_criteria.strip():
            raise ValueError("Specify observable acceptance criteria in the Beads acceptance field.")
        if card.get("issue_type") not in TYPES or type(card.get("priority")) is not int:
            raise ValueError("Specify a supported application issue type and priority.")
        body = f"Beads issue: {card['id']} ({card['issue_type']}, P{card['priority']})\n\n{description.strip()}"
        if managed:
            body += "\n\n" + project_worker.worker_instructions(*managed)
        body += f"\n\n{self.import_marker()}"
        return {"title": title.strip(), "description": body,
                "acceptance_criteria": [line.strip() for line in raw_criteria.splitlines() if line.strip()]}

    def import_marker(self):
        return f"Enki Beads import: {self.attempt['token']}"

    def record(self):
        stored = tasks.load_store(tasks.safe_path(self.root / tasks.TASKS))
        attempt = self.attempt
        if "task_id" in attempt:
            candidate = stored.get(attempt["task_id"])
        else:
            candidates = [record for record in stored.values()
                          if record["description"].endswith("\n" + self.import_marker())]
            if len(candidates) > 1:
                raise Hold("Several Enki tasks match this import intent.")
            candidate = candidates[0] if candidates else None
        if candidate is not None and any(candidate[key] != value for key, value in attempt["contract"].items()):
            raise Hold("The saved Enki contract no longer matches the imported Beads card.")
        return candidate

    def worktree_rows(self):
        result = self.orca(
            "worktree", "list", "--repo", f"id:{self.binding['repo_id']}", "--limit", "10000",
        )
        if result.get("truncated") or result.get("hostScope", {}).get("omittedHostIds"):
            raise Hold("The Orca worktree list is incomplete.")
        return [row for row in rows(result["worktrees"], "Orca worktree list")
                if row.get("branch") == f"refs/heads/{self.attempt['branch']}"]

    def validate_worktree(self, row, *, before_launch=False):
        path = directory(row["path"])
        ident = row["id"]
        ref = f"refs/heads/{self.attempt['branch']}"
        git_dir, common = tasks.git_task_paths(path)
        if (
            row.get("repoId") != self.binding["repo_id"] or row.get("hostId") != "local"
            or row.get("isMainWorktree") is not False or not isinstance(ident, str) or not ident
            or row["branch"] != ref or path == self.root or git_dir == common or common != self.common
            or memory.git(path, "rev-parse", "--show-toplevel") != str(path)
            or memory.git(path, "symbolic-ref", "HEAD") != ref
            or (before_launch and (row.get("head") != self.attempt["base_revision"]
                                   or memory.git(path, "rev-parse", "HEAD") != self.attempt["base_revision"]))
            or ("worktree_id" in self.attempt and (ident, str(path)) != (
                self.attempt["worktree_id"], self.attempt["worktree_path"],
            ))
        ):
            raise Hold("The Orca worktree does not match the saved repository, branch or revision.")
        return path

    def active_worktree(self, *, before_launch=False):
        matches = self.worktree_rows()
        if len(matches) != 1:
            raise Hold("The Orca worktree effect is uncertain. Inspect the saved branch before proceeding.")
        return self.validate_worktree(matches[0], before_launch=before_launch)

    def report(self, event, worktree):
        ident = event["run_id"]
        if event["flow"] != "code" or not isinstance(ident, str) or not RUN_ID.fullmatch(ident):
            raise Hold("Waiting for a saved-task code attempt with a valid Enki run ID.")
        if self.attempt.get("run_id", ident) != ident:
            raise Hold("The saved task has a different run ID from the bound attempt.")
        run = tasks.safe_path(worktree / ".enki/runs" / ident)
        state = run_report.load(run)
        if (state["run_id"], state["root"], state["command"], state["runtime"]) != (
            ident, str(worktree), "code", self.runtime,
        ):
            raise Hold("The Enki report belongs to a different worktree, runtime or flow.")
        return state, run

    def result(self, worktree, *, persist=False):
        record = self.record()
        if record is None:
            raise Hold("The imported Enki task is missing.")
        status = record["status"]
        if status == "todo":
            if self.attempt["phase"] == "launch":
                raise Hold("Orca did not confirm the launch. Waiting for evidence from the original worktree.")
            return None
        if status not in {"in_progress", "done", "blocked"}:
            raise Hold("The Enki task is no longer available for the bound attempt.")
        event = record["history"][-1]
        state, run = self.report(event, worktree)
        if persist and not self.attempt.get("run_id"):
            self.attempt["run_id"] = event["run_id"]
            self.save()
        if status == "in_progress":
            return None
        note = f"Enki {record['id']} ({event['run_id']})\n"
        artifact = tasks.safe_path(run / "report.html")
        if status == "blocked" and event["reason"].strip():
            return "blocked", note + event["reason"] + (f"\nReport: {artifact}" if artifact.is_file() else "")
        if status != "done" or state["status"] != "completed" or not record["verification"]:
            raise Hold("Waiting for a completed and verified Enki code report.")
        snapshot = run_report.read_json(run / f"epoch-{state['epoch']:04d}.json")
        run_report.validate_snapshot(snapshot, state)
        if (snapshot["status"] != "completed" or not any(
            row["role"] == "reviewer" and row["status"] == "completed" for row in snapshot["invocations"]
        ) or not artifact.is_file()):
            raise Hold("The sealed code report, independent review or report artifact is missing.")
        published = ReportData()
        published.feed(artifact.read_text(encoding="utf-8"))
        published.close()
        if (len(published.snapshots) != 1
                or run_report.encode(published.snapshots[0]) != run_report.encode(snapshot)):
            raise Hold("The published HTML does not contain the current sealed Enki report.")
        verification = "\n".join(record["verification"])
        return "closed", note + f"Verification: {verification}\nReport: {artifact}"

    def finish(self, card):
        attempt = self.attempt
        goal = attempt["result_status"]
        if attempt.get("candidate"):
            managed = project_worker.managed_card(self, card)
            if managed is None or (managed[0]["id"], managed[1]["key"]) != (attempt["goal"], attempt["project_key"]):
                raise Hold("The project card changed before candidate writeback.")
            worktree = self.active_worktree()
            result = self.result(worktree)
            if result is None or result[0] != "closed":
                raise Hold("The project result changed before writeback.")
            key = attempt["project_key"]
            record = project_worker.authorized_goal(self, attempt["goal"])["receipts"][key]
            if project_worker.save_candidate(self, worktree, Path(record["report"])) != attempt["candidate"]:
                raise Hold("The project candidate changed before writeback.")
        if not self.applied(card):
            if card["status"] != "in_progress" or not self.owner(card):
                raise Hold("Beads ownership or status changed before writeback.")
            try:
                response = self.bd(
                    "update", attempt["issue_id"], "--if-assignee", self.binding["actor"],
                    "--if-status", "in_progress", "--status", goal,
                    "--set-metadata", f"enki_result={attempt['token']}", "--append-notes", attempt["note"],
                )
            except ExternalError as exc:
                if exc.returncode == 13:
                    raise Hold("Beads ownership or status changed during writeback.") from None
                raise
            if not self.applied(match_card(response, attempt["issue_id"])):
                raise Hold("The result writeback was not acknowledged by Beads.")
        attempt.update(status=goal, phase="finished", reason=attempt["note"] if goal == "blocked" else None)
        self.state.update(last_result=attempt, attempt=None)
        self.save()
        return self.progress()

    def applied(self, card):
        return (self.owner(card) and card["status"] == self.attempt["result_status"]
                and object_response(card.get("metadata") or {}, "Beads metadata").get("enki_result")
                == self.attempt["token"])

    def recover_claim(self, args):
        evidence = args.evidence.strip() if isinstance(args.evidence, str) else ""
        if not args.confirm_not_submitted or not evidence or "\0" in evidence:
            raise ValueError("Confirm non-submission and supply a reference to independent evidence.")
        attempt = self.attempt
        if not attempt or attempt["phase"] != "claim" or attempt["token"] != args.attempt:
            raise ValueError("The token does not identify the active claim attempt.")
        if set(attempt) - {"phase", "token", "reason"}:
            raise ValueError("The claim attempt contains conflicting operation evidence.")
        if self.owned_cards():
            raise ValueError("An owned card may belong to this claim. Reconcile it using run.")
        self.state.setdefault("claim_recoveries", []).append({"attempt_token": attempt["token"], "evidence": evidence})
        self.state["attempt"] = None
        self.save()
        return self.progress("idle")

    def managed_attempt(self, card):
        goal, task = project_worker.managed_card(self, card)
        if (goal["id"], task["key"]) != (self.attempt["goal"], self.attempt["project_key"]):
            raise Hold("The managed worker's project card identity changed.")

    def task_worktree(self):
        worktree = self.active_worktree()
        if tasks.local_task_location(worktree) != (self.root, self.common):
            raise Hold("The worktree's shared task location changed.")
        return worktree

    def can_reconcile_launch(self, card):
        try:
            self.managed_attempt(card)
            worktree = self.task_worktree()
        except (Hold, FileNotFoundError):
            return False
        if self.retryable_launch():
            return True
        try:
            self.recover_chat(worktree, persist=False)
            return True
        except (Hold, FileNotFoundError):
            return False

    def retryable_launch(self):
        if self.attempt["phase"] != "launch" or not self.attempt.get("launch_retry"):
            return False
        record = self.record()
        return record is not None and record["status"] == "todo"

    def precheck(self):
        if self.attempt is None:
            return bool(self.ready())
        phase = self.attempt["phase"]
        if phase == "claim":
            return bool(self.owned_cards())
        if phase in {"launch", "running"}:
            card = self.active_card()
            if not self.owner(card) or card["status"] != "in_progress":
                return False
            if phase == "launch" and self.attempt.get("goal"):
                return self.can_reconcile_launch(card)
            try:
                result = self.result(self.active_worktree())
                return (result is not None or (
                    phase == "running" and self.attempt.get("goal") and self.native_instance is not None
                    and self.attempt.get("native_instance") != self.native_instance
                ))
            except (Hold, FileNotFoundError):
                return phase == "launch" and bool(self.attempt.get("launch_retry"))
        if phase == "create":
            return bool(self.worktree_rows() or self.attempt.get("create_retry"))
        if phase == "writeback":
            card = self.active_card()
            return self.applied(card) or (self.owner(card) and card["status"] == "in_progress")
        return True

    def run(self):
        if self.attempt is None:
            self.state["attempt"] = {"phase": "select", "token": uuid.uuid4().hex}
            self.save()
        try:
            return self.reconcile()
        except (ValueError, KeyError, TypeError, OSError) as exc:
            return self.hold(exc)

    def reconcile(self):
        attempt = self.attempt
        phase = attempt["phase"]
        if phase in {"select", "claim"}:
            if not self.confirm_claim(phase):
                return self.progress("idle")
            phase = "contract"

        card = self.active_card()
        if phase == "writeback":
            return self.finish(card)
        if not self.owner(card) or card["status"] != "in_progress":
            raise Hold("Beads ownership or status changed after the claim.")
        if phase == "contract":
            try:
                managed = project_worker.managed_card(self, card)
                contract = self.source_contract(card, managed)
                fields = {}
                if managed:
                    goal, task = managed
                    fields = {"goal": goal["id"], "project_key": task["key"],
                              "base_revision": project_worker.base_revision(self, goal, task)}
            except ValueError as exc:
                self.advance("writeback", result_status="blocked", note=f"Enki: {exc}")
                return self.finish(card)
            self.advance("import", contract=contract, branch=f"enki-beads-{attempt['token']}", **fields)
            phase = "import"

        if attempt.get("goal"):
            self.managed_attempt(card)

        if phase == "import":
            record = self.record()
            if record is None:
                contract = attempt["contract"]
                record = tasks.local_task_operation(argparse.Namespace(
                    operation="create", title=contract["title"], description=contract["description"],
                    acceptance=contract["acceptance_criteria"], milestone=None,
                ), self.root)["task"]
            if record["status"] != "todo":
                raise Hold("A recovered Enki task already has an execution attempt.")
            if self.worktree_rows():
                raise Hold("The generated branch already exists before the create operation.")
            base = attempt["base_revision"] if attempt.get("goal") else self.base_revision()
            self.advance("create", task_id=record["id"], base_revision=base)
            self.create_worktree()
            phase = "prepare"

        if phase == "create":
            matches = self.worktree_rows()
            if matches:
                self.receive_worktree(matches)
            elif attempt.get("create_retry"):
                self.create_worktree(retry=attempt["create_retry"])
            else:
                raise Hold("Orca did not confirm worktree creation. Waiting for the exact saved branch.")
            phase = "prepare"

        if phase == "prepare":
            worktree = self.active_worktree(before_launch=True)
            entry = ("-m", "enki.cli") if __package__ else (str(Path(__file__).with_name("cli.py")),)
            invoke(sys.executable, [
                "-B", *entry, "worktree", "prepare", str(worktree), "--from", str(self.root),
            ], self.root, operation="worktree prepare", json_output=False)
            if tasks.local_task_location(worktree) != (self.root, self.common):
                raise Hold("The prepared worktree does not use this repository's task store.")
            record = self.record()
            if record is None or record["status"] != "todo":
                raise Hold("The saved Enki task is unavailable for a new code attempt.")
            fields = {}
            if attempt.get("goal"):
                fields["candidate_baseline"], _ = project_worker.snapshot(worktree)
            self.advance("launch", compute=code_coordinator_compute(worktree, self.runtime), **fields)
            return self.launch()

        if phase in {"launch", "running"}:
            return self.reconcile_launch(card)
        raise ValueError("Unknown attempt phase.")

    def confirm_claim(self, phase):
        claimed = self.owned_cards()
        if not claimed:
            if phase == "claim":
                raise Hold("Beads did not confirm the reservation. Waiting for the bound actor's claim.")
            self.advance("claim")
            claimed = self.ready(claim=True)
            if not claimed:
                self.state["attempt"] = None
                self.save()
                return False
        card = match_card(claimed)
        if not self.owner(card) or card["status"] != "in_progress":
            raise Hold("Cannot confirm the Beads reservation.")
        if not isinstance(card.get("id"), str) or not ISSUE.fullmatch(card["id"]):
            raise Hold("Beads returned an unsupported card identifier.")
        self.advance("contract", issue_id=card["id"])
        return True

    def reconcile_launch(self, card):
        attempt = self.attempt
        worktree = self.task_worktree()
        if self.retryable_launch():
            self.active_worktree(before_launch=True)
            return self.launch(retry=attempt["launch_retry"])
        if attempt["phase"] == "launch" and attempt.get("goal"):
            self.recover_chat(worktree)
        result = self.result(worktree, persist=True)
        if result is None:
            if attempt.get("goal") and attempt.get("session"):
                project_worker.wake_after_restart(self, worktree)
            if attempt.get("reason"):
                self.advance(attempt["phase"])
            return self.progress("running")
        status, note = result
        fields = {}
        if status == "closed" and attempt.get("goal"):
            artifact = tasks.safe_path(worktree / ".enki/runs" / attempt["run_id"] / "report.html")
            fields["candidate"] = project_worker.save_candidate(self, worktree, artifact)
            note += f"\nProject candidate: {fields['candidate']}"
        self.advance("writeback", result_status=status, note=note, **fields)
        return self.finish(card)

    def create_worktree(self, *, retry=None):
        attempt = self.attempt
        args = (
            "worktree", "create", "--repo", f"id:{self.binding['repo_id']}", "--branch", attempt["branch"],
            "--name", attempt["branch"], "--base-branch", attempt["base_revision"], "--no-parent",
            "--setup", "skip",
        )
        self.effect(
            "create_retry", args, "--retry-request", retry,
            receive=lambda result: self.receive_worktree([result["worktree"]]),
        )

    def receive_worktree(self, rows):
        row = match_worktree(rows)
        path = self.validate_worktree(row, before_launch=True)
        self.advance("prepare", worktree_id=row["id"], worktree_path=str(path))

    def launch(self, *, retry=None):
        ident = self.attempt["task_id"]
        tasks.task_number(ident)
        args = (
            "agent", "launch", "--agent", self.runtime, "--worktree", f"id:{self.attempt['worktree_id']}",
            "--prompt", f"enki code {ident}",
        )
        if self.attempt.get("goal"):
            args += ("--surface", "chat")
        compute = self.attempt.get("compute")
        if compute is not None:
            args += ("--model", compute["model"], "--effort", compute["effort"])
        self.effect("launch_retry", args, "--retry-launch", retry, receive=self.receive_launch)
        return self.progress("launched")

    def receive_launch(self, result):
        if result.get("worktreeId") != self.attempt["worktree_id"] or not isinstance(result.get("outcome"), dict):
            raise Hold("Orca launch receipt does not identify the expected worktree and outcome.")
        fields = {}
        if self.attempt.get("goal"):
            outcome = result["outcome"]
            session = outcome.get("sessionId")
            if outcome.get("kind") != "structured" or not isinstance(session, str) or not project_worker.SESSION.fullmatch(session):
                self.attempt["native_chat_unavailable"] = True
                self.save()
                raise Hold("Orca did not open a structured chat for this managed worker.")
            fields.update(session=session, native_instance=self.native_instance)
        self.advance("running", operation_id=result.get("operationId"), **fields)

    def recover_chat(self, worktree, *, persist=True):
        if self.attempt.get("native_chat_unavailable"):
            raise Hold("The managed Orca launch fell back to a terminal. Inspect the bound worktree.")
        worktree_id = self.attempt["worktree_id"]
        result = self.orca("agent", "list", "--worktree", f"id:{worktree_id}")
        if result.get("truncated") or result.get("hostScope", {}).get("omittedHostIds"):
            raise Hold("The list of Orca agents is incomplete.")
        matches = [row for row in rows(result["agents"], "Orca agent list")
                   if row.get("worktreeId") == worktree_id and row.get("hostId") == "local"]
        if len(matches) == 1:
            candidate = matches[0]
            ident = candidate.get("orcaSessionId")
            record = self.record()
            if (candidate.get("kind") == "chat" and candidate.get("agent") == self.runtime
                    and isinstance(ident, str) and project_worker.SESSION.fullmatch(ident)
                    and record is not None and record["status"] != "todo"):
                event = record["history"][-1]
                self.report(event, worktree)
                if self.attempt.get("session", ident) != ident:
                    raise Hold("The identified chat differs from the original managed session.")
                if persist:
                    self.advance("running", session=ident, run_id=event["run_id"], native_instance=self.native_instance)
                return
        raise Hold("Orca launch was unconfirmed. Waiting for the exact structured chat and its Enki run.")

    def effect(self, key, args, retry_flag, retry, *, receive):
        try:
            result = self.orca(*args, *((retry_flag, retry) if retry else ()))
        except ExternalError as exc:
            error = exc.response.get("error", {}) if isinstance(exc.response, dict) else {}
            data = error.get("data") if isinstance(error, dict) else None
            id_field = "operationId" if key == "launch_retry" else "requestId"
            ident = data.get(id_field) if isinstance(data, dict) and data.get("retrySafe") is True else None
            if isinstance(ident, str) and ISSUE.fullmatch(ident) and (retry is None or ident == retry):
                self.attempt[key] = ident
                self.save()
            elif retry:
                self.attempt.pop(key)
                self.save()
            raise
        receive(result)


def match_worktree(matches):
    if len(matches) != 1 or not isinstance(matches[0], dict):
        raise Hold("Orca did not return one matching worktree.")
    return matches[0]


def command(args):
    try:
        queue = Queue(args.root)
        operation = args.queue_command
        if operation in {"configure", "run", "recover-claim"}:
            lock = tasks.safe_path(queue.common / "enki-beads-orca.sqlite3")
            with closing(sqlite3.connect(lock, timeout=30)) as connection:
                # The state file checkpoints external effects while this separate lock is held.
                connection.execute("BEGIN IMMEDIATE")
                queue.load(optional=operation == "configure")
                if operation == "configure":
                    output = queue.configure(args)
                else:
                    queue.check_runtime()
                    output = queue.recover_claim(args) if operation == "recover-claim" else queue.run()
        else:
            queue.load()
            output = queue.progress()
            if operation == "precheck":
                queue.check_runtime()
                actionable = queue.precheck()
                print(json.dumps({**output, "actionable": actionable}))
                return 0 if actionable else 1
        print(json.dumps(output))
        return 0
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error) as exc:
        print(json.dumps({"status": "error", "reason": str(exc)}))
        return 2


def add_parser(subparsers):
    parser = subparsers.add_parser("beads-orca", help="Run a local Beads task queue in Orca.")
    commands = parser.add_subparsers(dest="queue_command")
    for operation, description in (
        ("configure", "Bind a local tracker component to this Orca repository."),
        ("precheck", "Check whether a queue tick has actionable work."),
        ("run", "Reconcile a pending attempt or start one ready card."),
        ("status", "Show the binding's last result or active attempt."),
        ("recover-claim", "Clear a held claim with independently verified non-submission."),
    ):
        child = commands.add_parser(operation, help=description)
        child.add_argument("--root", type=Path, default=Path("."), help="Primary Git checkout root.")
        child.set_defaults(func=command)
        if operation == "recover-claim":
            child.add_argument("--attempt", required=True)
            child.add_argument("--confirm-not-submitted", action="store_true", required=True)
            child.add_argument("--evidence", required=True)
        if operation == "configure":
            child.add_argument("--tracker", type=Path, required=True, help="Local Beads project root.")
            child.add_argument("--component", required=True, help="Slug used in the component label.")
            child.add_argument("--base-branch", required=True, help="Git base ref for new Orca worktrees.")
            child.add_argument("--bd", default="bd", help="Beads executable.")
            child.add_argument("--orca", default="orca", help="Orca executable.")
            child.add_argument("--coordinator", type=Path, help="Enki project coordinator workspace.")
            child.add_argument("--runtime", choices=("codex", "claude"), default="codex",
                               help="Orca worker runtime (default: codex).")
