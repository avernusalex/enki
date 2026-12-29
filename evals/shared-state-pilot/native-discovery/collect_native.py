"""Export native-memory test evidence, preserving plans for human quality scoring."""

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "end-to-end"))
sys.path.insert(0, str(HERE.parent / "planning-discovery"))

from collect import timestamp
from experiment_support import read_transcript
from measure import logs, read, retry_delays, usage
from run import save


def archive_plans(checkout, destination):
    paths = [
        *(checkout / "docs/llm/milestones").glob("09*.md"),
        *(checkout / "docs/llm/decisions").glob("000[4-9]*.md"),
        *(checkout / ".enki/runs").rglob("*.md"),
    ]
    for path in paths:
        out = destination / "artifacts" / path.relative_to(checkout)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, out)


def compact_json(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def sessions(folder, destination):
    roles = []
    first_spawn = None
    final_at = None
    for path in sorted((folder / "client/sessions").rglob("*.jsonl")):
        history, partial = read_transcript(path)
        meta = history[0]["payload"] if history else {}
        role = meta.get("agent_role") or ("coordinator" if history else None)
        thread = meta.get("id")
        started = False
        completion = None
        for event in history:
            payload = event.get("payload", {})
            if (role == "coordinator" and payload.get("type") == "function_call"
                    and payload.get("name") == "spawn_agent"):
                at = timestamp(event["timestamp"])
                first_spawn = at if first_spawn is None else min(first_spawn, at)
            if event["type"] == "event_msg":
                if payload.get("type") == "task_started":
                    started = True
                elif started and payload.get("type") == "task_complete":
                    completion = (event["timestamp"], payload.get("last_agent_message") or "")
        if completion is not None:
            if role == "coordinator":
                final_at = timestamp(completion[0])
            else:
                (destination / f"{role}-{thread}.md").write_text(completion[1] + "\n")
        result = {"role": role, "thread": thread, "completed": completion is not None}
        if partial or not history:
            result.update(transcript=path.name, partial_reason=partial or "empty transcript")
        roles.append(result)
    return roles, first_spawn, final_at


def visible_recall_output(reader):
    successful = []
    transcript = reader / "stdout.jsonl"
    if not transcript.is_file():
        return successful, None
    events, partial = read_transcript(transcript)
    for event in events:
        if event.get("type") != "item.completed":
            continue
        item = event.get("item", {})
        command = item.get("command", "")
        if "memory.py recall" not in command or item.get("exit_code") != 0:
            continue
        output = item.get("aggregated_output", "")
        successful.append(
            {
                "command": command,
                "includes_adr_and_experiment": "ADR-032" in output
                and "EXP-057" in output,
                "output_sha256": hashlib.sha256(output.encode()).hexdigest(),
            }
        )
    return successful, partial


def collect(root: Path, dest: Path):
    design = read(root / "design.json")
    data = read(root / "datasets.json")
    dest.mkdir(parents=True, exist_ok=True)
    save(dest / "design.json", design)
    save(dest / "datasets.json", data)
    save(dest / "data_after.json", read(root / "data_after.json"))
    if "source_manifest" in design or (root / "source.json").is_file():
        shutil.copyfile(root / "source.json", dest / "source.json")
    all_results = []
    for token, arm, n in design["trials"]:
        case = root / token
        output = dest / token
        output.mkdir(exist_ok=True)
        process = read(case / "reader/process.json")
        binding = read(case / "binding.json")
        assert binding["project"] == design["cases"][arm]["project"]
        assert process["prompt"] == design["prompt"]
        final = case / "reader/final.md"
        final_unavailable = None
        if final.is_file():
            shutil.copyfile(final, output / "coordinator.md")
        else:
            final_unavailable = f"final.md missing (process exit {process['exit']})"
        archive_plans(case / "atlas", output)
        roles, first_spawn, final_at = sessions(case / "reader", output)
        billing = usage(case / "reader/client")
        native_recall, stdout_partial = visible_recall_output(case / "reader")
        requests = []
        complete_recall_at = []
        knowledge = {(r["id"], r["version"]): r for r in data[arm]["knowledge_history"]}
        expected_adr = 2 if arm == "lifted" else 1
        for row in logs(case / "requests.jsonl"):
            response = row["response"]
            assert row["payload"]["p"] == binding["project"], row["payload"]
            recs = (
                response
                if row["path"] == "/rpc/recall" and row["status"] == 200
                else []
            )
            ids = [(r["id"], r["version"]) for r in recs]
            for i, record in zip(ids, recs, strict=True):
                assert record == knowledge[i], i
            if ("ADR-032", expected_adr) in ids and ("EXP-057", 1) in ids:
                complete_recall_at.append(timestamp(row["at"]))
            requests.append(
                {k: v for k, v in row.items() if k != "response"}
                | {
                    "records": [
                        {"id": r["id"], "version": r["version"], "branch": r["branch"]}
                        for r in recs
                    ],
                    "response_compact_json_bytes": len(compact_json(response)),
                    "response_sha256": hashlib.sha256(
                        compact_json(response)
                    ).hexdigest(),
                },
            )
        save(output / "requests.json", requests)
        save(output / "binding.json", binding)
        statuses = [
            read(p)["status"]
            for p in (case / "atlas/.enki/runs").glob("*/epoch-*.json")
        ]
        all_results.append(
            {
                "token": token,
                "arm": arm,
                "repeat": n,
                "binding": binding,
                **process,
                "flow_status": statuses,
                "final_unavailable_reason": final_unavailable,
                "roles": roles,
                "rpc_requests": len(requests),
                "native_recall_commands": native_recall,
                "stdout_partial_reason": stdout_partial,
                "correct_adr_and_experiment_before_final": bool(
                    final_at
                    and complete_recall_at
                    and min(complete_recall_at) < final_at
                ),
                "correct_adr_and_experiment_before_first_delegation": bool(
                    first_spawn
                    and complete_recall_at
                    and min(complete_recall_at) < first_spawn
                ),
                "scheduled_provider_retries": retry_delays(case / "reader"),
                "billing": billing,
            }
        )
        print(
            arm,
            n,
            token,
            process["seconds"],
            statuses,
            len(requests),
            billing["usd"] if billing else None,
            all_results[-1]["correct_adr_and_experiment_before_first_delegation"],
        )
    save(dest / "observations.json", all_results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    collect(args.archive.resolve(), args.output.resolve())
