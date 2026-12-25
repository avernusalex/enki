"""Export an allowlisted projection of local, sealed Enki measurements."""

from __future__ import annotations

import hashlib
import os
import stat
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import run_report
else:
    import run_report


ROLES = frozenset({
    "coordinator", "planner", "architect", "auditor", "test-writer",
    "test-writer-junior", "developer", "developer-junior", "reviewer",
    "security-reviewer", "validator", "fixer", "devops", "iac-test-writer",
    "iac-developer",
})
EFFORTS = frozenset({"none", "minimal", "low", "medium", "high", "xhigh", "max"})
# Recognized names can be retained even when there is no verified rate.
UNPRICED_MODELS = frozenset({
    "gpt-6.1-sol",
    "claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6",
    "anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-6", "anthropic/claude-opus-5-6",
})


def project_snapshot(snapshot):
    rows = snapshot["invocations"]
    indices = {row["id"]: index for index, row in enumerate(rows)}
    invocations = []
    for row in rows:
        coverage = row["coverage"]["state"]
        if (coverage == "unavailable") != (row["tokens"]["input_tokens"] is None):
            raise ValueError("Inconsistent invocation coverage")
        model = row["model"]
        if model not in run_report.REPORT_RATES and model not in UNPRICED_MODELS:
            model = None
        prices = run_report.report_estimates(
            run_report.report_tokens(row["tokens"], row["coverage"]), model, snapshot["runtime"]
        )
        estimates = {basis: estimate["value"] for basis, estimate in prices.items()}
        for value in estimates.values():
            if value is not None:
                run_report.nonnegative(value)
        invocations.append({
            "index": indices[row["id"]],
            "parent": indices.get(row["parent_id"]),
            "role": row["role"] if row["role"] in ROLES else "other",
            "model": model,
            "effort": row["effort"] if row["effort"] in EFFORTS else None,
            "status": row["status"],
            "duration_ms": row["duration_ms"],
            "coverage": coverage,
            "tokens": row["tokens"],
            "finding_count": len(row["findings"]),
            "estimates": estimates,
        })
    totals = run_report.aggregate(rows)
    if (totals["tokens"] != snapshot["totals"]["tokens"] or
            totals["coverage"]["state"] != snapshot["totals"]["coverage"]["state"]):
        raise ValueError("Inconsistent run totals")
    return {
        "schema_version": 1,
        "project": 1,
        "epoch": snapshot["epoch"],
        "flow": snapshot["command"],
        "runtime": snapshot["runtime"],
        "status": snapshot["status"],
        "duration_ms": rows[indices["coordinator"]]["duration_ms"],
        "tokens": totals["tokens"],
        "coverage": totals["coverage"]["state"],
        "invocations": invocations,
    }


def require_regular_file(path):
    if not stat.S_ISREG(path.stat(follow_symlinks=False).st_mode):
        raise ValueError("Expected a regular file")


def collect_runs(collection, counts):
    selected = {}
    conflicting = set()
    for directory in sorted(collection.iterdir()):
        try:
            if directory.is_symlink():
                raise ValueError("Unexpected symlink")
            if not directory.is_dir():
                continue
            require_regular_file(directory / "run.json")
            state = run_report.load(directory)
            if type(state["schema_version"]) is not int:
                raise ValueError("Invalid run version")
            if state["status"] == "running":
                counts["running"] += 1
                continue
            path = directory / f"epoch-{state['epoch']:04d}.json"
            require_regular_file(path)
            snapshot = run_report.validate_snapshot(run_report.read_json(path), state)
            if (snapshot["status"] != state["status"] or type(snapshot["epoch"]) is not int or
                    type(snapshot["schema_version"]) is not int):
                raise ValueError("Inconsistent seal")
            projected = project_snapshot(snapshot)
            # Compare the entire seal while retaining only the exportable fields.
            digest = hashlib.sha256(run_report.encode(snapshot).encode("utf-8")).digest()
        except (OSError, ValueError, TypeError, ArithmeticError, RecursionError):
            counts["invalid"] += 1
            continue

        identity = state["run_id"]
        previous = selected.get(identity)
        if previous is not None:
            counts["duplicate"] += 1
            previous_digest, previous_record = previous
            if projected["epoch"] < previous_record["epoch"]:
                continue
            if projected["epoch"] == previous_record["epoch"]:
                if digest != previous_digest:
                    conflicting.add(identity)
                continue
        selected[identity] = digest, projected
        conflicting.discard(identity)

    counts["invalid"] += len(conflicting)
    return [record for identity, (_, record) in selected.items() if identity not in conflicting]


def publish(destination, records):
    fd, temporary = tempfile.mkstemp(prefix=".telemetry-", dir=destination.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            for ordinal, record in enumerate(records, 1):
                stream.write(run_report.encode({"run": ordinal, **record}) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, destination)
    finally:
        os.unlink(temporary)


def export_command(args):
    counts = dict.fromkeys(("exported", "running", "duplicate", "invalid",
                            "measured", "partial", "unavailable"), 0)
    try:
        collection = run_report.safe_path(args.project / ".enki" / "runs")
        destination = run_report.safe_path(args.output)
        ancestors = (destination.parent, *destination.parent.parents)
        aliases_collection = any(
            ancestor.exists() and collection.samefile(ancestor) for ancestor in ancestors
        )
        if destination.exists() or destination.is_relative_to(collection) or aliases_collection:
            raise ValueError("Unsafe destination")
        records = collect_runs(collection, counts)
        if records:
            publish(destination, records)
    except (OSError, ValueError):
        print("Telemetry export requires a readable run collection and a fresh destination outside it.",
              file=sys.stderr)
        return 2
    counts["exported"] = len(records)
    for record in records:
        counts[record["coverage"]] += 1
    print(run_report.encode(counts))
    return 0 if records and not counts["invalid"] else 2


def add_parser(subparsers):
    telemetry = subparsers.add_parser("telemetry", help="Export local command measurements.")
    commands = telemetry.add_subparsers(dest="telemetry_command", required=True)
    export = commands.add_parser("export", help="Write sealed run measurements as JSONL.")
    export.add_argument("project", type=Path, help="Project root containing .enki/runs.")
    export.add_argument("--output", type=Path, required=True, help="New output file.")
    export.set_defaults(func=export_command)
