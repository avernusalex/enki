"""Public terminal telemetry export exercised with local sealed run reports."""
from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys

import pytest

from boundary_support import REPO_ROOT
from enki import run_report
from test_run_report import event, finish, invoke, report_cli as report_cli, row, start


PRIVATE = "PRIVATE_ТЕЛЕМЕТРИЯ"
TALLY = {
    "input_tokens": 1_000_000,
    "cached_input_tokens": 200_000,
    "output_tokens": 100_000,
    "reasoning_output_tokens": 25_000,
    "total_tokens": 1_100_000,
}
ESTIMATES_UNAVAILABLE = {"api_standard_short_usd": None, "codex_standard_credits": None}


@pytest.fixture
def project(tmp_path, report_cli):
    work = tmp_path.resolve() / PRIVATE
    work.mkdir()
    runs = work / ".enki" / "runs"
    runs.mkdir(parents=True)
    (work / "private-source.py").write_text(f'raise RuntimeError("{PRIVATE}")\n')

    def make_run(directory, runtime="codex"):
        run_args = [
            "--root", work, "--run-dir", runs / directory,
            "--sessions-dir", work / "sessions", "--runtime", runtime,
            "--thread-id", PRIVATE + "-thread", "--turn-id", PRIVATE + "-turn",
            "--command", "full",
        ]
        return start(report_cli, run_args)

    return work, runs, make_run


def export(project, destination):
    env = dict(os.environ, PYTHONPATH=str(REPO_ROOT / "src"))
    result = subprocess.run(
        [sys.executable, "-B", "-m", "enki.cli", "telemetry", "export",
         str(project), "--output", str(destination)],
        cwd=project.parent, env=env, text=True, capture_output=True, check=False,
    )
    assert "unrecognized arguments" not in result.stderr, result.stderr
    return result


def read_rows(destination):
    return [json.loads(line) for line in destination.read_text(encoding="utf-8").splitlines()]


def read_summary(result, expected):
    assert result.returncode == expected, result.stdout + result.stderr
    return json.loads(result.stdout)


def tree_bytes(directory):
    return {path.relative_to(directory): path.read_bytes()
            for path in directory.rglob("*") if path.is_file()}


def store_snapshot(run, snapshot):
    (run / f"epoch-{snapshot['epoch']:04d}.json").write_text(
        json.dumps(snapshot, ensure_ascii=False) + "\n", encoding="utf-8"
    )


@pytest.mark.parametrize("runtime,credits", [("codex", 65.5), ("claude", None)])
def test_telemetry_export_projects_ordered_allowlisted_metrics(project, report_cli, runtime, credits):
    work, runs, make_run = project
    run = make_run("private-run", runtime)
    invoke_payload = invoke(PRIVATE + "-developer", model="gpt-6.2-sol", effort="high", summary=PRIVATE)
    event(report_cli, run, invoke_payload)
    event(report_cli, run, invoke(PRIVATE + "-nested", parent_id=invoke_payload["invocation_id"],
                                  role=PRIVATE, model=PRIVATE, effort=PRIVATE))
    event(report_cli, run, {"type": "complete", "event_id": PRIVATE + "-done",
                            "invocation_id": invoke_payload["invocation_id"], "status": "completed",
                            "summary": PRIVATE, "findings": [PRIVATE]})
    _, snapshot = finish(report_cli, run)
    dev = row(snapshot, invoke_payload["invocation_id"])
    row(snapshot, "coordinator")["duration_ms"] = 2420
    dev.update(duration_ms=1200, tokens=dict(TALLY), coverage={"state": "measured", "reason": PRIVATE})
    snapshot["totals"] = run_report.aggregate(snapshot["invocations"])
    store_snapshot(run, snapshot)
    original = tree_bytes(runs)
    destination = work.parent / "telemetry.jsonl"

    result = export(work, destination)

    summary = read_summary(result, 0)
    assert summary["exported"] == 1
    assert summary["partial"] == 1
    [record] = read_rows(destination)
    assert set(record) == {"schema_version", "project", "run", "epoch", "flow", "runtime",
                           "status", "duration_ms", "tokens", "coverage", "invocations"}
    assert (record["schema_version"], record["project"], record["run"], record["epoch"]) == (1, 1, 1, 1)
    assert (record["flow"], record["status"], record["runtime"], record["duration_ms"]) == (
        "full", "completed", runtime, 2420
    )
    assert record["coverage"] == "partial" and record["tokens"] == TALLY
    coordinator, developer, nested = record["invocations"]
    assert [(item["index"], item["parent"], item["role"]) for item in record["invocations"]] == [
        (0, None, "coordinator"), (1, 0, "developer"), (2, 1, "other")
    ]
    assert set(developer) == {"index", "parent", "role", "model", "effort", "status",
                              "duration_ms", "coverage", "tokens", "finding_count", "estimates"}
    assert (developer["model"], developer["effort"], developer["status"]) == ("gpt-6.2-sol", "high", "completed")
    assert developer["duration_ms"] == 1200 and developer["finding_count"] == 1
    assert developer["coverage"] == "measured" and developer["tokens"] == TALLY
    assert developer["estimates"]["api_standard_short_usd"] == pytest.approx(2.62)
    assert developer["estimates"]["codex_standard_credits"] == credits
    assert coordinator["coverage"] == "unavailable"
    assert coordinator["tokens"] == dict.fromkeys(TALLY)
    assert coordinator["estimates"] == ESTIMATES_UNAVAILABLE
    assert nested["model"] is None and nested["effort"] is None
    assert nested["estimates"] == ESTIMATES_UNAVAILABLE
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600
    export_text = destination.read_text() + result.stdout + result.stderr
    for private_value in (PRIVATE, str(work), snapshot["run_id"], snapshot["sealed_at"]):
        assert private_value not in export_text
    assert tree_bytes(runs) == original


def test_telemetry_export_selects_latest_cumulative_epoch(project, report_cli):
    work, runs, make_run = project
    run = make_run("b-current")
    event(report_cli, run, {"type": "pause", "event_id": "pause"})
    finish(report_cli, run, "paused")
    shutil.copytree(run, runs / "a-older-copy")
    event(report_cli, run, {"type": "resume", "event_id": "resume"})
    _, snapshot = finish(report_cli, run)
    coordinator = row(snapshot, "coordinator")
    coordinator.update(duration_ms=6400, model=PRIVATE, tokens=dict(TALLY),
                       coverage={"state": "measured", "reason": PRIVATE})
    snapshot["totals"] = run_report.aggregate(snapshot["invocations"])
    store_snapshot(run, snapshot)
    destination = work.parent / "telemetry.jsonl"

    result = export(work, destination)

    assert read_summary(result, 0)["exported"] == 1
    [record] = read_rows(destination)
    assert (record["epoch"], record["status"], record["duration_ms"]) == (2, "completed", 6400)
    assert record["tokens"] == TALLY, "Cumulative epoch counters must be exported once"
    [coordinator] = record["invocations"]
    assert coordinator["model"] is None
    assert coordinator["estimates"] == ESTIMATES_UNAVAILABLE


def test_telemetry_export_collapses_identical_copies(project, report_cli):
    work, runs, make_run = project
    run = make_run("a-original")
    finish(report_cli, run)
    shutil.copytree(run, runs / "b-copy")
    destination = work.parent / "telemetry.jsonl"

    result = export(work, destination)

    summary = read_summary(result, 0)
    assert summary["duplicate"] == 1 and summary["exported"] == 1
    assert len(read_rows(destination)) == 1


@pytest.mark.parametrize("defect", ["malformed", "bad-totals", "bad-status", "conflict", "symlink"])
def test_telemetry_export_keeps_valid_subset_and_counts_exclusions(project, report_cli, defect):
    work, runs, make_run = project
    finish(report_cli, make_run("valid"), "interrupted")
    run = make_run("b-invalid")
    _, snapshot = finish(report_cli, run)
    sealed_path = run / "epoch-0001.json"
    if defect == "malformed":
        sealed_path.write_text(PRIVATE)
    elif defect == "bad-totals":
        snapshot["totals"]["tokens"] = dict(TALLY)
        store_snapshot(run, snapshot)
    elif defect == "bad-status":
        snapshot["status"] = "failed"
        store_snapshot(run, snapshot)
    elif defect == "conflict":
        copy = runs / "a-conflicting-copy"
        shutil.copytree(run, copy)
        row(snapshot, "coordinator")["duration_ms"] += 1
        store_snapshot(copy, snapshot)
    elif defect == "symlink":
        external = work.parent / "outside.json"
        sealed_path.rename(external)
        sealed_path.symlink_to(external)
    make_run("running")
    original = tree_bytes(runs)
    destination = work.parent / "telemetry.jsonl"

    result = export(work, destination)

    summary = read_summary(result, 2)
    assert summary["exported"] == 1 and summary["invalid"] >= 1 and summary["running"] == 1
    [record] = read_rows(destination)
    assert record["status"] == "interrupted"
    assert record["coverage"] == "unavailable" and record["tokens"] == dict.fromkeys(TALLY)
    assert PRIVATE not in result.stdout + result.stderr
    assert tree_bytes(runs) == original


def test_telemetry_export_running_only_leaves_no_output(project):
    work, _, make_run = project
    make_run("running-only")
    destination = work.parent / "telemetry.jsonl"

    result = export(work, destination)

    summary = read_summary(result, 2)
    assert summary["running"] == 1 and summary["exported"] == 0
    assert not destination.exists()


@pytest.mark.parametrize("case", ["existing-output", "output-symlink", "output-in-collection", "collection-symlink"])
def test_telemetry_export_unsafe_path_preserves_existing_files(project, report_cli, case):
    work, runs, make_run = project
    finish(report_cli, make_run("valid"))
    marker = work.parent / "preserve.jsonl"
    marker.write_bytes(b"keep these bytes\n")
    output = work.parent / "telemetry.jsonl"
    if case == "existing-output":
        output = marker
    elif case == "output-symlink":
        output.symlink_to(marker)
    elif case == "output-in-collection":
        output = runs / output.name
    elif case == "collection-symlink":
        moved = work.parent / "outside"
        runs.rename(moved)
        runs.symlink_to(moved, target_is_directory=True)
    original = tree_bytes(runs)

    result = export(work, output)

    assert result.returncode == 2, result.stdout + result.stderr
    assert marker.read_bytes() == b"keep these bytes\n"
    if case == "output-symlink":
        assert output.is_symlink() and output.readlink() == marker
    elif case != "existing-output":
        assert not output.exists()
    assert tree_bytes(runs) == original


def test_telemetry_export_rejects_output_under_collection_directory_identity(project, report_cli):
    work, runs, make_run = project
    finish(report_cli, make_run("valid"))
    aliased_runs = work / ".ENKI" / "RUNS"
    # Case-sensitive filesystems still exercise the nested output boundary.
    directory = aliased_runs if aliased_runs.exists() and aliased_runs.samefile(runs) else runs
    output = directory / "valid" / "telemetry.jsonl"
    original = tree_bytes(runs)

    result = export(work, output)

    assert result.returncode == 2, "An alternate collection path must not permit writes within it"
    assert not output.exists()
    assert tree_bytes(runs) == original
