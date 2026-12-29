import pytest

from test_run_report import event, finish, invoke, row, start
from test_run_report import report_cli as report_cli, run_args as run_args
from test_telemetry import export, project as project, read_summary, store_snapshot


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\u0085"])
def test_journal_round_trips_unicode_line_separators(report_cli, run_args, separator):
    run = start(report_cli, run_args)
    event(report_cli, run, invoke())
    detail = f"before{separator}after"
    event(report_cli, run, {
        "type": "complete", "event_id": "done", "invocation_id": "dev-1",
        "status": "completed", "summary": detail, "findings": [detail],
    })

    _, snapshot = finish(report_cli, run)

    assert row(snapshot, "dev-1")["summary"] == detail
    assert row(snapshot, "dev-1")["findings"] == [detail]


@pytest.mark.parametrize(("field", "value"), [("parent_id", "child"), ("role", "planner")])
def test_telemetry_rejects_invocation_mismatch_against_event(project, report_cli, field, value):
    work, _, make_run = project
    finish(report_cli, make_run("valid"))
    run = make_run("corrupt")
    event(report_cli, run, invoke("parent"))
    event(report_cli, run, invoke("child", parent_id="parent"))
    _, snapshot = finish(report_cli, run)
    row(snapshot, "child")[field] = value
    store_snapshot(run, snapshot)

    result = export(work, work.parent / "telemetry.jsonl")

    receipt = read_summary(result, 2)
    assert receipt["invalid"] == 1
    assert receipt["exported"] == 1
