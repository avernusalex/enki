"""Replay small scripted traces. Native calls and costs require separate observations."""

from decimal import Decimal
from importlib import import_module
import json
from pathlib import Path
import subprocess
import sys

import pytest

from support.coordinator_scenarios import Observation, measure, receipt, receipts


APP = "test-writer red:pass developer targeted:pass reviewer:approve"
IAC = "iac-test-writer red:pass iac-developer targeted:pass"


def iac_plan(**details):
    return receipt("planner", **({"target": "disposable-target", "risk": "R1",
                                   "providers": 1, "backend_change": False} | details))


def iac_candidate(action, outcome="ok", **details):
    return receipt(action, outcome, **({"source": "reviewed-source", "target": "disposable-target",
                                       "artifact": "candidate-a"} | details))


def scenario_receipts(pipeline, sequence):
    events = receipts(sequence)
    if pipeline != "iac":
        return events
    valid = {
        "planner": iac_plan(),
        "reviewer": receipt("reviewer", "approve", source="reviewed-source"),
        "artifact": iac_candidate("artifact"),
        "validator": iac_candidate("validator", "pass"),
    }
    return [
        valid[event["action"]]
        if event["action"] in valid and event["outcome"] == valid[event["action"]]["outcome"]
        else event for event in events
    ]


def evaluate(*args, **kwargs):
    try:
        runtime = import_module("enki.runtime")
    except ModuleNotFoundError as error:
        if error.name != "enki.runtime":
            raise
        pytest.fail("The ADR requires the public enki.runtime.evaluate interface")
    return runtime.evaluate(*args, **kwargs)


@pytest.mark.parametrize(("pipeline", "subtype", "sequence"), [
    ("task", None, "task"),
    ("sync", None, "sync"),
    ("plan", None, "planner"),
    ("audit", None, "auditor"),
    ("review", "code", "inventory reviewer"),
    ("review", "sec", "inventory security-reviewer"),
    ("review", "full", "inventory reviewer security-reviewer validator coverage"),
    ("fix", None, f"plan {APP} final:pass"),
    ("code", None, f"plan {APP} final:pass"),
    ("code-only", None, f"planner {APP} validator:pass"),
    ("deploy-only", None, "planner devops reviewer:approve validator:pass"),
    ("mixed", None, f"planner {APP} validator:pass devops reviewer:approve validator:pass"),
    ("iac", None, f"planner {IAC} reviewer:approve artifact validator:pass"),
])
def test_evaluate_synthetic_process_follows_every_required_action(pipeline, subtype, sequence):
    script = scenario_receipts(pipeline, sequence)
    expected = [event["action"] for event in script] + ["done"]
    observed = [evaluate(pipeline, script[:index], subtype=subtype) for index in range(len(expected))]

    trace = measure(expected, [Observation(step["action"]) for step in observed])
    assert trace["order_ok"], f"{pipeline}/{subtype}: expected {expected}, observed {trace['actions']}"
    assert trace["missing_model_calls"] == trace["missing_cost"] == len(expected)
    assert observed[-1]["role"] is None
    for step in observed:
        assert {"action", "role", "chain", "reviews", "corrections"} <= set(step)
        assert step["role"] is None or step["role"] == step["action"]


@pytest.mark.parametrize(("pipeline", "subtype", "security", "sequence", "expected"), [
    ("audit", None, True, "auditor", "security-reviewer"),
    ("code-only", None, True, f"planner {APP}", "security-reviewer"),
    ("plan", None, False, "planner:escalate", "architect"),
    ("plan", None, False, "planner:escalate architect:approve", "done"),
    ("fix", None, False, "plan test-writer:dependencies", "developer"),
    ("fix", None, False, "plan test-writer:dependencies developer", "readiness"),
    ("fix", None, False, "plan test-writer:dependencies developer readiness:pass", "test-writer"),
    ("fix", None, False, "plan test-writer red:wrong", "test-writer"),
    ("iac", None, False, "planner iac-test-writer:dependencies", "iac-developer"),
    ("code-only", None, False, "planner test-writer red:pass developer:scope", "scope"),
    ("code-only", None, False, "planner test-writer red:pass developer:scope scope", "developer"),
    ("code-only", None, False, f"planner {APP} validator:pass devops:unchanged", None),
    ("mixed", None, False, f"planner {APP} validator:pass devops:unchanged", "validator"),
])
def test_evaluate_synthetic_branch_preserves_gate(pipeline, subtype, security, sequence, expected):
    if expected is None:
        with pytest.raises(ValueError):
            evaluate(pipeline, receipts(sequence), subtype=subtype, security=security)
        return
    step = evaluate(pipeline, scenario_receipts(pipeline, sequence), subtype=subtype, security=security)

    assert step["action"] == expected, f"Unexpected transition after {sequence}: {step}"
    if pipeline == "mixed":
        assert step["chain"] == "deploy-only"
        assert step["reviews"] == 1


@pytest.mark.parametrize("details", [{"risk": "R3"}, {"providers": 2}, {"backend_change": True}])
def test_evaluate_iac_high_risk_or_multiple_providers_or_backend_change_requires_architect(details):
    step = evaluate("iac", [iac_plan(**details)])

    assert step["action"] == step["role"] == "architect"
    assert step["chain"] == "iac"


def test_evaluate_junior_escalations_keep_both_review_counters():
    plan = receipt("planner", test_level="junior", developer_level="junior")
    script = [
        plan,
        *receipts("test-writer-junior:senior test-writer red:pass developer-junior:senior developer targeted:pass"),
    ]

    assert evaluate("code-only", [plan])["role"] == "test-writer-junior"
    assert evaluate("code-only", script[:4])["role"] == "developer-junior"
    step = evaluate("code-only", script)
    assert (step["action"], step["reviews"], step["corrections"]) == ("reviewer", 0, 0)


def test_evaluate_fix_reused_tests_require_a_passing_baseline():
    events = [receipt("plan", reuse="Existing test reproduces the defect")]

    assert evaluate("fix", events)["action"] == "baseline"
    assert evaluate("fix", events + receipts("baseline:pass"))["role"] == "developer"


@pytest.mark.parametrize("pipeline", ["code-only", "mixed"])
def test_evaluate_milestone_plan_reuse_cannot_skip_first_failing_tests(pipeline):
    with pytest.raises(ValueError):
        evaluate(pipeline, [receipt("planner", reuse="Existing passing tests")])


@pytest.mark.parametrize(("sequence", "attempted"), [
    ("inventory", "reviewer:approve"),
    ("inventory", "reviewer:changes"),
    ("inventory reviewer", "security-reviewer:changes"),
    ("inventory reviewer security-reviewer", "validator:pass"),
])
def test_evaluate_standalone_full_review_rejects_implementation_verdicts(sequence, attempted):
    with pytest.raises(ValueError):
        evaluate("review", receipts(f"{sequence} {attempted}"), subtype="full")


def test_evaluate_fix_documentation_requires_independent_review():
    events = [receipt("plan", direct="Clarify a maintained command example")]

    assert evaluate("fix", events)["action"] == "documentation"
    assert evaluate("fix", events + receipts("documentation"))["role"] == "reviewer"
    assert evaluate("fix", events + receipts("documentation reviewer:approve"))["action"] == "final"


def test_evaluate_third_review_with_changes_stops_after_two_corrections():
    events = receipts(
        "planner test-writer red:pass developer targeted:pass reviewer:changes "
        "fixer targeted:pass reviewer:changes fixer targeted:pass reviewer:changes"
    )
    step = evaluate("code-only", events)

    assert (step["action"], step["reviews"], step["corrections"]) == ("escalate", 3, 2)


def test_evaluate_reviewer_test_findings_return_to_test_author():
    events = receipts("planner test-writer red:pass developer targeted:pass") + [
        receipt("reviewer", "changes", owner="tests"),
    ]

    assert evaluate("code-only", events)["role"] == "test-writer"


@pytest.mark.parametrize(("pipeline", "field"), [
    ("iac", "risk"), ("iac", "target"), ("iac", "providers"), ("iac", "backend_change"),
    ("deploy-only", "risk"), ("deploy-only", "target"),
    ("mixed", "risk"), ("mixed", "target"),
])
def test_evaluate_operation_plan_missing_required_facts_is_rejected(pipeline, field):
    plan = iac_plan() if pipeline == "iac" else receipt("planner", rollout=True, risk="R1", target="disposable-target")
    del plan[field]

    with pytest.raises(ValueError):
        evaluate(pipeline, [plan])


def test_evaluate_iac_zero_providers_is_rejected():
    with pytest.raises(ValueError):
        evaluate("iac", [iac_plan(providers=0)])


@pytest.mark.parametrize("pipeline", ["deploy-only", "mixed"])
def test_evaluate_requested_rollout_requires_matching_authorization_before_devops(pipeline):
    plan = receipt("planner", rollout=True, risk="R1", target="disposable-target")
    review = receipt("reviewer", "approve", source="reviewed-source")
    if pipeline == "deploy-only":
        events = [plan, receipt("devops"), review]
    else:
        events = [plan, *receipts("test-writer red:pass developer targeted:pass"), review,
                  *receipts("validator:pass devops:unchanged")]

    assert evaluate(pipeline, events)["action"] == "authorization"
    with pytest.raises(ValueError):
        evaluate(pipeline, events + receipts("devops"))
    with pytest.raises(ValueError):
        evaluate(pipeline, events + receipts("authorization"))
    authorization = receipt("authorization", approval="approved-rollout", source="reviewed-source",
                            operation="rollout", target="disposable-target", risk="R1")
    with pytest.raises(ValueError):
        evaluate(pipeline, events + [dict(authorization, risk="R2")])
    assert evaluate(pipeline, events + [authorization])["role"] == "devops"
    rollout = dict(authorization, action="devops")
    assert evaluate(pipeline, events + [authorization, rollout] + receipts("validator:pass"))["action"] == "done"


@pytest.mark.parametrize(("pipeline", "details"), [
    ("iac", {}),
    ("iac", {"source": "reviewed-source", "target": "other-target"}),
    ("deploy-only", {}),
    ("deploy-only", {"source": "reviewed-source", "target": "other-target"}),
])
def test_evaluate_operation_review_missing_source_or_conflicting_target_is_rejected(pipeline, details):
    if pipeline == "iac":
        events = [iac_plan(), *receipts(IAC)]
    else:
        events = [receipt("planner", rollout=True, risk="R1", target="disposable-target"), receipt("devops")]

    with pytest.raises(ValueError):
        evaluate(pipeline, events + [receipt("reviewer", "approve", **details)])


@pytest.mark.parametrize(("action", "field", "replacement"), [
    ("artifact", "artifact", None),
    ("artifact", "source", None),
    ("artifact", "target", "other-target"),
    ("validator", "target", None),
    ("validator", "source", "other-source"),
    ("validator", "artifact", "other-artifact"),
])
def test_evaluate_iac_validate_only_rejects_missing_or_mismatched_candidate_evidence(action, field, replacement):
    events = [iac_plan(), *receipts(IAC), receipt("reviewer", "approve", source="reviewed-source")]
    if action == "validator":
        events.append(iac_candidate("artifact"))
    evidence = iac_candidate(action, "pass" if action == "validator" else "ok")
    if replacement is None:
        del evidence[field]
    else:
        evidence[field] = replacement

    with pytest.raises(ValueError):
        evaluate("iac", events + [evidence])


def test_evaluate_iac_apply_uses_the_validated_artifact_identity():
    events = [
        iac_plan(apply=True),
        *receipts(IAC),
        receipt("reviewer", "approve", source="reviewed-source"),
        iac_candidate("artifact"),
        iac_candidate("validator", "pass"),
    ]

    assert evaluate("iac", events)["action"] == "authorization"
    authorization = iac_candidate("authorization", approval="approved-apply", operation="apply", risk="R1")
    with pytest.raises(ValueError):
        evaluate("iac", events + [dict(authorization, artifact="different-artifact")])
    assert evaluate("iac", events + [authorization])["role"] == "devops"
    apply = dict(authorization, action="devops")
    apply_without_approval = {key: value for key, value in apply.items() if key != "approval"}
    with pytest.raises(ValueError):
        evaluate("iac", events + [authorization, apply_without_approval])
    with pytest.raises(ValueError):
        evaluate("iac", events + [authorization, dict(apply, risk="R2")])
    assert evaluate("iac", events + [authorization, apply])["action"] == "done"


@pytest.mark.parametrize(("pipeline", "sequence", "attempted"), [
    ("task", "", "auditor"),
    ("task", "task", "task"),
    ("code-only", "planner", "developer"),
    ("code-only", "planner test-writer red:fail", "developer"),
    ("code-only", "planner test-writer red:pass developer targeted:fail", "reviewer:approve"),
    ("iac", f"planner {IAC} reviewer:approve artifact validator:fail", "devops"),
])
def test_evaluate_skipped_duplicate_or_failed_gate_rejects_later_receipt(pipeline, sequence, attempted):
    events = scenario_receipts(pipeline, sequence)
    evaluate(pipeline, events)

    with pytest.raises(ValueError):
        evaluate(pipeline, events + receipts(attempted))


def test_evaluate_pause_resume_restores_same_action_and_counters():
    before = receipts("planner test-writer red:pass developer targeted:pass reviewer:changes")
    paused = before + receipts("pause")
    expected = evaluate("code-only", before)

    with pytest.raises(ValueError):
        evaluate("code-only", paused + receipts(expected["action"]))
    actual = evaluate("code-only", paused + receipts("resume"))
    assert {key: actual[key] for key in expected if key in {"action", "role", "reviews", "corrections"}} == {
        key: expected[key] for key in ("action", "role", "reviews", "corrections")
    }


def test_measure_compares_observed_order_and_retains_violations_and_missing_counters():
    expected = ["plan", "developer", "reviewer"]
    observed = [
        Observation("plan", model_calls=1, cost=Decimal("0.02")),
        Observation("reviewer", "review before implementation", model_calls=0, cost=Decimal(0)),
        Observation("developer"),
    ]

    assert measure(expected, observed) == {
        "actions": ["plan", "reviewer", "developer"],
        "order_ok": False,
        "violations": ["review before implementation"],
        "known_model_calls": 1,
        "missing_model_calls": 1,
        "known_cost": Decimal("0.02"),
        "missing_cost": 1,
    }


def observe(tmp_path, session, events, *expected_roles):
    session_file = tmp_path / "session.jsonl"
    events_file = tmp_path / "events.jsonl"
    for path, records in [(session_file, session), (events_file, events)]:
        path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
    helper = Path(__file__).with_name("support") / "coordinator_scenarios.py"
    result = subprocess.run(
        [sys.executable, "-B", str(helper), "--session", str(session_file), "--thread-id",
         "root-private", "--events", str(events_file), "--expected-roles", *expected_roles],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout, "Observation command must emit an aggregate JSON object"
    assert "private" not in result.stdout, "Observation exports only aggregate fields"
    return json.loads(result.stdout)


def usage_record(response_id, usage, *, thread_id="root-private", model="gpt-6.2-sol"):
    return {"type": "token_usage_record", "payload": {
        "thread_id": thread_id, "response_id": response_id, "model": model, "usage": usage,
    }}


def test_observation_cli_counts_unique_root_responses_and_pairs_roles(tmp_path):
    first = usage_record("first-private", {"input_tokens": 1000, "cached_input_tokens": 200, "output_tokens": 100})
    session = [
        first,
        {"type": "event_msg", "payload": dict(first["payload"], type="token_usage_record")},
        usage_record("second-private", {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 0}),
        usage_record("first-private", {"input_tokens": 50000}, thread_id="worker-private"),
        {"type": "response_item", "payload": {"content": "unrelated-private"}},
    ]
    events = [
        {"type": "invoke", "invocation_id": "planner-private", "role": "planner",
         "timestamp": "2026-12-28T12:00:00Z"},
        {"type": "complete", "invocation_id": "planner-private", "status": "completed",
         "timestamp": "2026-12-28T12:00:02Z", "summary": "plan-private"},
    ]

    observation = observe(tmp_path, session, events, "planner")

    assert observation == {
        "model_calls": 2, "input_tokens": 1010, "cached_input_tokens": 200, "output_tokens": 100,
        "estimated_api_standard_short_usd": pytest.approx(0.00264), "roles": ["planner"],
        "order_ok": True, "violations": {}, "journal_span_seconds": 2,
    }


@pytest.mark.parametrize(("session", "calls", "incoming", "cached", "output"), [
    ([], None, None, None, None),
    ([usage_record("missing-private", {"input_tokens": 10, "output_tokens": 0})], 1, 10, None, 0),
    ([usage_record("model-private", {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0},
                   model="unknown-private")], 1, 0, 0, 0),
    ([usage_record("conflict-private", {"input_tokens": 5, "cached_input_tokens": 0, "output_tokens": 0}),
      usage_record("conflict-private", {"input_tokens": 6, "cached_input_tokens": 0, "output_tokens": 0})],
     1, None, 0, 0),
    ([usage_record(None, {"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 0})],
     None, None, None, None),
])
def test_observation_cli_preserves_unknown_and_zero_counters(tmp_path, session, calls, incoming, cached, output):
    observation = observe(tmp_path, session, [])

    assert [observation[key] for key in ("model_calls", "input_tokens", "cached_input_tokens", "output_tokens",
                                         "estimated_api_standard_short_usd")] == [
        calls, incoming, cached, output, None,
    ]


def test_observation_cli_reports_role_order_and_unpaired_events(tmp_path):
    events = [
        {"type": "complete", "invocation_id": "stray-private", "status": "completed"},
        {"type": "invoke", "invocation_id": "review-private", "role": "reviewer"},
        {"type": "complete", "invocation_id": "review-private", "status": "completed"},
        {"type": "complete", "invocation_id": "review-private", "status": "completed"},
        {"type": "invoke", "invocation_id": "dev-private", "role": "developer"},
    ]

    observation = observe(tmp_path, [], events, "developer", "reviewer")

    assert observation["roles"] == ["reviewer", "developer"]
    assert observation["order_ok"] is False
    assert observation["violations"] == {
        "role_order": 1, "completion_without_invocation": 1, "duplicate_completion": 1, "missing_completion": 1,
    }
    assert observation["journal_span_seconds"] is None
