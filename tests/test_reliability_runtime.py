import json

import pytest

from boundary_support import entry, plan_file, write
from enki import process_context, runtime
from test_process_context import project_context as project_context
from test_runtime import workspace as workspace


@pytest.mark.parametrize("outcome", ["clarify", "incomplete"])
def test_review_resume_rejects_drift_from_targeted_candidate(workspace, outcome):
    workspace.start("fix")
    workspace.initialize("fix")
    workspace.step("plan", reuse="Existing check covers the defect")
    workspace.step("baseline", "pass")
    developer = plan_file(workspace.scratch, role="developer", allowed=[entry("src/tool.py")])
    current = workspace.prepare(developer)["invocation_id"]
    write(workspace.root, "src/tool.py", "value = 2\n")
    assert workspace.complete(current, "completed", "--outcome", "ok")["audit"]["allowed"]
    workspace.step("targeted", "pass")
    reviewer = plan_file(workspace.scratch, role="reviewer")
    current = workspace.prepare(reviewer)["invocation_id"]
    workspace.complete(current, "completed", "--outcome", outcome)
    workspace.report("finish", "--status", "paused")
    workspace.report("event", "--event-json", json.dumps({"type": "resume", "event_id": "resume-1"}))
    assert workspace.step("resume")["action"] == "reviewer"
    journal = workspace.journal()
    state = (workspace.state / "state.json").read_bytes()
    write(workspace.root, "src/tool.py", "value = 3\n")

    rejected = workspace.prepare(reviewer, exit_codes=(1, 2))

    assert rejected.get("error"), rejected
    assert workspace.journal() == journal
    assert (workspace.state / "state.json").read_bytes() == state


def test_init_retry_accepts_same_report_after_failed_initial_state_write(
    workspace, monkeypatch, capsys
):
    workspace.start("plan")
    monkeypatch.chdir(workspace.root)

    def fail(_):
        raise OSError("injected initial state write failure")

    with monkeypatch.context() as fault:
        fault.setattr(runtime.Runtime, "save", fail)
        code = runtime.main([
            "init", "--state", str(workspace.state), "--run-dir", str(workspace.run_dir),
            "--pipeline", "plan",
        ])
    assert code == 2 and "injected initial state write failure" in capsys.readouterr().out
    workspace.state = workspace.scratch / "retry-state"

    result = workspace.initialize("plan")

    assert result["action"] == "planner"
    assert workspace.journal() == []


@pytest.mark.parametrize("event", ["[]", "null", "42", '"receipt"'])
def test_step_rejects_nonobject_receipt_with_structured_error(workspace, event):
    workspace.start("plan")
    workspace.initialize("plan")
    original = (workspace.state / "state.json").read_bytes()

    rejected = workspace.runtime("step", "--event-json", event, exit_codes=(2,))

    assert rejected.get("error"), rejected
    assert (workspace.state / "state.json").read_bytes() == original
    assert workspace.journal() == []


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_iac_context_includes_rules_after_fenced_headings(project_context, fence):
    ops = project_context / "docs/llm/ops/iac.md"
    original = ops.read_text()
    ops.write_text(original.replace(
        "## Disposable Target\n", f"## Disposable Target\n\nExample\n\n{fence}sh\n"
        f"# shell comment\n## Mock heading\nprintf sample\n{fence}\n\n"
        "Unique disposable target rule\n", 1,
    ))

    context = process_context.compile_context(project_context, "iac", "codex")

    assert "printf sample" in context["text"]
    assert "Unique disposable target rule" in context["text"]
