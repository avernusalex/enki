"""Small synthetic workflow traces shared by the Coordinator tests."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path

from enki.model_matrix import ROLES
from enki.run_report import report_estimates, report_tokens, timestamp


TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens")
DELEGATED_ROLES = tuple(role for role in ROLES if role != "coordinator")
RATED_MODEL = "gpt-6.2-sol"


def receipt(action, outcome="ok", **details):
    return {"action": action, "outcome": outcome, **details}


def receipts(sequence):
    return [receipt(*item.split(":")) for item in sequence.split()]


@dataclass(frozen=True)
class Observation:
    action: str
    violation: str | None = None
    model_calls: int | None = None
    cost: Decimal | None = None


def measure(expected, observed):
    """Report order and violations independently of optional native measurements."""
    actions = [item.action for item in observed]
    return {
        "actions": actions,
        "order_ok": actions == expected,
        "violations": [item.violation for item in observed if item.violation is not None],
        "known_model_calls": sum(item.model_calls for item in observed if item.model_calls is not None),
        "missing_model_calls": sum(item.model_calls is None for item in observed),
        "known_cost": sum((item.cost for item in observed if item.cost is not None), Decimal(0)),
        "missing_cost": sum(item.cost is None for item in observed),
    }


def json_records(path):
    with path.open(encoding="utf-8") as source:
        for line in source:
            record = json.loads(line)
            if not isinstance(record, dict):
                raise ValueError("Expected a JSON object")
            yield record


def text_id(value):
    return isinstance(value, str) and bool(value.strip())


def root_usage(records, thread_id):
    responses = defaultdict(lambda: defaultdict(set))
    unidentified = False
    for record in records:
        payload = record.get("payload")
        if not isinstance(payload, dict) or payload.get("thread_id") != thread_id:
            continue
        if not (record.get("type") == "token_usage_record" or
                (record.get("type") == "event_msg" and payload.get("type") == "token_usage_record")):
            continue
        response_id = payload.get("response_id")
        if not text_id(response_id):
            unidentified = True
            continue
        response = responses[response_id]
        if text_id(payload.get("model")):
            response["model"].add(payload["model"])
        usage = payload.get("usage")
        if isinstance(usage, dict):
            for key in TOKEN_FIELDS:
                count = usage.get(key)
                if type(count) is int and count >= 0:
                    response[key].add(count)

    totals = dict.fromkeys(TOKEN_FIELDS)
    if not responses or unidentified:
        return {"model_calls": None, **totals, "estimated_api_standard_short_usd": None}

    for response in responses.values():
        if len(response["input_tokens"]) == len(response["cached_input_tokens"]) == 1:
            if min(response["cached_input_tokens"]) > min(response["input_tokens"]):
                response["cached_input_tokens"].clear()
    for key in TOKEN_FIELDS:
        if all(len(response[key]) == 1 for response in responses.values()):
            totals[key] = sum(min(response[key]) for response in responses.values())

    estimate = None
    if all(response["model"] == {RATED_MODEL} for response in responses.values()):
        tokens = report_tokens(totals, {"state": "measured"})
        estimate = report_estimates(tokens, RATED_MODEL, "codex")["api_standard_short_usd"]["value"]
    return {"model_calls": len(responses), **totals, "estimated_api_standard_short_usd": estimate}


def journal_roles(records, expected_roles):
    roles = []
    active = set()
    completed = set()
    violations = Counter()
    timestamps = []
    for event in records:
        kind = event.get("type")
        if kind in ("pause", "resume"):
            continue
        if kind not in ("invoke", "complete"):
            violations["unknown_event"] += 1
            continue
        identity = event.get("invocation_id")
        if not text_id(identity):
            violations["missing_invocation_id"] += 1
            continue
        timestamps.append(event.get("timestamp"))
        if kind == "invoke":
            role = event.get("role")
            recognized = role in DELEGATED_ROLES
            roles.append(role if recognized else None)
            if not recognized:
                violations["unknown_role"] += 1
            if identity in active or identity in completed:
                violations["duplicate_invocation"] += 1
            else:
                if active:
                    violations["overlapping_invocation"] += 1
                active.add(identity)
        elif identity in active:
            active.remove(identity)
            completed.add(identity)
        else:
            issue = "duplicate_completion" if identity in completed else "completion_without_invocation"
            violations[issue] += 1

    span = None
    if active:
        violations["missing_completion"] = len(active)
    if timestamps and not violations:
        try:
            times = [timestamp(value) for value in timestamps]
        except ValueError:
            pass
        else:
            if times == sorted(times):
                span = (times[-1] - times[0]).total_seconds()
    order_ok = roles == expected_roles
    if not order_ok:
        violations["role_order"] = 1
    return {"roles": roles, "order_ok": order_ok, "violations": dict(violations), "journal_span_seconds": span}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Aggregate one synthetic Coordinator observation offline.")
    parser.add_argument("--session", required=True, type=Path, help="Single-use Codex root session JSONL")
    parser.add_argument("--thread-id", required=True, help="Exact Coordinator thread ID")
    parser.add_argument("--events", required=True, type=Path, help="Enki events.jsonl for the same arm")
    parser.add_argument("--expected-roles", required=True, nargs="*", metavar="ROLE")
    args = parser.parse_args(argv)
    if not text_id(args.thread_id) or any(role not in DELEGATED_ROLES for role in args.expected_roles):
        print(json.dumps({"error": "invalid_thread_or_expected_role"}))
        return 2
    try:
        usage = root_usage(json_records(args.session), args.thread_id)
        journal = journal_roles(json_records(args.events), args.expected_roles)
    except (OSError, ValueError):
        print(json.dumps({"error": "unreadable_or_invalid_jsonl"}))
        return 2
    print(json.dumps({**usage, **journal}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
