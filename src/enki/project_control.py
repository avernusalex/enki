"""Publish and reconcile managed Beads cards using installed queue bindings."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile

if __package__:
    from . import beads_orca, project_goals
else:
    import beads_orca
    import project_goals


PARENT_KEY = "@goal"


def task_order(tasks):
    pending = {item["key"]: item for item in tasks}
    ordered = {}
    while pending:
        for key, task in pending.items():
            if set(task["depends_on"]) <= ordered.keys():
                ordered[key] = task
                break
        else:
            raise ValueError("Managed tasks have an unknown or cyclic dependency.")
        del pending[key]
    return list(ordered.values())


def queues(root, goal):
    result = {}
    for name in goal["components"]:
        current = project_goals.component_access(root, goal, name)
        if current["access"] != "write":
            continue
        queue = beads_orca.Queue(Path(current["repo"]))
        queue.load()
        binding = queue.binding
        if (binding.get("coordinator") != str(root) or binding["component"] != name
                or binding.get("runtime", "codex") != goal["runtime"]):
            raise ValueError(f"Bind {name} to this project coordinator and {goal['runtime']} with enki beads-orca configure.")
        result[name] = queue
    if not result:
        raise ValueError("Configure at least one writable project with a Beads queue.")
    trackers = {queue.binding["tracker"] for queue in result.values()}
    if len(trackers) != 1:
        raise ValueError("All writable components must share the same Beads tracker.")
    return result


def card_identity(prefix, root, goal_id, key):
    namespace = json.dumps([str(root), goal_id, key], ensure_ascii=False)
    return prefix + "-" + hashlib.sha256(namespace.encode()).hexdigest()[:20]


def reserve(root, goal, board):
    prefix = goal.get("board", {}).get("prefix")
    if prefix is None:
        reply = beads_orca.object_response(
            board.bd("config", "get", "issue_prefix", "--readonly"), "Beads issue prefix",
        )
        prefix = reply.get("value")
        if not isinstance(prefix, str) or beads_orca.ISSUE.fullmatch(prefix) is None:
            raise ValueError("Beads did not return a valid issue prefix.")
    tracker = board.binding["tracker"]

    def assign(current):
        location = {"tracker": tracker, "prefix": prefix}
        if current.setdefault("board", location) != location:
            raise ValueError("The goal is bound to another Beads tracker.")
        current.setdefault("parent_card", card_identity(prefix, root, goal["id"], PARENT_KEY))
        cards = current.setdefault("cards", {})
        predecessors = {}
        dependencies = {}
        for task in task_order(current["tasks"]):
            key, component = task["key"], task["component"]
            cards.setdefault(key, card_identity(prefix, root, current["id"], key))
            requires = list(task["depends_on"])
            predecessor = predecessors.get(component)
            if predecessor and predecessor not in requires:
                requires.append(predecessor)
            dependencies[key] = requires
            predecessors[component] = key
        current["delivery_dependencies"] = dependencies

    return project_goals.change(root, goal["id"], assign)


def graph_nodes(goal, coordinator):
    parent = goal["parent_card"]
    root_node = {
        "key": PARENT_KEY, "id": parent, "type": "epic",
        "title": goal["title"], "description": goal["scope"],
        "acceptance_criteria": "\n".join(f"{key}: {value}" for key, value in goal["criteria"].items()),
        "metadata": {"enki_goal": goal["id"], "enki_key": PARENT_KEY},
    }
    nodes = [root_node]
    for task in task_order(goal["tasks"]):
        key = task["key"]
        nodes.append({
            "key": key, "id": goal["cards"][key], "type": "task",
            "title": task["title"], "description": task["description"],
            "acceptance_criteria": task["acceptance"],
            "labels": ["agent-ready", "component:" + task["component"], *beads_orca.project_labels(coordinator)],
            "metadata": {"enki_goal": goal["id"], "enki_key": key},
            "parent_id": parent,
        })
    return nodes


def read_cards(goal, board):
    cards = beads_orca.rows(board.bd(
        "list", "--all", "--limit", "0", "--metadata-field", "enki_goal=" + goal["id"], "--readonly",
    ), "managed Beads cards")
    expected = {goal["parent_card"], *goal["cards"].values()}
    return {card["id"]: card for card in cards if card.get("id") in expected}


def dependency_ids(card):
    depends = card.get("dependencies") or []
    return {item.get("depends_on_id", item.get("id")) for item in depends
            if (item.get("type", item.get("dependency_type")) == "blocks")}


def check_cards(goal, cards, nodes):
    for node in nodes:
        card = cards.get(node["id"])
        if card is None:
            continue
        keys = ("title", "description", "acceptance_criteria")
        metadata = card.get("metadata") or {}
        if (any(card.get(key) != node[key] for key in keys)
                or any(metadata.get(key) != value for key, value in node["metadata"].items())
                or set(card.get("labels") or []) != set(node.get("labels", ()))
                or card.get("issue_type") != node["type"]
                or card.get("parent") != node.get("parent_id")
                or dependency_ids(card) != {
                    goal["cards"][key] for key in goal["delivery_dependencies"].get(node["key"], ())
                }):
            raise ValueError(f"Beads card {node['id']} differs from the authorized project graph.")


def publish(goal, board):
    coordinator = board.binding.get("coordinator")
    if not coordinator:
        raise ValueError("Publishing a managed project graph requires its bound coordinator.")
    nodes = graph_nodes(goal, coordinator)
    existing = read_cards(goal, board)
    check_cards(goal, existing, nodes)
    missing = [node for node in nodes if node["id"] not in existing]
    if not missing:
        return existing

    edges = []
    missing_keys = {node["key"] for node in missing}
    for node in missing:
        key = node["key"]
        if "parent_id" in node and PARENT_KEY in missing_keys:
            node["parent_key"] = PARENT_KEY
            del node["parent_id"]
        for required in goal["delivery_dependencies"].get(key, ()):
            destination = {"to_key": required} if required in missing_keys else {"to_id": goal["cards"][required]}
            edges.append({"from_key": key, "type": "blocks", **destination})
    with tempfile.TemporaryDirectory(prefix="enki-project-graph-") as directory:
        path = Path(directory) / "graph.json"
        path.write_text(json.dumps({"nodes": missing, "edges": edges}, ensure_ascii=False), encoding="utf-8")
        try:
            result = board.bd("create", "--graph", str(path))
        except ValueError:
            # A local bridge timeout can occur after Beads commits the graph.
            recovered = read_cards(goal, board)
            check_cards(goal, recovered, graph_nodes(goal, coordinator))
            if len(recovered) != len(nodes):
                raise
            return recovered
    if not isinstance(result, dict) or result.get("ids") != {node["key"]: node["id"] for node in missing}:
        raise ValueError("Beads did not confirm the project graph.")
    existing = read_cards(goal, board)
    check_cards(goal, existing, graph_nodes(goal, coordinator))
    if len(existing) != len(nodes):
        raise ValueError("Beads did not publish the complete project graph.")
    return existing


def close(goal, board):
    parent = goal["parent_card"]
    reason = "Verified project acceptance " + goal["proof"]["fingerprint"]
    card = read_cards(goal, board).get(parent)
    if card is None:
        raise ValueError("The Beads goal card is missing.")
    if card["status"] != "closed":
        try:
            result = board.bd("close", parent, "--reason", reason)
            if beads_orca.match_card(result, parent)["status"] != "closed":
                raise ValueError("Beads did not confirm goal closure.")
        except ValueError:
            recovered = read_cards(goal, board).get(parent)
            if recovered is None or recovered["status"] != "closed":
                raise
