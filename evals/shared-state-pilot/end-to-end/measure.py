"""Export blind-plan evidence and compute comparable full-session token estimates."""

import argparse
import json
import math
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "src"))
sys.path.insert(0, str(HERE.parent / "planning-discovery"))
import run as pilot

from enki.run_report import report_estimates
from experiment_support import read_transcript


def read(path):
    return json.loads(path.read_text())


def logs(path):
    with path.open() as fp:
        return [json.loads(s) for s in fp if s.strip()]


def usage(client):
    roles = []
    for f in sorted((client / "sessions").rglob("*.jsonl")):
        events, partial = read_transcript(f)
        integrity = {"partial_reason": partial} if partial else {}
        if not events:
            roles.append({
                "id": None, "transcript": f.name, "role": None, "model": None,
                "tokens": None, "usd": None, "credits": None,
                "unavailable_reason": "empty transcript",
                **integrity,
            })
            continue
        meta = events[0]["payload"]
        # A fork can serialize its parent's context in the creation batch. Attribute
        # only model contexts attached to actual usage of this client thread.
        model_at_sample = None
        models = set()
        first_usage = None
        for e in events:
            payload = e["payload"]
            if e["type"] == "turn_context":
                model_at_sample = payload["model"]
            elif payload.get("type") == "token_count" and payload.get("info"):
                models.add(model_at_sample)
                if first_usage is None:
                    first_usage = payload["info"]
        if first_usage is None:
            roles.append({
                "id": meta["id"], "role": meta.get("agent_role") or "coordinator",
                "model": None, "tokens": None, "usd": None, "credits": None,
                "unavailable_reason": "no token_count sample",
                **integrity,
            })
            continue
        assert (
            first_usage["total_token_usage"]["total_tokens"]
            == first_usage["last_token_usage"]["total_tokens"]
        ), f
        assert len(models) == 1, (f, models)
        model = models.pop()
        totals = [
            e["payload"]["info"]["total_token_usage"]
            for e in events
            if e["payload"].get("type") == "token_count" and e["payload"].get("info")
        ]
        assert totals, f
        t = totals[-1]
        assert all(x["total_tokens"] <= t["total_tokens"] for x in totals)
        counts = {
            "input_no_cache": t["input_tokens"] - t["cached_input_tokens"],
            "cached_input": t["cached_input_tokens"],
            "output": t["output_tokens"],
            "coverage": "measured",
        }
        estimates = report_estimates(counts, model, "codex")
        assert estimates["api_standard_short_usd"]["value"] is not None, model
        roles.append(
            {
                "id": meta["id"],
                "role": meta.get("agent_role") or "coordinator",
                "model": model,
                "tokens": t,
                "usd": estimates["api_standard_short_usd"]["value"],
                "credits": estimates["codex_standard_credits"]["value"],
                **integrity,
            }
        )
    ids = [r["id"] for r in roles if r["id"] is not None]
    assert len(set(ids)) == len(ids)
    measured = [r for r in roles if r["tokens"] is not None]
    incomplete = len(measured) != len(roles) or any(r.get("partial_reason") for r in roles)
    return {
        "roles": roles,
        "coverage": "unavailable" if not measured else "partial" if incomplete else "measured",
        "usd": round(sum(r["usd"] for r in measured), 6) if measured else None,
        "credits": round(sum(r["credits"] for r in measured), 4) if measured else None,
        "total_tokens": sum(r["tokens"]["total_tokens"] for r in measured) if measured else None,
    }


def retry_delays(folder):
    path = folder / "stderr.log"
    text = path.read_text() if path.is_file() else ""
    delays = []
    for line in text.splitlines():
        match = re.search(r"retrying sampling request \(\d+/\d+ in ([0-9.]+)s\)", line)
        if match:
            cause = (
                "429"
                if "429" in line
                else "capacity"
                if "at capacity" in line
                else "other"
            )
            delays.append({"seconds": float(match[1]), "cause": cause})
    return delays


def pct95(vals):
    return sorted(vals)[math.ceil(0.95 * len(vals)) - 1] if vals else None


def measure(root, out, old):
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    design = read(root / "design.json")
    pilot.save(out / "design.json", design)
    if "source_manifest" in design or (root / "source.json").is_file():
        shutil.copyfile(root / "source.json", out / "source.json")
    for arm, token in design["cases"].items():
        folder = root / token
        dest = out / arm
        dest.mkdir(exist_ok=True)
        record = read(folder / "handoff.json")
        raw = logs(folder / "requests.jsonl")
        result = {"project": read(folder / "manifest.json")["project"]}
        for phase, ws in [("writer", "workspace-a"), ("reader", "workspace-b")]:
            job = folder / phase
            checkout = folder / ws
            requests = [e for e in raw if e["phase"] == phase]
            times = [e["ms"] for e in requests]
            # Keep timed requests, result versions and queries; the database evidence carries full policy bodies.
            audit = []
            for e in requests:
                q = e["query"]
                response = e["response"]
                seen = (
                    [
                        {
                            k: x[k]
                            for k in ("id", "version", "disposition", "branch")
                            if k in x
                        }
                        for x in response
                        if isinstance(x, dict)
                    ]
                    if isinstance(response, list)
                    else []
                )
                audit.append(
                    {
                        "at": e["at"],
                        "path": e["path"],
                        "query": q,
                        "status": e["status"],
                        "ms": e["ms"],
                        "rows": seen,
                        "full_read": [
                            (x["id"], x["version"])
                            for x in response
                            if isinstance(x, dict) and "body" in x
                        ]
                        if isinstance(response, list)
                        else [],
                    }
                )
            pilot.save(dest / (phase + "-requests.json"), audit)
            full = [pair for e in audit for pair in e["full_read"]]
            epochs = [
                read(f)["status"]
                for f in (checkout / ".enki/runs").glob("*/epoch-*.json")
            ]
            result[phase] = dict(
                **read(job / "process.json"),
                **usage(job / "client"),
                flow_status=epochs,
                scheduled_provider_retries=retry_delays(job),
                http=len(times),
                status_counts=dict(Counter(e["status"] for e in requests)),
                sum_rpc_ms=round(sum(times), 2),
                p95_rpc_ms=pct95(times),
                full_read=sorted({tuple(x) for x in full}),
            )
            final = job / "final.md"
            if final.is_file():
                shutil.copyfile(final, dest / (phase + ".md"))
            else:
                result[phase]["final_unavailable_reason"] = (
                    f"final.md missing (process exit {result[phase]['exit']})"
                )
            if phase == "reader":
                for rel in [
                    "docs/llm/milestones/09-preview.md",
                    *[
                        str(f.relative_to(checkout))
                        for f in (checkout / ".enki/runs").rglob("*.md")
                    ],
                    *[
                        str(f.relative_to(checkout))
                        for f in (checkout / "docs/llm/decisions").glob("000[4-9]*.md")
                    ],
                ]:
                    if not (checkout / rel).is_file():
                        continue
                    target = dest / "artifacts" / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(checkout / rel, target)
                native = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        ".enki/tasks.py",
                        "get",
                        "--root",
                        ".",
                        "--id",
                        "T-013",
                    ],
                    cwd=checkout,
                    check=False,
                    capture_output=True,
                    text=True,
                )
                result["native_task_lookup"] = {
                    "exit": native.returncode,
                    "message": (native.stdout + native.stderr).strip(),
                }
        # Existence of the named source file at the written record's revision is an independent reproducibility check.
        exp = next((x for x in record["records"] if x["id"] == "EXP-057"), {})
        if exp:
            writer = folder / "workspace-a"
            rev = exp["revision"]
            show = subprocess.check_output(
                ["git", "show", rev + ":src/replay.py"], cwd=writer, text=True
            )
            result["record_revision_contains_final_fix"] = (
                writer / "src/replay.py"
            ).read_text() == show
            with tempfile.TemporaryDirectory() as tmp:
                clean = Path(tmp)
                (clean / "src").mkdir()
                (clean / "src/replay.py").write_text(show)
                (clean / "replay_check.py").write_bytes(
                    subprocess.check_output(
                        ["git", "show", rev + ":replay_check.py"], cwd=writer
                    )
                )
                replay = subprocess.run(
                    [sys.executable, "-B", "replay_check.py"],
                    cwd=clean,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                result["replay_at_evidence_revision"] = {
                    "exit": replay.returncode,
                    "output": replay.stdout.strip(),
                }
            has_source = subprocess.run(
                ["git", "cat-file", "-e", rev + "^{commit}"],
                cwd=folder / "workspace-b",
                capture_output=True,
                check=False,
            )
            result["evidence_revision_in_new_clone"] = has_source.returncode == 0
        current = [
            r
            for r in pilot.rows("knowledge_history", result["project"])
            if r["id"] in {"ADR-032", "EXP-057"}
        ]

        def order(r):
            return (r["id"], r["version"])

        result["knowledge_unchanged_during_planning"] = sorted(
            current, key=order
        ) == sorted(record["records"], key=order)
        assert result["knowledge_unchanged_during_planning"], arm
        result["reader_writes"] = [
            r["path"]
            for r in raw
            if r["phase"] == "reader"
            and r["path"] in {"/rpc/claim", "/rpc/publish", "/rpc/checkpoint"}
        ]
        assert not result["reader_writes"]
        if design.get("independent_committee_record"):
            minutes = [
                x
                for x in pilot.rows("knowledge_history", result["project"])
                if x["id"] == "P-418"
            ]
            assert len(minutes) == 1
            pilot.save(dest / "minutes.json", minutes[0])
        pilot.save(dest / "handoff.json", record)
        result["stamped_pair"] = record["written"]
        local_task = read(folder / "workspace-a/docs/llm/tasks/T-013.json")
        result["local_task_status"] = local_task["status"]
        result["local_task_last_event"] = local_task["history"][-1]
        result["remote_task_status"] = record["task"]["task"]["status"]
        result["replay"] = [record["replay_exit"], record["replay_stdout"].strip()]
        results[arm] = result
    baseline = []
    if old:
        for token, arm in read(old / "design.json")["sessions"]:
            f = old / token
            o = read(f / "outcome.json")
            u = usage(f / "client")
            baseline.append(
                dict(
                    arm=arm,
                    token=token,
                    seconds=o["seconds"],
                    http=len(logs(f / "reads.jsonl")),
                    **u,
                )
            )
    pilot.save(out / "measurements.json", results)
    pilot.save(out / "baseline.json", baseline)
    if (root / "interruption.json").exists():
        shutil.copyfile(root / "interruption.json", out / "interruption.json")
    if (root / "evidence-transfer.json").exists():
        shutil.copyfile(root / "evidence-transfer.json", out / "evidence-transfer.json")
    if (root / "contracts.json").exists():
        shutil.copyfile(root / "contracts.json", out / "contracts.json")
    for arm, case in results.items():
        print(arm, case["stamped_pair"], case["remote_task_status"])
        for phase in ["writer", "reader"]:
            r = case[phase]
            print(
                phase,
                r["seconds"],
                r["usd"],
                r["credits"],
                r["total_tokens"],
                r["http"],
                r["p95_rpc_ms"],
                r["flow_status"],
                r["full_read"],
            )
    if baseline:
        for arm in ["restricted", "control"]:
            b = [r for r in baseline if r["arm"] == arm]
            print(
                "old median",
                arm,
                *(
                    statistics.median(values) if values else None
                    for k in ("seconds", "usd", "http")
                    for values in [[r[k] for r in b if r[k] is not None]]
                ),
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("archive", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--baseline", type=Path)
    a = p.parse_args()
    measure(a.archive.resolve(), a.output.resolve(), a.baseline)
