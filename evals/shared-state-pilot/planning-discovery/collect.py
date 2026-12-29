"""Export the plans and observed reads; judgments about a plan are recorded separately."""

import argparse
import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

from run import save, snapshot


def events(path):
    with path.open() as stream:
        return [json.loads(line) for line in stream if line.strip()]


def timestamp(text):
    return datetime.fromisoformat(text).timestamp()


def sessions(folder, destination):
    roles = []
    first_spawn = None
    final_at = None
    for transcript in sorted((folder / "client/sessions").rglob("*.jsonl")):
        history = events(transcript)
        meta = history[0]["payload"]
        role = meta.get("agent_role") or "coordinator"
        complete = []
        task_started = None
        for e in history:
            payload = e.get("payload", {})
            if (
                role == "coordinator"
                and payload.get("type") == "function_call"
                and payload.get("name") == "spawn_agent"
            ):
                first_spawn = min(
                    t for t in (first_spawn, timestamp(e["timestamp"])) if t is not None
                )
            if e["type"] == "event_msg":
                if payload.get("type") == "task_started":
                    task_started = e["timestamp"]
                elif payload.get("type") == "task_complete" and task_started:
                    complete.append(
                        (e["timestamp"], payload.get("last_agent_message") or "")
                    )
        if role == "coordinator" and complete:
            final_at = timestamp(complete[-1][0])
        if role != "coordinator" and complete:
            (destination / f"{role}-{meta['id']}.md").write_text(complete[-1][1] + "\n")
        roles.append({"role": role, "thread": meta["id"], "completed": bool(complete)})
    return roles, first_spawn, final_at


def collect(root, dest):
    design = json.loads((root / "design.json").read_text())
    datasets = json.loads((root / "datasets.json").read_text())
    for arm, p in design["projects"].items():
        assert snapshot(p) == datasets[arm], "Database contents changed during planning"
    dest.mkdir(parents=True, exist_ok=True)
    save(dest / "design.json", design)
    save(dest / "datasets.json", datasets)
    result = []
    for token, arm in design["sessions"]:
        folder = root / token
        output = dest / token
        output.mkdir(exist_ok=True)
        outcome = json.loads((folder / "outcome.json").read_text())
        final = (folder / "final.txt").read_text()
        (output / "coordinator.md").write_text(final)
        roles, spawn, ended = sessions(folder, output)
        reads = events(folder / "reads.jsonl")
        save(
            output / "reads.json",
            [
                {k: v for k, v in read.items() if k != "response"}
                | {
                    "response_sha256": hashlib.sha256(
                        json.dumps(read["response"], ensure_ascii=False).encode()
                    ).hexdigest()
                }
                for read in reads
            ],
        )
        for read in reads:
            for record in read["body_ids"]:
                assert read["response"] == datasets[arm]["records"][record]
        # Keep the actual plan referenced in the final answer, including a draft on a clarification pause.
        checkout = (folder / "atlas").resolve()
        candidates = {p for p in (checkout / ".enki/runs").rglob("*.md")}
        candidates.update(
            p
            for p in (checkout / "docs/llm/decisions").glob("*.md")
            if p.name[:4].isdigit() and int(p.name[:4]) >= 4
        )
        for link in re.findall(r"\]\(([^()]+)\)", final):
            val = Path(re.sub(r":\d+$", "", link)).resolve()
            if val.is_relative_to(checkout) and val.suffix == ".md" and val.is_file():
                candidates.add(val)
        for path in candidates:
            out = output / "artifacts" / path.relative_to(checkout)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(path.read_bytes())
        policy_times = [timestamp(r["at"]) for r in reads if "ADR-032" in r["body_ids"]]
        epochs = [
            json.loads(p.read_bytes())
            for p in (folder / "atlas/.enki/runs").glob("*/epoch-*.json")
        ]
        files = subprocess.check_output(
            [
                "git",
                "-C",
                str(folder / "atlas"),
                "status",
                "--short",
                "--",
                "src",
                "tests",
            ],
            text=True,
        )
        result.append(
            dict(
                arm=arm,
                **outcome,
                roles=roles,
                flow_status=[e.get("status") for e in epochs],
                full_policy_read=bool(policy_times),
                policy_before_final=bool(
                    ended and policy_times and min(policy_times) < ended
                ),
                policy_before_first_delegation=bool(
                    spawn and policy_times and min(policy_times) < spawn
                ),
                experiment_read=any("EXP-057" in r["body_ids"] for r in reads),
                read_requests=len(reads),
                application_changes=files,
                final_sha256=hashlib.sha256(final.encode()).hexdigest(),
            )
        )
    save(dest / "observations.json", result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    collect(args.archive, args.destination)
