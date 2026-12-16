"""Registry and confirmed delivery contracts for project coordinators."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import copy
from graphlib import CycleError, TopologicalSorter
import hashlib
import json
import os
from pathlib import Path
import re
from uuid import UUID

if __package__:
    from . import project
else:
    import project


SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
REVISION = re.compile(r"(?:[a-f0-9]{40}|[a-f0-9]{64})")
RUNTIMES = {"codex", "claude"}
GOAL_FIELDS = {"id", "title", "scope", "runtime", "criteria", "components", "tasks", "verifier"}
TASK_FIELDS = {"key", "component", "title", "description", "criterion", "acceptance", "depends_on"}
CONFIRMED_FIELDS = (GOAL_FIELDS - {"tasks"}) | {
    "delegate_scope", "projects", "verifier_sha256", "origin", "initial_tasks",
}


def add_parser(commands: argparse._SubParsersAction) -> None:
    component = commands.add_parser("component", help="Manage project repositories and their dependencies.")
    component_commands = component.add_subparsers(dest="component_command", required=True)
    register = command(component_commands, "set", set_component, "Register or update a component.")
    register.add_argument("name")
    register.add_argument("--repo", type=Path, required=True)
    register.add_argument("--access", choices=("read", "write"), default="write")
    register.add_argument("--depends-on", action="append", default=[])
    command(component_commands, "list", list_components, "Show registered components.")
    command(component_commands, "remove", remove_component, "Remove an unused component.").add_argument("name")

    goal = commands.add_parser("goal", help="Create and inspect cross-repository goals.")
    goal_commands = goal.add_subparsers(dest="goal_command", required=True)
    create = command(goal_commands, "create", create_goal, "Save a draft goal contract.")
    create.add_argument("--file", type=Path, required=True)
    create.add_argument("--orca-session", type=orca_session_id, help="Record the originating Orca chat session ID.")
    create.add_argument("--delegate-scope", action="store_true", help="Delegate bounded technical decisions for this goal.")
    command(goal_commands, "confirm", confirm_goal, "Activate the confirmed goal.").add_argument("id")
    command(goal_commands, "status", goal_status, "Show a goal and its evidence.").add_argument("id")
    command(goal_commands, "list", goal_list, "Show saved goals.")


def orca_session_id(value):
    try:
        if str(UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("Use the canonical Orca session UUID.")


def command(parsers, name, operation, help_text):
    parser = parsers.add_parser(name, help=help_text)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.set_defaults(func=project.run_command, operation=operation)
    return parser


@contextmanager
def database(root, *, write=False):
    path = project.database_path(project.coordinator_root(Path(root)))
    with project.connect(path, "rw" if write else "ro") as db, db:
        if write:
            db.execute("BEGIN IMMEDIATE")
        project.verify_schema(db)
        yield db


def slug(value, label):
    if not isinstance(value, str) or len(value) > 80 or not SLUG.fullmatch(value):
        raise ValueError(f"{label} must use lowercase letters, digits and hyphens.")
    return value


def nonempty(value, label):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(f"{label} must be nonempty text.")
    return value


def keys(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list.")
    checked = [slug(item, label) for item in value]
    if len(checked) != len(set(checked)):
        raise ValueError(f"{label} must list each name only once.")
    return checked


def validate_graph(graph, label):
    for name, dependencies in graph.items():
        if unknown := set(dependencies) - graph.keys():
            raise ValueError(f"{label} {name} has unknown dependency {min(unknown)}.")
    try:
        tuple(TopologicalSorter(graph).static_order())
    except CycleError as error:
        raise ValueError(f"{label} dependencies contain a cycle.") from error


def git_value(repo, *args):
    result = project.git(repo, "rev-parse", *args)
    if result.returncode or not result.stdout.strip():
        raise ValueError(f"Could not resolve Git repository identity or revision at {repo}.")
    return result.stdout.rstrip("\n")


def repository(path):
    repo = Path(path).resolve(strict=True)
    if not repo.is_dir() or Path(git_value(repo, "--show-toplevel")).resolve() != repo:
        raise ValueError(f"Use the primary Git checkout root: {repo}")
    git_dir = Path(git_value(repo, "--absolute-git-dir")).resolve()
    common = Path(git_value(repo, "--path-format=absolute", "--git-common-dir")).resolve()
    if not common.is_dir() or git_dir != common:
        raise ValueError(f"Use the primary Git checkout root: {repo}")
    return {"repo": str(repo), "git_dir": str(common)}


def read_components(db):
    rows = db.execute("SELECT name, repo, git_dir, access, depends_on FROM components ORDER BY name")
    return {
        name: {"repo": repo, "git_dir": git_dir, "access": access, "depends_on": json.loads(dependencies)}
        for name, repo, git_dir, access, dependencies in rows
    }


def components(root):
    with database(root) as db:
        return read_components(db)


def component_access(root, goal, name):
    frozen = goal["projects"].get(name)
    current = components(root).get(name)
    if not frozen or not current or any(frozen[key] != current[key] for key in ("repo", "git_dir", "access")):
        raise ValueError(f"Component {name} has been removed or its repository or access has changed.")
    if any(current[key] != value for key, value in repository(current["repo"]).items()):
        raise ValueError(f"Component {name} checkout identity has changed.")
    return current


def set_component(args):
    name = slug(args.name, "Component name")
    entry = {
        **repository(args.repo),
        "access": args.access,
        "depends_on": keys(args.depends_on, "Component dependencies"),
    }
    with database(args.root, write=True) as db:
        registered = read_components(db)
        for other, existing in registered.items():
            if other != name and entry["git_dir"] == existing["git_dir"]:
                raise ValueError(f"This repository is already registered as {other}.")
        registered[name] = entry
        validate_graph({key: value["depends_on"] for key, value in registered.items()}, "Component")
        db.execute(
            """
            INSERT INTO components (name, repo, git_dir, access, depends_on) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(name) DO UPDATE SET repo=excluded.repo, git_dir=excluded.git_dir,
                access=excluded.access, depends_on=excluded.depends_on
            """,
            (name, entry["repo"], entry["git_dir"], entry["access"], json.dumps(entry["depends_on"])),
        )
    return {"component": {"name": name, **entry}}


def list_components(args):
    return {"components": components(args.root)}


def remove_component(args):
    name = slug(args.name, "Component name")
    with database(args.root, write=True) as db:
        for dependent, entry in read_components(db).items():
            if name in entry["depends_on"]:
                raise ValueError(f"Remove the dependency from {dependent} before removing {name}.")
        db.execute("DELETE FROM components WHERE name = ?", (name,))
    return {"removed": name}


def verifier_path(root, goal):
    root = project.coordinator_root(Path(root))
    relative = Path(goal["verifier"][0])
    if relative.is_absolute() or not relative.parts or ".." in relative.parts:
        raise ValueError("The verifier path must be relative to the project coordinator.")
    path = root
    for part in relative.parts:
        path /= part
        if path.is_symlink():
            raise ValueError(f"The verifier path contains a symbolic link: {path}")
    if not path.is_file() or (path.suffix != ".py" and not os.access(path, os.X_OK)):
        raise ValueError(f"Use an executable file or Python script as the verifier: {path}")
    digest = goal.get("verifier_sha256")
    if digest and digest != verifier_digest(path):
        raise ValueError("The verifier changed since the goal was saved.")
    return path


def verifier_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def validate_task(task, *, criteria, projects):
    if not isinstance(task, dict) or set(task) != TASK_FIELDS:
        raise ValueError("A task must specify key, component, title, description, criterion, acceptance and depends_on.")
    key = slug(task["key"], "Task key")
    name = slug(task["component"], "Task component")
    criterion = slug(task["criterion"], "Task criterion")
    if name not in projects or projects[name]["access"] != "write":
        raise ValueError(f"Task {key} needs a writable registered component in this goal.")
    if criterion not in criteria:
        raise ValueError(f"Task {key} must name an existing goal criterion.")
    for field in ("title", "description", "acceptance"):
        nonempty(task[field], f"Task {key} {field}")
    keys(task["depends_on"], f"Task {key} dependencies")


def validate_spec(value):
    required = GOAL_FIELDS - {"runtime"}
    if not isinstance(value, dict) or not required <= value.keys() or not value.keys() <= GOAL_FIELDS:
        raise ValueError("A goal must specify id, title, scope, criteria, components, tasks and verifier.")
    spec = {"runtime": "codex", **value}
    slug(spec["id"], "Goal ID")
    nonempty(spec["title"], "Goal title")
    nonempty(spec["scope"], "Goal scope")
    if not isinstance(spec["runtime"], str) or spec["runtime"] not in RUNTIMES:
        raise ValueError("Choose codex or claude as the goal runtime.")
    if not isinstance(spec["criteria"], dict) or not spec["criteria"]:
        raise ValueError("A goal requires observable criteria.")
    for key, text in spec["criteria"].items():
        slug(key, "Criterion ID")
        nonempty(text, f"Criterion {key}")
    if not keys(spec["components"], "Goal components"):
        raise ValueError("A goal requires registered components.")
    if not isinstance(spec["tasks"], list):
        raise ValueError("Goal tasks must be a list.")
    if not isinstance(spec["verifier"], list) or not spec["verifier"]:
        raise ValueError("A goal requires a verifier path followed by literal arguments.")
    for value in spec["verifier"]:
        nonempty(value, "Verifier argument")
    return spec


def select_projects(db, names):
    registered = read_components(db)
    if unknown := set(names) - registered.keys():
        raise ValueError(f"Register component {min(unknown)} before including it in a goal.")
    projects = {name: registered[name] for name in names}
    for name, entry in projects.items():
        if repository(entry["repo"]) != {key: entry[key] for key in ("repo", "git_dir")}:
            raise ValueError(f"Component {name} checkout identity has changed.")
    return projects


def validate_tasks(tasks, *, criteria, projects):
    graph = {}
    for task in tasks:
        validate_task(task, criteria=criteria, projects=projects)
        if task["key"] in graph:
            raise ValueError(f"Duplicate task key: {task['key']}.")
        graph[task["key"]] = task["depends_on"]
    validate_graph(graph, "Task")


def goal_row(db, goal_id):
    return db.execute("SELECT data FROM goals WHERE id = ?", (slug(goal_id, "Goal ID"),)).fetchone()


def read_goal(db, goal_id):
    row = goal_row(db, goal_id)
    if row is None:
        raise ValueError(f"Unknown goal: {goal_id}.")
    return json.loads(row[0])


def load(root, goal_id):
    with database(root) as db:
        return read_goal(db, goal_id)


def list_goals(root):
    with database(root) as db:
        return [json.loads(data) for data, in db.execute("SELECT data FROM goals ORDER BY id")]


def save_goal(db, goal):
    db.execute("UPDATE goals SET data = ? WHERE id = ?", (json.dumps(goal, ensure_ascii=False), goal["id"]))


def change(root, goal_id, action):
    with database(root, write=True) as db:
        goal = read_goal(db, goal_id)
        original = copy.deepcopy(goal)
        action(goal)
        if any(goal.get(key) != original[key] for key in CONFIRMED_FIELDS):
            raise ValueError("A saved goal's contract and authority are immutable.")
        if goal.get("tasks", [])[:len(original["tasks"])] != original["tasks"]:
            raise ValueError("Existing task contracts are immutable.")
        if goal["tasks"] != original["tasks"]:
            validate_tasks(goal["tasks"], criteria=goal["criteria"], projects=goal["projects"])
        save_goal(db, goal)
        return goal


def create_goal(args):
    spec = validate_spec(json.loads(args.file.read_text(encoding="utf-8")))
    root = project.coordinator_root(args.root)
    with database(root, write=True) as db:
        row = goal_row(db, spec["id"])
        if row is not None:
            current = json.loads(row[0])
            if (all(current[field] == spec[field] for field in GOAL_FIELDS - {"tasks"})
                    and current.get("initial_tasks", current["tasks"]) == spec["tasks"]
                    and current["delegate_scope"] == args.delegate_scope):
                return {"goal": current}
            raise ValueError(f"Goal {spec['id']} already has a different saved contract.")
        projects = select_projects(db, spec["components"])
        validate_tasks(spec["tasks"], criteria=spec["criteria"], projects=projects)
        goal = {
            **spec,
            "initial_tasks": spec["tasks"],
            "delegate_scope": args.delegate_scope,
            "status": "draft",
            "projects": projects,
            "verifier_sha256": verifier_digest(verifier_path(root, spec)),
            "origin": {
                "runtime": spec["runtime"],
                **({"session": args.orca_session} if args.orca_session else {}),
                **({"thread_id": os.environ["CODEX_THREAD_ID"]}
                   if spec["runtime"] == "codex" and os.environ.get("CODEX_THREAD_ID") else {}),
            },
        }
        db.execute("INSERT INTO goals (id, data) VALUES (?, ?)", (goal["id"], json.dumps(goal, ensure_ascii=False)))
    return {"goal": goal}


def confirm_goal(args):
    root = project.coordinator_root(args.root)
    with database(root, write=True) as db:
        goal = read_goal(db, args.id)
        if goal["status"] == "draft":
            selected = select_projects(db, goal["components"])
            if selected != goal["projects"]:
                raise ValueError("The component registry changed after the draft was saved.")
            verifier_path(root, goal)
            for entry in selected.values():
                revision = git_value(entry["repo"], "--verify", "HEAD^{commit}")
                if not REVISION.fullmatch(revision):
                    raise ValueError("Git did not return a valid commit ID.")
                entry["revision"] = revision
            goal.update(status="active", projects=selected)
            save_goal(db, goal)
    return {"goal": goal}


def goal_status(args):
    return load(args.root, args.id)


def goal_list(args):
    return {"goals": list_goals(args.root)}
