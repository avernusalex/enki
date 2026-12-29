import hashlib
import importlib.util
import json
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest

from boundary_support import git, write


EVALS = Path(__file__).resolve().parents[1] / "evals"
PILOT = EVALS / "shared-state-pilot"


@pytest.fixture
def load_eval(monkeypatch):
    # The standalone harnesses import sibling modules by short names.
    monkeypatch.setattr(sys, "path", sys.path.copy())
    names = ("run", "experiment", "experiment_support", "measure", "collect", "fixture", "client", "scenario")
    saved = {name: sys.modules.pop(name) for name in names if name in sys.modules}
    for folder in ("planning-discovery", "end-to-end", "native-discovery"):
        monkeypatch.syspath_prepend(str(PILOT / folder))
    monkeypatch.syspath_prepend(str(PILOT))

    def load(path):
        spec = importlib.util.spec_from_file_location("reliability_eval", EVALS / path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    try:
        yield load
    finally:
        for name in names:
            sys.modules.pop(name, None)
        sys.modules.update(saved)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


@pytest.mark.parametrize("renamed", [False, True])
def test_review_patch_parses_git_paths(tmp_path, load_eval, renamed):
    prepare = load_eval("reviewer-handoff/external/prepare.py")
    git(tmp_path, "init", "-q")
    write(tmp_path, "with spaces.py", "sample\n")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-qm", "base")
    name = "with spaces.py"
    if renamed:
        name = "café renamed.py"
        git(tmp_path, "mv", "with spaces.py", name)
    else:
        write(tmp_path, name, "modified\n")
        git(tmp_path, "add", ".")
    patch = git(tmp_path, "diff", "--cached") + "\n"
    assert prepare.diff_paths(patch) == [name]


@pytest.mark.parametrize("runner", ["end-to-end", "planning-discovery"])
@pytest.mark.parametrize(
    "scenario", ["completed", "graceful", "stubborn", "orphan", "group-stuck", "leader-stuck"]
)
def test_pilot_runner_persists_process_and_cleanup_outcome(
    tmp_path, monkeypatch, load_eval, runner, scenario
):
    module = load_eval(
        "shared-state-pilot/end-to-end/experiment.py"
        if runner == "end-to-end"
        else "shared-state-pilot/planning-discovery/run.py"
    )
    support = sys.modules["experiment_support"]
    now = 0.0
    killed_at = None
    signals = []

    def advance(duration):
        nonlocal now
        assert 0 < duration <= 15
        now += duration

    class Child:
        pid = support.os.getpgrp() + 1
        returncode = None

        def communicate(self, prompt, timeout):
            assert prompt and timeout > 0
            if scenario == "completed":
                self.returncode = 0
                return
            raise subprocess.TimeoutExpired("child", timeout)

        def wait(self, timeout):
            if self.returncode is not None:
                return self.returncode
            if scenario == "leader-stuck" or (
                scenario == "stubborn" and signals == [signal.SIGTERM]
            ):
                advance(timeout)
                raise subprocess.TimeoutExpired("child", timeout)
            self.returncode = -signals[-1]
            return self.returncode

    def send_signal(pid, sig):
        nonlocal killed_at
        assert pid == Child.pid
        if sig:
            signals.append(sig)
        if sig == signal.SIGKILL:
            killed_at = now
        if sig == 0 and (
            scenario == "graceful"
            or (killed_at is not None and scenario == "stubborn")
            or (killed_at is not None and scenario == "orphan" and now >= killed_at + 0.2)
        ):
            raise ProcessLookupError

    def spawn(*args, start_new_session, **kwargs):
        assert start_new_session, "Signals must be confined to a private process group"
        return Child()

    monkeypatch.setattr(support, "time", types.SimpleNamespace(monotonic=lambda: now, sleep=advance))
    monkeypatch.setattr(module.subprocess, "Popen", spawn)
    monkeypatch.setattr(support.os, "killpg", send_signal)
    folder = tmp_path / "case"
    if runner == "end-to-end":
        outcome = folder / "process.json"
        run = lambda: module.agent(folder, tmp_path, tmp_path, "prompt")
    else:
        def command(args, cwd):
            if args[:2] == ["git", "clone"]:
                work = Path(args[-1])
                write(work, "AGENTS.md", "   enki update .\n")
                write(work, ".git/info/exclude", "")
            return ""

        def noop():
            return None

        server = types.SimpleNamespace(
            server_port=0, serve_forever=noop, shutdown=noop, server_close=noop
        )
        monkeypatch.setattr(module, "cmd", command)
        monkeypatch.setattr(module, "ThreadingHTTPServer", lambda *_: server)
        outcome = folder / "outcome.json"
        run = lambda: module.launch(("case", "restricted"), tmp_path, tmp_path, tmp_path, {"restricted": {}})

    failure = None
    try:
        run()
    except (RuntimeError, subprocess.TimeoutExpired) as exc:
        failure = exc

    assert outcome.is_file(), f"{runner} discarded the outcome during {scenario}: {failure}"
    receipt = json.loads(outcome.read_text())
    assert receipt["timeout"] is (scenario != "completed")
    assert not (folder / "client/auth.json").is_symlink()
    assert now <= 30, "Cleanup exceeded the two grace intervals"
    if scenario in {"group-stuck", "leader-stuck"}:
        assert receipt.get("cleanup_error"), "The receipt must report unconfirmed group shutdown"
        assert isinstance(failure, RuntimeError), "Unconfirmed cleanup must terminate the case"
    else:
        assert failure is None
        assert not receipt.get("cleanup_error")
    assert receipt["exit"] == {
        "completed": 0, "graceful": -signal.SIGTERM, "stubborn": -signal.SIGKILL,
        "orphan": -signal.SIGTERM, "group-stuck": -signal.SIGTERM, "leader-stuck": None,
    }[scenario]
    assert signals == {
        "completed": [], "graceful": [signal.SIGTERM],
    }.get(scenario, [signal.SIGTERM, signal.SIGKILL])
    if scenario == "orphan":
        assert now >= killed_at + 0.2, "Cleanup returned before the process group disappeared"


@pytest.mark.parametrize("previous_failed", [True, False])
def test_wait_for_predecessor_ends_without_reader_receipt(
    tmp_path, monkeypatch, load_eval, previous_failed
):
    experiment = load_eval("shared-state-pilot/end-to-end/experiment.py")
    previous = tmp_path / "previous"
    save(previous / "design.json", {"cases": {"restricted": "prior"}})
    if previous_failed:
        save(previous / "prior/case-status.json", {"status": "failed", "error": "interrupted"})
    ticks = iter([0, 3601, 7202])
    monkeypatch.setattr(experiment.time, "monotonic", lambda: next(ticks))
    monkeypatch.setattr(experiment.time, "sleep", lambda _: pytest.fail("wait should end"))
    with pytest.raises(RuntimeError, match="failed|deadline"):
        experiment.arm_run(
            tmp_path, tmp_path, tmp_path, "restricted", "new", "criterion", previous
        )



def test_live_predecessor_releases_capacity_after_reader_receipt(tmp_path, monkeypatch, load_eval):
    experiment = load_eval("shared-state-pilot/end-to-end/experiment.py")
    previous = tmp_path / "previous"
    save(previous / "design.json", {"cases": {"restricted": "prior"}})
    receipt = previous / "prior/reader/process.json"
    runs = []

    def advance(_):
        assert not receipt.exists()
        save(receipt, {"exit": 0})

    def run(folder, *_):
        assert receipt.is_file()
        runs.append(folder.name)

    monkeypatch.setattr(experiment.time, "sleep", advance)
    monkeypatch.setattr(experiment, "run_case", run)
    experiment.arm_run(tmp_path, tmp_path, tmp_path, "restricted", "new", "criterion", previous)

    assert runs == ["new"]
    assert json.loads((tmp_path / "new/case-status.json").read_text())["status"] == "finished"


def test_predecessor_cleanup_failure_receipt_blocks_next_case(tmp_path, monkeypatch, load_eval):
    experiment = load_eval("shared-state-pilot/end-to-end/experiment.py")
    previous = tmp_path / "previous"
    save(previous / "design.json", {"cases": {"restricted": "prior"}})
    save(previous / "prior/reader/process.json", {
        "exit": -signal.SIGTERM,
        "timeout": True,
        "cleanup_error": "Process group still alive",
    })
    monkeypatch.setattr(
        experiment, "run_case", lambda *_: pytest.fail("A failed reader cleanup released capacity")
    )

    with pytest.raises(RuntimeError, match="Process group still alive"):
        experiment.arm_run(
            tmp_path, tmp_path, tmp_path, "restricted", "new", "criterion", previous
        )

    assert json.loads((tmp_path / "new/case-status.json").read_text())["status"] == "failed"


def test_native_prepare_uses_one_committed_source(tmp_path, monkeypatch, load_eval):
    native = load_eval("shared-state-pilot/native-discovery/run_native.py")
    repo = tmp_path / "source"
    repo.mkdir()
    git(repo, "init", "-q")
    paths = (
        "src/enki/cli.py",
        "src/enki/memory.py",
        "scripts/sync_agent_flow.py",
        "flows/agent-pipeline/templates/AGENTS.md",
        "flows/agent-pipeline/templates/docs/llm/commands.md",
        "src/enki/runtime.py",
    )
    for name in paths:
        write(repo, name, "committed")
    write(repo, "src/enki/__init__.py", "")
    write(repo, "src/enki/cli.py", """import json
import sys
from pathlib import Path

if sys.argv[1] == "memory":
    print(json.dumps({"project": "pinned-binding"}))
else:
    Path("docs/llm/milestones").mkdir(parents=True, exist_ok=True)
    with Path("setup-commands.log").open("a") as out:
        print(sys.argv[1], file=out)
""")
    committed_cli = (repo / paths[0]).read_bytes()
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    for name in paths:
        write(repo, name, "local edits")
    monkeypatch.setattr(native.pilot, "REPO", repo)
    original_cmd = native.pilot.cmd

    def cmd(args, cwd, **opts):
        if args[0] == "enki":
            (cwd / "docs/llm/milestones").mkdir(parents=True, exist_ok=True)
            return ""
        if args[1:3] == ["update", "."]:
            return ""  # The old native setup tries to run an unrelated executable.
        if args[1:3] == ["memory", "use"]:
            return '{"project": "unrelated-binding"}'
        return original_cmd(args, cwd, **opts)

    monkeypatch.setattr(native.pilot, "cmd", cmd)
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Synthetic")
    monkeypatch.setenv("GIT_AUTHOR_EMAIL", "synthetic@example.invalid")
    monkeypatch.setenv("GIT_COMMITTER_NAME", "Synthetic")
    monkeypatch.setenv("GIT_COMMITTER_EMAIL", "synthetic@example.invalid")
    archive = tmp_path / "archive"
    archive.mkdir()
    distro, seed = native.prepare(archive, sys.executable)
    binding = native.upstream_settings(distro, seed, "http://127.0.0.1:1")
    assert (distro / paths[0]).read_bytes() == committed_cli
    assert {(distro / name).read_text() for name in paths[1:]} == {"committed"}
    identity = json.loads((archive / "source.json").read_text())
    assert identity["commit"] == git(repo, "rev-parse", "HEAD").strip()
    assert set(paths) <= {entry["path"] for entry in identity["files"]}
    setup_receipt = seed / "setup-commands.log"
    assert setup_receipt.is_file(), "No setup operations ran the committed Enki CLI"
    assert setup_receipt.read_text().splitlines() == ["install", "update"]
    assert binding["project"] == "pinned-binding"


def test_usage_preserves_complete_thread_when_child_has_no_usage(tmp_path, load_eval):
    measure = load_eval("shared-state-pilot/end-to-end/measure.py")
    client = tmp_path / "client"
    sessions = client / "sessions"
    sessions.mkdir(parents=True)
    totals = {"input_tokens": 70, "cached_input_tokens": 10, "output_tokens": 5, "total_tokens": 75}

    def transcript(name, events):
        meta = {"type": "session_meta", "payload": {"id": name}}
        (sessions / f"{name}.jsonl").write_text(
            "".join(json.dumps(event) + "\n" for event in [meta, *events])
        )

    transcript("parent", [
        {"type": "turn_context", "payload": {"model": "gpt-6.2-sol"}},
        {"type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": totals, "last_token_usage": totals
        }}},
    ])
    transcript("child", [])
    result = measure.usage(client)
    roles = {role["id"]: role for role in result["roles"]}
    assert roles["parent"]["tokens"] == totals
    assert roles["child"]["tokens"] is None
    assert result["total_tokens"] == 75
    assert result["coverage"] == "partial"


def test_native_collection_preserves_failed_process_without_final(tmp_path, load_eval):
    collector = load_eval("shared-state-pilot/native-discovery/collect_native.py")
    archive, dest = tmp_path / "archive", tmp_path / "output"
    save(archive / "design.json", {
        "trials": [["a", "restricted", 1]], "cases": {"restricted": {"project": "p"}},
        "prompt": "plan",
    })
    save(archive / "datasets.json", {"restricted": {"knowledge_history": []}})
    save(archive / "data_after.json", {})
    save(archive / "a/binding.json", {"project": "p"})
    reader = archive / "a/reader"
    save(reader / "process.json", {"prompt": "plan", "exit": -9, "seconds": 2})
    for path in (reader / "stderr.log", reader / "stdout.jsonl", archive / "a/requests.jsonl"):
        path.touch()
    collector.collect(archive, dest)
    observation, = json.loads((dest / "observations.json").read_text())
    assert observation["exit"] == -9
    assert observation["final_unavailable_reason"]
    assert not (dest / "a/coordinator.md").exists()


@pytest.fixture(params=[b'{"unfinished":', b'{"unfinished":"\xe2\x82'])
def truncated_event(request):
    return request.param


def write_transcript(path, events, trailing=b""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"".join(json.dumps(event).encode() + b"\n" for event in events) + trailing)


def session_events(session, output):
    totals = {"input_tokens": 70, "cached_input_tokens": 10, "output_tokens": output,
              "total_tokens": 70 + output}
    return [
        {"type": "session_meta", "payload": {"id": session, "agent_role": "reviewer"}},
        {"type": "turn_context", "payload": {"model": "gpt-6.2-sol"}},
        {"type": "event_msg", "payload": {"type": "token_count", "info": {
            "total_token_usage": totals, "last_token_usage": totals
        }}},
        {"type": "event_msg", "timestamp": "2026-12-28T12:00:00+00:00",
         "payload": {"type": "task_started"}},
        {"type": "event_msg", "timestamp": "2026-12-28T12:01:00+00:00",
         "payload": {"type": "task_complete", "last_agent_message": f"Plan from {session}"}},
    ]


def test_usage_retains_samples_and_siblings_after_truncated_event(tmp_path, load_eval, truncated_event):
    measure = load_eval("shared-state-pilot/end-to-end/measure.py")
    sessions = tmp_path / "sessions"
    write_transcript(sessions / "partial.jsonl", session_events("partial", 5), truncated_event)
    write_transcript(sessions / "healthy.jsonl", session_events("healthy", 10))

    result = measure.usage(tmp_path)

    roles = {role["id"]: role for role in result["roles"]}
    assert result["total_tokens"] == 155
    assert result["coverage"] == "partial"
    assert roles["partial"]["tokens"]["total_tokens"] == 75
    assert roles["partial"]["partial_reason"]
    assert roles["healthy"]["tokens"]["total_tokens"] == 80
    assert not roles["healthy"].get("partial_reason")


def test_native_collection_retains_events_and_siblings_after_truncated_event(
    tmp_path, load_eval, truncated_event
):
    collector = load_eval("shared-state-pilot/native-discovery/collect_native.py")
    archive, dest = tmp_path / "archive", tmp_path / "output"
    save(archive / "design.json", {
        "trials": [["a", "restricted", 1]], "cases": {"restricted": {"project": "p"}},
        "prompt": "plan",
    })
    save(archive / "datasets.json", {"restricted": {"knowledge_history": []}})
    save(archive / "data_after.json", {})
    save(archive / "a/binding.json", {"project": "p"})
    reader = archive / "a/reader"
    save(reader / "process.json", {"prompt": "plan", "exit": -9, "seconds": 2})
    (archive / "a/requests.jsonl").touch()
    sessions = reader / "client/sessions"
    write_transcript(sessions / "partial.jsonl", session_events("partial", 5), truncated_event)
    write_transcript(sessions / "healthy.jsonl", session_events("healthy", 10))
    write_transcript(reader / "stdout.jsonl", [{"type": "item.completed", "item": {
        "command": "python3 .enki/memory.py recall",
        "exit_code": 0, "aggregated_output": "ADR-032 EXP-057",
    }}], truncated_event)

    collector.collect(archive, dest)

    observation, = json.loads((dest / "observations.json").read_text())
    roles = {role["thread"]: role for role in observation["roles"]}
    assert roles["partial"]["completed"] and roles["partial"]["partial_reason"]
    assert roles["healthy"]["completed"] and not roles["healthy"].get("partial_reason")
    assert (dest / "a/reviewer-healthy.md").read_text() == "Plan from healthy\n"
    assert observation["native_recall_commands"][0]["includes_adr_and_experiment"]
    assert observation["stdout_partial_reason"]
    assert observation["exit"] == -9


@pytest.mark.parametrize("collector", ["native", "end-to-end"])
def test_collection_exports_source_manifest(tmp_path, load_eval, collector):
    archive, dest = tmp_path / "archive", tmp_path / "output"
    source = {"commit": "a" * 40, "tree": "b" * 40, "files": []}
    save(archive / "source.json", source)
    save(archive / "design.json", {"cases": {}, "trials": [], "source_manifest": "source.json"})
    if collector == "native":
        save(archive / "datasets.json", {})
        save(archive / "data_after.json", {})
        load_eval("shared-state-pilot/native-discovery/collect_native.py").collect(archive, dest)
    else:
        load_eval("shared-state-pilot/end-to-end/measure.py").measure(archive, dest, None)

    exported = dest / "source.json"
    assert exported.is_file(), f"The {collector} output omitted the committed source manifest"
    assert json.loads(exported.read_text()) == source


@pytest.mark.parametrize("lost_table", [
    "repository_task_alias", "repository_document", "repository_operation", "project_profile_item"
])
def test_restore_fingerprint_detects_row_loss_in_selected_schema(
    monkeypatch, load_eval, lost_table
):
    resilience = load_eval("shared-state-pilot/resilience.py")
    tables = [
        "milestone", "task", "run", "event", "knowledge", "task_completion",
        "knowledge_approval", "repository_task_alias", "repository_document",
        "repository_operation", "project_profile_item",
    ]

    def run(argv):
        query = argv[-1]
        database = argv[-3]
        if "pg_tables" in query:
            return ("\n".join(sorted(tables)) + "\n").encode()
        table = query.split("FROM memory.", 1)[1].split()[0].strip('"')
        if database == "restored" and table == lost_table:
            return b""
        return ('{"record": "' + table + '"}\n').encode()

    monkeypatch.setattr(resilience, "run", run)
    before = resilience.fingerprint([], "source")
    restored = resilience.fingerprint([], "restored")
    assert set(before) == set(tables)
    assert {name for name in tables if before[name] != restored[name]} == {lost_table}


@pytest.mark.parametrize("duplicate", [False, True])
def test_parquet_reads_batches_and_checks_unselected_duplicates(
    tmp_path, monkeypatch, load_eval, duplicate
):
    path = tmp_path / "dataset.parquet"
    path.write_bytes(b"synthetic fixture")
    cases = [{"flow": "fix", "instance_id": str(i), "base_commit": "base",
              "statement_sha256": hashlib.sha256(f"case {i}".encode()).hexdigest()}
             for i in range(10)]
    manifest = {"cases": cases, "datasets": {"fix": {
        "parquet_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
    }}}
    rows = [{"instance_id": str(i), "base_commit": "base", "problem_statement": f"case {i}"}
            for i in range(11)]
    tail = rows[-1] if duplicate else rows[-1] | {"instance_id": "extra"}

    class Reader:
        def __init__(self, dataset):
            assert dataset == path

        def close(self):
            pass

        def iter_batches(self, *, batch_size, columns):
            assert 0 < batch_size < 10_000
            assert set(columns) == {"instance_id", "base_commit", "problem_statement"}
            for group in (rows[:5], rows[5:], [tail]):
                yield types.SimpleNamespace(to_pylist=lambda: group)

    def eager(*args, **kwargs):
        pytest.fail("the full Parquet dataset was loaded eagerly")

    arrow = types.ModuleType("pyarrow")
    parquet = types.ModuleType("pyarrow.parquet")
    arrow.parquet = parquet
    parquet.ParquetFile = Reader
    parquet.read_table = eager
    monkeypatch.setitem(sys.modules, "pyarrow", arrow)
    monkeypatch.setitem(sys.modules, "pyarrow.parquet", parquet)
    suite = load_eval("standard-pipeline/verify_suite.py")
    if duplicate:
        with pytest.raises(ValueError, match="Duplicate dataset ID"):
            suite.verify(manifest, {"fix": path})
    else:
        assert suite.verify(manifest, {"fix": path}) == [
            {"flow": "fix", **row} for row in rows[:10]
        ]
