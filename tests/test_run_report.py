"""Command reporting contracts exercised through the public CLI and renderer."""
from __future__ import annotations

import importlib
import json
from pathlib import Path
import re
import tomllib

import pytest

from boundary_support import REPO_ROOT


TOKEN_KEYS = {
    "input_tokens", "cached_input_tokens", "output_tokens",
    "reasoning_output_tokens", "total_tokens",
}


@pytest.fixture
def report_cli(capsys):
    def call(*args, expected=0):
        # Import at the public boundary so missing implementation is an intended red.
        main = importlib.import_module("enki.run_report").main
        code = main(list(map(str, args)))
        output = capsys.readouterr()
        assert code == expected, output.out + output.err
        result = json.loads(output.out)
        assert isinstance(result, dict), "Every operation returns one JSON object"
        if expected == 0:
            assert {"schema_version", "run_id", "run_dir", "status", "epoch"} <= result.keys()
            assert result["schema_version"] == 1
        else:
            assert result.get("error"), "Rejected input must explain its error"
        return result
    return call


@pytest.fixture
def run_args(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    return ["--root", root, "--command", "full", "--runtime", "codex",
            "--thread-id", "root-thread", "--turn-id", "root-turn",
            "--run-dir", tmp_path / "run", "--sessions-dir", tmp_path / "sessions"]


def start(report_cli, run_args):
    return Path(report_cli("start", *run_args)["run_dir"])


def event(report_cli, run, payload, expected=0):
    return report_cli("event", "--run-dir", run, "--event-json", json.dumps(payload), expected=expected)


def invoke(invocation_id="dev-1", **extra):
    return {"event_id": "invoke-" + invocation_id, "type": "invoke",
            "invocation_id": invocation_id, "role": "developer", **extra}


def finish(report_cli, run, status="completed"):
    result = report_cli("finish", "--run-dir", run, "--status", status)
    for key in ("report_path", "fragment_path", "snapshot_path"):
        assert Path(result[key]).is_absolute()
        assert Path(result[key]).is_file()
    return result, json.loads(Path(result["snapshot_path"]).read_text())


def row(snapshot, ident):
    return next(item for item in snapshot["invocations"] if item["id"] == ident)


def test_current_version_matches_package_metadata():
    from enki import __version__

    metadata = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())

    assert __version__ == metadata["project"]["version"] == "0.1.25"


@pytest.mark.parametrize("command,status", [
    ("full", "completed"), ("plan", "failed"), ("iac", "paused"),
    ("audit", "interrupted"), ("sync", "completed"), ("fix", "completed"), ("task", "completed"), ("code", "completed"), ("review", "completed"),
])
def test_run_each_registered_command_seals_versioned_report(report_cli, run_args, command, status):
    run_args[run_args.index("--command") + 1] = command
    run = start(report_cli, run_args)

    result, snapshot = finish(report_cli, run, status)

    assert snapshot["command"] == command
    assert snapshot["runtime"] == "codex"
    assert snapshot["status"] == result["status"] == status
    assert snapshot["epoch"] == 1
    assert {"schema_version", "run_id", "epoch", "command", "runtime", "status",
            "sealed_at", "events", "invocations", "totals", "source_boundary"} <= snapshot.keys()
    assert (run / "run.json").is_file()
    assert (run / "events.jsonl").is_file()
    assert Path(result["snapshot_path"]).name == "epoch-0001.json"
    coordinator = row(snapshot, "coordinator")
    assert {"parent_id", "role", "status", "model", "effort", "duration_ms",
            "tokens", "coverage"} <= coordinator.keys()
    assert TOKEN_KEYS <= coordinator["tokens"].keys()
    assert coordinator["coverage"]["reason"]


def test_start_existing_run_rejects_without_reset(report_cli, run_args):
    run = start(report_cli, run_args)
    original = (run / "run.json").read_bytes()

    report_cli("start", *run_args, expected=2)

    assert (run / "run.json").read_bytes() == original


def test_event_duplicate_is_idempotent_and_conflicting_reuse_rejected(report_cli, run_args):
    run = start(report_cli, run_args)
    payload = invoke(summary="Implement café 🐍")
    event(report_cli, run, payload)
    original = (run / "events.jsonl").read_bytes()

    event(report_cli, run, dict(reversed(list(payload.items()))))
    event(report_cli, run, {**payload, "summary": "different"}, expected=2)

    assert (run / "events.jsonl").read_bytes() == original


@pytest.mark.parametrize("payload", [
    {"event_id": "bad", "type": "unknown"},
    {"event_id": "bad", "type": "invoke", "invocation_id": "dev", "role": "developer", "raw_prompt": "forbidden"},
    {"event_id": "bad", "type": "invoke", "invocation_id": "dev"},
    {"event_id": "bad", "type": "invoke", "invocation_id": "dev", "role": "developer", "parent_id": "absent"},
    {"event_id": "bad", "type": "complete", "invocation_id": "absent", "status": "completed"},
    {"event_id": "bad", "type": "pause", "timestamp": "yesterday"},
    {"type": "pause"},
])
def test_event_invalid_typed_input_rejects_without_journal_write(report_cli, run_args, payload):
    run = start(report_cli, run_args)
    original = (run / "events.jsonl").read_bytes()

    event(report_cli, run, payload, expected=2)

    assert (run / "events.jsonl").read_bytes() == original


def test_event_overlapping_path_and_duplicate_invocation_reject(report_cli, run_args):
    run = start(report_cli, run_args)
    event(report_cli, run, invoke(agent_path="/root/developer"))
    original = (run / "events.jsonl").read_bytes()

    event(report_cli, run, invoke("dev-2", agent_path="/root/developer"), expected=2)
    event(report_cli, run, {**invoke(), "event_id": "new-event"}, expected=2)

    assert (run / "events.jsonl").read_bytes() == original


def test_event_file_preserves_relations_and_safe_result_details(report_cli, run_args, tmp_path):
    run = start(report_cli, run_args)
    event(report_cli, run, invoke("planner", role="planner", model="model-a", effort="high"))
    payload = tmp_path / "event.json"
    payload.write_text(json.dumps(invoke("developer", parent_id="planner", model="model-b", effort="medium")))
    report_cli("event", "--run-dir", run, "--event-file", payload)
    event(report_cli, run, {"event_id": "done", "type": "complete", "invocation_id": "developer",
                            "status": "failed", "findings": ["Expected diagnostic"], "summary": "Failed safely"})

    _, snapshot = finish(report_cli, run, "failed")

    developer = row(snapshot, "developer")
    assert developer["parent_id"] == "planner"
    assert (developer["model"], developer["effort"], developer["status"]) == ("model-b", "medium", "failed")
    assert developer["findings"] == ["Expected diagnostic"]
    assert developer["summary"] == "Failed safely"


@pytest.mark.parametrize("command", ["full", "fix", "task", "code", "review"])
def test_paused_run_resume_seals_new_epoch_and_preserves_prior_snapshot(report_cli, run_args, command):
    run_args[run_args.index("--command") + 1] = command
    source = source_path(run_args)
    append_records(source, *session_records())
    run = start(report_cli, run_args)
    append_records(source, usage_record("first-window"))
    event(report_cli, run, {"event_id": "pause", "type": "pause", "summary": "Need clarification"})
    first, _ = finish(report_cli, run, "paused")
    original = Path(first["snapshot_path"]).read_bytes()
    event(report_cli, run, invoke(), expected=2)
    append_records(source,
        record("turn_context", {"turn_id": "next-turn", "root_turn_id": "next-turn", "model": "gpt-6.2-sol", "effort": "high"}, 10),
        record("event_msg", {"type": "task_started", "turn_id": "next-turn", "started_at": 1793008810}, 10),
        usage_record("during-pause", turn="next-turn", input_tokens=1000, second=11))
    event(report_cli, run, {"event_id": "resume", "type": "resume", "thread_id": "root-thread", "turn_id": "next-turn"})
    append_records(source, usage_record("second-window", turn="next-turn", second=12))
    event(report_cli, run, invoke())
    event(report_cli, run, {"event_id": "done", "type": "complete", "invocation_id": "dev-1", "status": "completed"})

    second, snapshot = finish(report_cli, run)

    assert second["epoch"] == snapshot["epoch"] == 2
    assert snapshot["command"] == command
    assert Path(second["snapshot_path"]).name == "epoch-0002.json"
    assert Path(first["snapshot_path"]).read_bytes() == original
    assert {entry["event_id"] for entry in snapshot["events"]} >= {"pause", "resume", "invoke-dev-1", "done"}
    assert row(snapshot, "coordinator")["tokens"]["total_tokens"] == 28, "Resume sums disjoint windows and excludes paused work"


def test_finish_same_status_is_idempotent_and_terminal_seal_rejects_events(report_cli, run_args):
    run = start(report_cli, run_args)
    first, _ = finish(report_cli, run)
    original = Path(first["snapshot_path"]).read_bytes()

    second, _ = finish(report_cli, run)
    report_cli("finish", "--run-dir", run, "--status", "failed", expected=2)
    event(report_cli, run, invoke(), expected=2)
    event(report_cli, run, {"event_id": "resume", "type": "resume"}, expected=2)

    assert second["snapshot_path"] == first["snapshot_path"]
    assert Path(first["snapshot_path"]).read_bytes() == original


def test_interrupted_run_can_seal_from_persisted_journal(report_cli, run_args):
    run = start(report_cli, run_args)
    event(report_cli, run, invoke())

    result, snapshot = finish(report_cli, run, "interrupted")
    rerender = report_cli("report", "--run-dir", run)

    assert snapshot["status"] == "interrupted"
    assert row(snapshot, "dev-1")["id"] == "dev-1"
    assert rerender["snapshot_path"] == result["snapshot_path"]


@pytest.mark.parametrize("runtime", ["codex", "claude", "opencode"])
def test_missing_or_unsupported_logs_render_null_coverage(report_cli, run_args, runtime):
    run_args[run_args.index("--runtime") + 1] = runtime
    run = start(report_cli, run_args)

    result, snapshot = finish(report_cli, run)

    coordinator = row(snapshot, "coordinator")
    assert coordinator["coverage"]["state"] == "unavailable"
    assert coordinator["coverage"]["reason"]
    assert all(coordinator["tokens"][key] is None for key in TOKEN_KEYS)
    assert snapshot["totals"]["coverage"]["state"] != "measured"
    assert "unavailable" in Path(result["report_path"]).read_text().lower()


def test_report_before_seal_returns_explicit_error(report_cli, run_args):
    run = start(report_cli, run_args)

    report_cli("report", "--run-dir", run, expected=2)

    assert not (run / "report.html").exists()


def test_renderer_hostile_summary_stays_data_and_both_outputs_are_offline_interactive(report_cli, run_args):
    run = start(report_cli, run_args)
    hostile = '</script><script>alert("unsafe")</script><img src=x onerror=alert(1)>'
    event(report_cli, run, invoke(summary=hostile))

    result, snapshot = finish(report_cli, run)

    assert row(snapshot, "dev-1")["summary"] == hostile
    for key in ("report_path", "fragment_path"):
        html = Path(result[key]).read_text()
        assert hostile not in html, "User text must not break out of script or visible-text contexts"
        assert not re.search(r'<(?:script|link|img)\b[^>]*(?:src|href)\s*=\s*[\"\']?https?://', html, re.I)
        assert not re.search(r'\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(', html)
        assert "<script" in html.lower(), "Filtering/sorting must work without a host dependency"
        assert "<table" in html.lower()
        assert "<details" in html.lower(), "Safe invocation details must be expandable"
        assert re.search(r'<(?:input|select)\b', html, re.I), "Agent rows need a filter control"
        assert "timeline" in html.lower()
    fragment = Path(result["fragment_path"]).read_text().lower()
    assert "<html" not in fragment and "<!doctype" not in fragment


def test_symlinked_run_destination_rejected_before_write(report_cli, run_args, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    run = Path(run_args[run_args.index("--run-dir") + 1])
    run.symlink_to(outside, target_is_directory=True)

    report_cli("start", *run_args, expected=2)

    assert list(outside.iterdir()) == []


def test_symlinked_artifact_rejected_without_overwriting_target(report_cli, run_args, tmp_path):
    run = start(report_cli, run_args)
    outside = tmp_path / "unrelated.html"
    outside.write_text("preserve me")
    (run / "report.html").symlink_to(outside)

    report_cli("finish", "--run-dir", run, "--status", "completed", expected=2)

    assert outside.read_text() == "preserve me"


def test_opaque_event_id_never_becomes_filesystem_path(report_cli, run_args, tmp_path):
    run = start(report_cli, run_args)
    payload = {"event_id": "../../escaped-🐍", "type": "pause", "summary": "A harmless identifier"}

    event(report_cli, run, payload)
    _, snapshot = finish(report_cli, run, "paused")

    assert snapshot["events"][0]["event_id"] == payload["event_id"]
    assert not (tmp_path / "escaped-🐍").exists()


def test_persisted_invalid_event_rejected_on_read(report_cli, run_args):
    run = start(report_cli, run_args)
    with (run / "events.jsonl").open("a") as stream:
        stream.write(json.dumps({"event_id": "bad", "type": "complete", "invocation_id": "absent", "status": "completed"}) + "\n")

    report_cli("finish", "--run-dir", run, "--status", "completed", expected=2)

    assert not (run / "epoch-0001.json").exists()


def record(kind, payload, second=0):
    return {"timestamp": f"2026-10-26T10:00:{second:02d}Z", "type": kind, "payload": payload}


def append_records(path, *records):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as stream:
        for item in records:
            stream.write(json.dumps(item) + "\n")


def session_records(thread="root-thread", turn="root-turn", *, parent=None, agent_path=None, second=0):
    source = "vscode" if parent is None else {
        "subagent": {"thread_spawn": {"parent_thread_id": parent, "depth": 1,
                                     "agent_path": agent_path, "agent_role": "developer"}}}
    return [
        record("session_meta", {"id": thread, "source": source, "thread_source": "user" if parent is None else "subagent"}),
        record("turn_context", {"turn_id": turn, "root_turn_id": "root-turn", "model": "gpt-6.2-sol", "effort": "high"}, second),
        record("event_msg", {"type": "task_started", "turn_id": turn, "root_turn_id": "root-turn", "started_at": 1793008800 + second}, second),
    ]


def usage_record(response, *, thread="root-thread", turn="root-turn", input_tokens=10, output_tokens=4, second=3):
    usage = {"input_tokens": input_tokens, "cached_input_tokens": 3,
             "cache_write_input_tokens": 0, "output_tokens": output_tokens,
             "reasoning_output_tokens": 2, "total_tokens": input_tokens + output_tokens}
    return record("token_usage_record", {
        "thread_id": thread, "turn_id": turn, "session_id": "root-thread",
        "root_turn_id": turn if thread == "root-thread" else "root-turn", "response_id": response, "usage": usage,
        "turn_token_usage": {key: value * 100 for key, value in usage.items()},
        "thread_token_usage": {key: value * 1000 for key, value in usage.items()},
    }, second)


def source_path(run_args, name="root-thread"):
    sessions = Path(run_args[run_args.index("--sessions-dir") + 1])
    return sessions / "2026/10/26" / f"rollout-2026-10-26T10-00-00-{name}.jsonl"


def task_complete(turn, second):
    return record("event_msg", {"type": "task_complete", "turn_id": turn,
        "root_turn_id": "root-turn", "started_at": 1793008802,
        "completed_at": 1793008800 + second, "duration_ms": 3000,
        "last_agent_message": "PRIVATE_LOG_BODY_DO_NOT_EXPORT"}, second)


def test_codex_root_baseline_duplicates_and_cumulative_mirrors_count_once(report_cli, run_args):
    source = source_path(run_args)
    baseline = usage_record("before-start", input_tokens=100)
    append_records(source, *session_records(), baseline)
    run = start(report_cli, run_args)
    response = usage_record("in-run", input_tokens=10, output_tokens=4)
    mirror = record("event_msg", {"type": "token_count", "info": {
        "total_token_usage": {"input_tokens": 99999, "output_tokens": 99999},
        "last_token_usage": response["payload"]["usage"], "model_context_window": 475000}}, 4)
    append_records(source, baseline, response, response, mirror,
                   usage_record("unrelated-turn", turn="another-turn", input_tokens=1000))
    append_records(source_path(run_args, "another-chat"),
                   *session_records("another-chat", "another-turn"),
                   usage_record("other-chat", thread="another-chat", turn="another-turn", input_tokens=2000))

    result, snapshot = finish(report_cli, run)

    coordinator = row(snapshot, "coordinator")
    assert coordinator["tokens"] == {"input_tokens": 10, "cached_input_tokens": 3,
        "output_tokens": 4, "reasoning_output_tokens": 2, "total_tokens": 14}
    assert coordinator["coverage"]["state"] == "measured"
    assert coordinator["status"] == "completed", "Active hosting turn is measured through the seal"
    assert "measured through seal" in Path(result["report_path"]).read_text().lower()
    assert "publication excluded" in Path(result["report_path"]).read_text().lower()


def test_codex_registered_agent_path_resolves_lineage_and_excludes_other_children(report_cli, run_args):
    append_records(source_path(run_args), *session_records())
    run = start(report_cli, run_args)
    event(report_cli, run, invoke(agent_path="/root/developer", timestamp="2026-10-26T10:00:01Z"))
    child = source_path(run_args, "child")
    append_records(child, *session_records("child", "child-turn", parent="root-thread", agent_path="/root/developer", second=2),
        usage_record("child-response", thread="child", turn="child-turn"),
        record("response_item", {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "PRIVATE_PROMPT_DO_NOT_EXPORT"}]}, 4),
        task_complete("child-turn", 5))
    append_records(source_path(run_args, "unregistered"),
        *session_records("unregistered", "unregistered-turn", parent="root-thread", agent_path="/root/other", second=2),
        usage_record("ignored", thread="unregistered", turn="unregistered-turn", input_tokens=1000))
    append_records(source_path(run_args, "foreign-parent"),
        *session_records("foreign-parent", "foreign-turn", parent="unrelated-root", agent_path="/root/developer", second=2),
        usage_record("foreign", thread="foreign-parent", turn="foreign-turn", input_tokens=2000))
    event(report_cli, run, {"event_id": "done", "type": "complete", "invocation_id": "dev-1",
                            "status": "completed", "timestamp": "2026-10-26T10:00:06Z"})

    result, snapshot = finish(report_cli, run)

    developer = row(snapshot, "dev-1")
    assert developer["tokens"]["total_tokens"] == 14
    assert developer["coverage"]["state"] == "measured"
    assert developer["model"] == "gpt-6.2-sol" and developer["effort"] == "high"
    assert developer["duration_ms"] is not None and developer["duration_ms"] >= 0
    for key in ("snapshot_path", "report_path", "fragment_path"):
        contents = Path(result[key]).read_text()
        assert "PRIVATE_LOG_BODY_DO_NOT_EXPORT" not in contents
        assert "PRIVATE_PROMPT_DO_NOT_EXPORT" not in contents


def test_codex_followup_attempts_on_same_agent_path_use_distinct_turns(report_cli, run_args):
    append_records(source_path(run_args), *session_records())
    run = start(report_cli, run_args)
    child = source_path(run_args, "child")
    event(report_cli, run, invoke("attempt-1", agent_path="/root/developer", timestamp="2026-10-26T10:00:01Z"))
    append_records(child, *session_records("child", "turn-1", parent="root-thread", agent_path="/root/developer", second=2),
                   usage_record("one", thread="child", turn="turn-1"), task_complete("turn-1", 5))
    event(report_cli, run, {"event_id": "done-1", "type": "complete", "invocation_id": "attempt-1",
                            "status": "completed", "timestamp": "2026-10-26T10:00:06Z"})
    event(report_cli, run, invoke("attempt-2", agent_path="/root/developer", timestamp="2026-10-26T10:00:09Z"))
    append_records(child,
        record("turn_context", {"turn_id": "turn-2", "root_turn_id": "root-turn", "model": "gpt-6.2-sol", "effort": "high"}, 10),
        record("event_msg", {"type": "task_started", "turn_id": "turn-2", "root_turn_id": "root-turn", "started_at": 1793008810}, 10),
        usage_record("two", thread="child", turn="turn-2", input_tokens=20, second=11), task_complete("turn-2", 13))
    event(report_cli, run, {"event_id": "done-2", "type": "complete", "invocation_id": "attempt-2",
                            "status": "completed", "timestamp": "2026-10-26T10:00:14Z"})

    _, snapshot = finish(report_cli, run)

    assert row(snapshot, "attempt-1")["tokens"]["total_tokens"] == 14
    assert row(snapshot, "attempt-2")["tokens"]["total_tokens"] == 24


def test_report_rerender_uses_frozen_snapshot_after_source_append_or_removal(report_cli, run_args):
    source = source_path(run_args)
    append_records(source, *session_records())
    run = start(report_cli, run_args)
    append_records(source, usage_record("measured"))
    result, _ = finish(report_cli, run)
    originals = {key: Path(result[key]).read_bytes() for key in ("snapshot_path", "report_path", "fragment_path")}
    append_records(source, usage_record("after-seal", input_tokens=99999))

    report_cli("report", "--run-dir", run)
    source.unlink()
    report_cli("report", "--run-dir", run)

    for key, original in originals.items():
        assert Path(result[key]).read_bytes() == original, "Rendering must never rescan runtime logs or move totals"


@pytest.mark.parametrize("bad_value", [-1, float("inf"), None])
def test_codex_invalid_usage_never_looks_like_measured_zero(report_cli, run_args, bad_value):
    source = source_path(run_args)
    append_records(source, *session_records())
    run = start(report_cli, run_args)
    invalid = usage_record("bad")
    invalid["payload"]["usage"]["input_tokens"] = bad_value
    append_records(source, invalid)

    _, snapshot = finish(report_cli, run)

    coordinator = row(snapshot, "coordinator")
    assert coordinator["coverage"]["state"] in {"partial", "unavailable"}
    assert coordinator["coverage"]["reason"]
    assert coordinator["tokens"]["input_tokens"] is None
    assert snapshot["totals"]["coverage"]["state"] != "measured"


def test_codex_conflicting_duplicate_and_truncated_record_report_diagnostics(report_cli, run_args):
    source = source_path(run_args)
    append_records(source, *session_records())
    run = start(report_cli, run_args)
    append_records(source, usage_record("conflict"), usage_record("conflict", input_tokens=30))
    with source.open("a") as stream:
        stream.write('{"type":"token_usage_record","payload":')

    _, snapshot = finish(report_cli, run)

    coordinator = row(snapshot, "coordinator")
    assert coordinator["coverage"]["state"] in {"partial", "unavailable"}
    assert coordinator["coverage"]["reason"]
    assert coordinator["tokens"]["total_tokens"] != 48, "Conflicting duplicate usage must never be summed"


def test_codex_default_identity_uses_matching_env_thread_and_latest_task(report_cli, run_args, monkeypatch, tmp_path):
    sessions = tmp_path / "codex-home/sessions"
    monkeypatch.setenv("CODEX_HOME", str(sessions.parent))
    monkeypatch.setenv("CODEX_THREAD_ID", "root-thread")
    source = sessions / "2026/10/26/rollout-root-thread.jsonl"
    append_records(source, *session_records())
    args = run_args[:6]  # root, command and runtime only; exercise all documented defaults.
    started = report_cli("start", *args)
    run = Path(started["run_dir"])
    append_records(source, usage_record("after-default-start"))

    _, snapshot = finish(report_cli, run)

    assert run.parent == Path(run_args[1]) / ".enki/runs"
    assert row(snapshot, "coordinator")["tokens"]["total_tokens"] == 14


def test_codex_symlinked_source_is_not_followed_or_exported(report_cli, run_args, tmp_path):
    outside = tmp_path / "outside-session.jsonl"
    append_records(outside, *session_records(), usage_record("secret", input_tokens=999))
    source = source_path(run_args)
    source.parent.mkdir(parents=True)
    source.symlink_to(outside)

    result = report_cli("start", *run_args, expected=2)

    assert result["error"]
    assert not (Path(run_args[run_args.index("--run-dir") + 1]) / "run.json").exists()


def test_finish_interrupted_after_snapshot_recovers_same_immutable_epoch(report_cli, run_args):
    run = start(report_cli, run_args)
    event(report_cli, run, invoke())
    running_state = (run / "run.json").read_bytes()
    first, _ = finish(report_cli, run)
    sealed_bytes = Path(first["snapshot_path"]).read_bytes()
    # Simulate a crash after the immutable snapshot committed but before run.json.
    (run / "run.json").write_bytes(running_state)

    recovered, snapshot = finish(report_cli, run)

    assert recovered["snapshot_path"] == first["snapshot_path"]
    assert recovered["status"] == snapshot["status"] == "completed"
    assert recovered["epoch"] == snapshot["epoch"] == 1
    assert Path(first["snapshot_path"]).read_bytes() == sealed_bytes
    assert not (run / "epoch-0002.json").exists()


def test_resume_interrupted_after_journal_reconciles_transition_once(report_cli, run_args):
    run = start(report_cli, run_args)
    paused, _ = finish(report_cli, run, "paused")
    paused_state = (run / "run.json").read_bytes()
    paused_snapshot = Path(paused["snapshot_path"]).read_bytes()
    resume = {"event_id": "resume-after-crash", "type": "resume",
              "timestamp": "2026-10-26T10:00:10Z", "thread_id": "root-thread", "turn_id": "root-turn"}
    event(report_cli, run, resume)
    # Simulate a crash after the resume journal entry, before lifecycle metadata.
    (run / "run.json").write_bytes(paused_state)

    event(report_cli, run, resume)
    recovered, snapshot = finish(report_cli, run)

    assert recovered["epoch"] == snapshot["epoch"] == 2
    assert snapshot["status"] == "completed"
    assert [item["event_id"] for item in snapshot["events"]].count("resume-after-crash") == 1
    assert Path(paused["snapshot_path"]).read_bytes() == paused_snapshot
    assert not (run / "epoch-0003.json").exists()


def test_resumed_completion_updates_prior_invocation_results_without_recount(report_cli, run_args):
    append_records(source_path(run_args), *session_records())
    run = start(report_cli, run_args)
    event(report_cli, run, invoke(agent_path="/root/developer", timestamp="2026-10-26T10:00:01Z"))
    child = source_path(run_args, "child")
    child_usage = usage_record("before-pause", thread="child", turn="child-turn")
    append_records(child, *session_records("child", "child-turn", parent="root-thread",
                                          agent_path="/root/developer", second=2), child_usage)
    first, first_snapshot = finish(report_cli, run, "paused")
    prior_bytes = Path(first["snapshot_path"]).read_bytes()
    assert row(first_snapshot, "dev-1")["tokens"]["total_tokens"] == 14
    event(report_cli, run, {"event_id": "resume", "type": "resume", "timestamp": "2026-10-26T10:00:06Z"})
    append_records(child, child_usage, task_complete("child-turn", 9))
    event(report_cli, run, {"event_id": "completed-after-resume", "type": "complete",
        "invocation_id": "dev-1", "status": "completed", "timestamp": "2026-10-26T10:00:10Z",
        "summary": "Completed after clarification", "findings": ["Resolved the pending finding"]})

    _, snapshot = finish(report_cli, run)

    developer = row(snapshot, "dev-1")
    assert developer["status"] == "completed", "Later journal results must replace the earlier paused row status"
    assert developer["summary"] == "Completed after clarification"
    assert developer["findings"] == ["Resolved the pending finding"]
    assert developer["tokens"]["total_tokens"] == 14, "A carried invocation must not recount the first epoch's response"
    assert Path(first["snapshot_path"]).read_bytes() == prior_bytes


def test_codex_record_missing_top_level_type_reports_gap_without_aborting_seal(report_cli, run_args):
    source = source_path(run_args)
    append_records(source, *session_records())
    run = start(report_cli, run_args)
    append_records(source, usage_record("valid"), {"timestamp": "2026-10-26T10:00:04Z", "payload": {}})

    _, snapshot = finish(report_cli, run)

    coordinator = row(snapshot, "coordinator")
    assert coordinator["coverage"]["state"] in {"partial", "unavailable"}
    assert coordinator["coverage"]["reason"], "Malformed native envelopes need an explicit telemetry diagnostic"
    assert snapshot["status"] == "completed"


def test_codex_child_invalid_task_timestamp_reports_gap_without_aborting_seal(report_cli, run_args):
    append_records(source_path(run_args), *session_records())
    run = start(report_cli, run_args)
    event(report_cli, run, invoke(agent_path="/root/developer", timestamp="2026-10-26T10:00:01Z"))
    records = session_records("child", "child-turn", parent="root-thread", agent_path="/root/developer", second=2)
    records[-1]["timestamp"] = "not-a-time"
    append_records(source_path(run_args, "child"), *records,
                   usage_record("child-response", thread="child", turn="child-turn"), task_complete("child-turn", 5))
    event(report_cli, run, {"event_id": "done", "type": "complete", "invocation_id": "dev-1",
                            "status": "completed", "timestamp": "2026-10-26T10:00:06Z"})

    _, snapshot = finish(report_cli, run)

    developer = row(snapshot, "dev-1")
    assert developer["coverage"]["state"] in {"partial", "unavailable"}
    assert developer["coverage"]["reason"], "Invalid native timestamps must degrade coverage, not command outcome"
    assert snapshot["status"] == "completed"


def test_finish_fsync_failure_leaves_no_published_snapshot_and_retry_succeeds(report_cli, run_args, monkeypatch):
    import os

    run = start(report_cli, run_args)

    def fail_fsync(descriptor):
        raise OSError("Injected snapshot fsync failure")

    with monkeypatch.context() as fault:
        fault.setattr(os, "fsync", fail_fsync)
        report_cli("finish", "--run-dir", run, "--status", "completed", expected=2)

    assert not (run / "epoch-0001.json").exists(), "Failed durability must not publish an immutable snapshot filename"
    recovered, snapshot = finish(report_cli, run)
    assert recovered["epoch"] == snapshot["epoch"] == 1
    assert snapshot["status"] == "completed"


def test_resume_fsync_failure_leaves_no_published_checkpoint_and_retry_succeeds(report_cli, run_args, monkeypatch):
    import os

    run = start(report_cli, run_args)
    paused, _ = finish(report_cli, run, "paused")
    prior_bytes = Path(paused["snapshot_path"]).read_bytes()
    resume = {"event_id": "resume-after-fsync-failure", "type": "resume",
              "timestamp": "2026-10-26T10:00:10Z", "thread_id": "root-thread", "turn_id": "root-turn"}

    def fail_fsync(descriptor):
        raise OSError("Injected resume fsync failure")

    with monkeypatch.context() as fault:
        fault.setattr(os, "fsync", fail_fsync)
        event(report_cli, run, resume, expected=2)

    assert not (run / "resume-0002.json").exists(), "Failed durability must not publish an immutable resume checkpoint filename"
    assert Path(paused["snapshot_path"]).read_bytes() == prior_bytes
    event(report_cli, run, resume)
    recovered, snapshot = finish(report_cli, run)
    assert recovered["epoch"] == snapshot["epoch"] == 2
    assert snapshot["status"] == "completed"
    assert Path(paused["snapshot_path"]).read_bytes() == prior_bytes


@pytest.fixture
def overview_snapshot(report_cli, run_args):
    """Use a real sealed schema, then supply deterministic renderer inputs in memory."""
    run = start(report_cli, run_args)
    _, snapshot = finish(report_cli, run)
    coordinator = row(snapshot, "coordinator")
    coordinator.update(started_at="2026-10-27T10:00:00Z", ended_at="2026-10-27T10:03:00Z",
                       duration_ms=120000, model="gpt-6.2-sol")
    coordinator["tokens"] = {"input_tokens": 1000000, "cached_input_tokens": 200000,
                             "output_tokens": 100000, "reasoning_output_tokens": 25000,
                             "total_tokens": 1100000}
    coordinator["coverage"] = {"state": "measured", "reason": "Recorded usage"}
    snapshot["sealed_at"] = coordinator["ended_at"]
    snapshot["totals"] = {"tokens": dict(coordinator["tokens"]),
                          "coverage": dict(coordinator["coverage"])}
    snapshot["events"] = [
        {"event_id": "pause", "type": "pause", "timestamp": "2026-10-27T10:01:00Z"},
        {"event_id": "resume", "type": "resume", "timestamp": "2026-10-27T10:02:00Z"},
    ]
    return snapshot


def rendered_overview(snapshot, destination):
    """Public renderer contract: view-data is derived; report-data is the sealed input.

    View coverage is a state string. Estimates carry value/coverage/reason; a
    missing per-row rate has null value. Top-level estimates may be explicitly
    partial subtotals. Token input_no_cache excludes cache; reasoning is an
    output subset. Millisecond values support arithmetic; labels use human units.
    """
    before = json.dumps(snapshot, sort_keys=True)
    importlib.import_module("enki.run_report").render(snapshot, destination)
    assert json.dumps(snapshot, sort_keys=True) == before, "Rendering must preserve its sealed input"
    views = []
    for filename in ("report.html", "report.fragment.html"):
        html = (destination / filename).read_text()
        match = re.search(r'<script\b(?=[^>]*\bclass=[\"\']report-view-data[\"\'])[^>]*>(.*?)</script>',
                          html, re.S)
        assert match, "Overview requires an inspectable offline report-view-data JSON payload"
        view = json.loads(match.group(1))
        assert view["schema_version"] == 1
        assert "Вход без кэша" in html and "Новый вход" not in html
        assert "Duration ms" not in html, "Visible duration headers must use human time"
        assert not re.search(r'\b(?:fetch|XMLHttpRequest|WebSocket)\s*\(', html)
        views.append(view)
    assert views[0] == views[1], "Standalone and fragment must describe the same overview"
    return views[0]


@pytest.mark.parametrize("model,credits,dollars", [
    ("gpt-6.3-astra", 262, 10.48),
    ("gpt-6.2-astra", 262, 10.48),
    ("gpt-6.2-sol", 65.5, 2.62),
    ("gpt-6.1-terra", 32.75, 1.31),
    ("gpt-6-luna", 3.3, 0.132),
])
def test_overview_measured_usage_prices_cache_and_reasoning_subsets_once(overview_snapshot, tmp_path, model, credits, dollars):
    row(overview_snapshot, "coordinator")["model"] = model

    view = rendered_overview(overview_snapshot, tmp_path)

    assert view["tokens"] == {"input_no_cache": 800000, "cached_input": 200000,
                               "output": 100000, "reasoning_output": 25000, "coverage": "measured"}
    for key, expected in (("codex_standard_credits", credits), ("api_standard_short_usd", dollars)):
        assert view["estimates"][key]["value"] == pytest.approx(expected), "Cache/reasoning must not be billed twice"
        assert view["estimates"][key]["coverage"] == "measured"
        assert view["estimates"][key]["reason"]
        assert view["invocations"][0]["estimates"][key]["value"] == pytest.approx(expected)
    assert view["pricing"]["verified_at"] == "2026-12-22"
    assert {"https://learn.chatgpt.com/docs/pricing", "https://developers.openai.com/api/docs/pricing"} <= set(view["pricing"]["sources"])
    assert view["pricing"]["assumptions"] and all(view["pricing"]["assumptions"])


@pytest.mark.parametrize("model", [None, "gpt-6.2-sol-preview", "vendor/gpt-6.2-sol"])
def test_overview_unknown_model_keeps_estimates_unavailable(overview_snapshot, tmp_path, model):
    row(overview_snapshot, "coordinator")["model"] = model

    view = rendered_overview(overview_snapshot, tmp_path)

    for estimate in view["estimates"].values():
        assert estimate["value"] is None, "Missing exact rates must never become a zero estimate"
        assert estimate["coverage"] == "unavailable" and estimate["reason"]
    assert view["tokens"]["coverage"] == "measured", "Rate gaps must not hide measured token usage"


@pytest.mark.parametrize("runtime", ["claude", "opencode"])
def test_overview_other_runtime_matching_model_has_no_codex_credits(overview_snapshot, tmp_path, runtime):
    overview_snapshot["runtime"] = runtime

    view = rendered_overview(overview_snapshot, tmp_path)

    estimate = view["estimates"]["codex_standard_credits"]
    assert estimate["value"] is None and estimate["coverage"] == "unavailable"
    assert estimate["reason"], "A model string alone does not establish Codex credit usage"
    for invocation in view["invocations"]:
        assert invocation["estimates"]["codex_standard_credits"]["components"] == {
            "input_no_cache": None, "cached_input": None, "output": None,
        }, "Rejected Codex estimates must not expose numeric component charges for other runtimes"


def test_overview_missing_usage_stays_null_in_tokens_and_estimates(overview_snapshot, tmp_path):
    coordinator = row(overview_snapshot, "coordinator")
    coordinator["tokens"] = {key: None for key in TOKEN_KEYS}
    coordinator["coverage"] = {"state": "unavailable", "reason": "Native source absent"}
    overview_snapshot["totals"] = {"tokens": dict(coordinator["tokens"]), "coverage": dict(coordinator["coverage"])}

    view = rendered_overview(overview_snapshot, tmp_path)

    assert all(view["tokens"][key] is None for key in ("input_no_cache", "cached_input", "output", "reasoning_output"))
    assert view["tokens"]["coverage"] == "unavailable"
    for estimate in view["estimates"].values():
        assert estimate["value"] is None and estimate["coverage"] == "unavailable"
    for invocation in view["invocations"]:
        for estimate in invocation["estimates"].values():
            assert estimate["components"] == {"input_no_cache": None, "cached_input": None, "output": None}


def test_overview_numeric_counts_with_unavailable_coverage_have_no_component_charges(overview_snapshot, tmp_path):
    coordinator = row(overview_snapshot, "coordinator")
    coordinator["coverage"] = {"state": "unavailable", "reason": "Counters could not be attributed reliably"}
    overview_snapshot["totals"]["coverage"] = dict(coordinator["coverage"])

    view = rendered_overview(overview_snapshot, tmp_path)

    for estimate in view["estimates"].values():
        assert estimate["value"] is None and estimate["coverage"] == "unavailable"
    for estimate in view["invocations"][0]["estimates"].values():
        assert estimate["value"] is None and estimate["coverage"] == "unavailable"
        assert estimate["components"] == {"input_no_cache": None, "cached_input": None, "output": None}, \
            "Numeric counters with unavailable coverage must not become component charges"


def test_overview_measured_sol_components_preserve_cache_and_output_split(overview_snapshot, tmp_path):
    view = rendered_overview(overview_snapshot, tmp_path)

    estimates = view["invocations"][0]["estimates"]
    assert estimates["codex_standard_credits"]["components"] == pytest.approx({
        "input_no_cache": 40, "cached_input": 0.5, "output": 25,
    })
    assert estimates["api_standard_short_usd"]["components"] == pytest.approx({
        "input_no_cache": 1.6, "cached_input": 0.02, "output": 1,
    })


def test_overview_unknown_child_rate_marks_known_subtotal_partial(overview_snapshot, tmp_path):
    child = {**row(overview_snapshot, "coordinator"), "id": "unknown-child", "parent_id": "coordinator",
             "role": "developer", "model": "unknown-model"}
    overview_snapshot["invocations"].append(child)
    overview_snapshot["totals"]["tokens"] = {key: value * 2 for key, value in child["tokens"].items()}

    view = rendered_overview(overview_snapshot, tmp_path)

    assert view["tokens"]["coverage"] == "measured"
    assert view["tokens"]["input_no_cache"] == 1600000
    for key, subtotal in (("codex_standard_credits", 65.5), ("api_standard_short_usd", 2.62)):
        estimate = view["estimates"][key]
        assert estimate["coverage"] == "partial" and estimate["reason"]
        assert estimate["value"] is None or estimate["value"] == pytest.approx(subtotal)
        unknown = next(item for item in view["invocations"] if item["id"] == "unknown-child")
        assert unknown["estimates"][key]["value"] is None
        assert unknown["estimates"][key]["coverage"] == "unavailable"


def test_overview_partial_usage_never_becomes_complete_estimate(overview_snapshot, tmp_path):
    row(overview_snapshot, "coordinator")["coverage"] = {"state": "partial", "reason": "Some responses unavailable"}
    overview_snapshot["totals"]["coverage"] = {"state": "partial", "reason": "Some responses unavailable"}

    view = rendered_overview(overview_snapshot, tmp_path)

    assert view["tokens"]["coverage"] == "partial"
    for estimate in view["estimates"].values():
        assert estimate["coverage"] == "partial" and estimate["reason"]


def test_overview_overlapping_nested_child_intervals_union_clips_without_changing_native_duration(overview_snapshot, tmp_path):
    from datetime import datetime, timedelta, timezone

    origin = datetime(2026, 10, 27, 10, tzinfo=timezone.utc)
    for ident, parent, begin, end in [("a", "coordinator", 10, 70), ("b", "coordinator", 50, 100),
                                     ("nested", "a", 20, 40), ("early", "coordinator", -10, 10),
                                     ("late", "coordinator", 170, 220)]:
        child = {**row(overview_snapshot, "coordinator"), "id": ident, "parent_id": parent,
                 "duration_ms": 3333, "role": "developer",
                 "started_at": (origin + timedelta(seconds=begin)).isoformat(),
                 "ended_at": (origin + timedelta(seconds=end)).isoformat()}
        overview_snapshot["invocations"].append(child)

    view = rendered_overview(overview_snapshot, tmp_path)

    timing = view["timing"]
    assert timing["elapsed_ms"] == 180000
    assert timing["active_ms"] == 120000, "Native measurement windows are separate from child wall intervals"
    assert timing["pause_ms"] == 60000
    assert timing["child_union_ms"] == 110000, "Overlap/nesting must count once and out-of-run tails must be clipped"
    for key in ("elapsed_label", "active_label", "pause_label"):
        assert timing[key] and "ms" not in timing[key] and "мс" not in timing[key]
        assert re.search(r"(?:min|sec|мин|сек|[msмс])", timing[key], re.I), "Display human minutes/seconds"
    child = next(item for item in view["invocations"] if item["id"] == "a")
    assert child["parent_id"] == "coordinator"
    assert child["timing"]["wall_ms"] == 60000 and child["timing"]["native_duration_ms"] == 3333
    assert "own_compute_ms" not in timing, "Subtracting child wall time cannot establish own compute"


@pytest.mark.parametrize("native_duration", [0, None])
def test_overview_zero_wall_root_only_has_safe_timing_and_measured_zero_usage(overview_snapshot, tmp_path, native_duration):
    coordinator = row(overview_snapshot, "coordinator")
    coordinator.update(ended_at=coordinator["started_at"], duration_ms=native_duration)
    coordinator["tokens"] = {key: 0 for key in TOKEN_KEYS}
    overview_snapshot["sealed_at"] = coordinator["ended_at"]
    overview_snapshot["events"] = []
    overview_snapshot["totals"]["tokens"] = dict(coordinator["tokens"])

    view = rendered_overview(overview_snapshot, tmp_path)

    assert view["timing"]["elapsed_ms"] == view["timing"]["child_union_ms"] == view["timing"]["pause_ms"] == 0
    assert view["timing"]["active_ms"] == native_duration
    assert len(view["invocations"]) == 1
    assert view["tokens"]["input_no_cache"] == 0
    assert all(estimate["value"] == 0 and estimate["coverage"] == "measured" for estimate in view["estimates"].values())


@pytest.mark.parametrize("scenario", ["localized_status", "metadata_empty_reset", "sort", "basis", "selection"])
def test_overview_generated_script_interactions_preserve_visible_contract(overview_snapshot, tmp_path, scenario):
    from html.parser import HTMLParser
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("Offline generated-JavaScript interaction checks require a Node runtime")

    child = {**row(overview_snapshot, "coordinator"), "id": "review-child", "parent_id": "coordinator",
             "role": "reviewer", "model": "gpt-6-luna", "status": "failed",
             "started_at": "2026-10-27T10:00:15Z", "ended_at": "2026-10-27T10:00:45Z",
             "duration_ms": 15000, "summary": "Safe review result", "findings": ["Expected review diagnostic"]}
    overview_snapshot["invocations"].append(child)
    overview_snapshot["totals"]["tokens"] = {key: value * 2 for key, value in child["tokens"].items()}
    rendered_overview(overview_snapshot, tmp_path)

    class ReportTree(HTMLParser):
        """Preserve text and attributes; the Node harness supplies only DOM operations."""
        def __init__(self):
            super().__init__()
            self.tree = {"tag": "document", "attrs": {}, "children": []}
            self.stack = [self.tree]

        def handle_starttag(self, tag, attrs):
            element = {"tag": tag, "attrs": dict(attrs), "children": []}
            self.stack[-1]["children"].append(element)
            if tag not in {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}:
                self.stack.append(element)

        def handle_endtag(self, tag):
            for index in range(len(self.stack) - 1, 0, -1):
                if self.stack[index]["tag"] == tag:
                    del self.stack[index:]
                    break

        def handle_data(self, data):
            self.stack[-1]["children"].append(data)

    parser = ReportTree()
    parser.feed((tmp_path / "report.fragment.html").read_text())
    tree_path = tmp_path / "report-tree.json"
    tree_path.write_text(json.dumps(parser.tree))

    result = subprocess.run([node, str(REPO_ROOT / "tests/support/report_dom.cjs"), str(tree_path), scenario],
                            text=True, capture_output=True, timeout=10)

    assert result.returncode == 0, result.stdout + result.stderr
    assert f"PASS: {scenario}" in result.stdout
