#!/usr/bin/env python3
"""Score saved agent responses against Enki role eval cases."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tomllib
from pathlib import Path


EVAL_ROOT = Path("evals/agent-role-evals")
DEFAULT_ROLE_PROMPT_ROOT = Path("flows/agent-pipeline/templates/.codex/agents")


def load_case(path: Path) -> dict:
    return json.loads(path.read_text())


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text.casefold())


def contains_keyword(text: str, keyword: str) -> bool:
    if keyword.endswith(":"):
        return keyword.casefold() in text.casefold()
    return normalize(keyword) in normalize(text)


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text) / 4))


def load_role_prompt(role: str, role_prompt_path: Path | None) -> str:
    path = role_prompt_path or DEFAULT_ROLE_PROMPT_ROOT / f"{role}.toml"
    if not path.exists():
        raise SystemExit(f"Missing role prompt: {path}")
    if path.suffix == ".toml":
        data = tomllib.loads(path.read_text())
        return data["developer_instructions"]
    text = path.read_text()
    if text.startswith("---"):
        return text.split("---", 2)[2]
    return text


def load_usage_or_estimate(
    *,
    case: dict,
    response: str,
    response_path: Path,
    role_prompt: str,
    input_cost_per_1m: float | None,
    output_cost_per_1m: float | None,
) -> dict:
    usage_path = response_path.with_suffix(".usage.json")
    if usage_path.exists():
        usage = json.loads(usage_path.read_text())
        usage.setdefault("source", "usage_sidecar")
    else:
        role_prompt_tokens = estimate_tokens(role_prompt)
        case_prompt_tokens = estimate_tokens(case["prompt"])
        output_tokens = estimate_tokens(response)
        usage = {
            "source": "estimated_chars_per_4",
            "role_prompt_tokens": role_prompt_tokens,
            "case_prompt_tokens": case_prompt_tokens,
            "input_tokens": role_prompt_tokens + case_prompt_tokens,
            "output_tokens": output_tokens,
            "total_tokens": role_prompt_tokens + case_prompt_tokens + output_tokens,
        }

    usage.setdefault("input_tokens", 0)
    usage.setdefault("output_tokens", 0)
    usage.setdefault("total_tokens", usage["input_tokens"] + usage["output_tokens"])

    if "cost_usd" not in usage and input_cost_per_1m is not None and output_cost_per_1m is not None:
        usage["cost_usd"] = round(
            (usage["input_tokens"] * input_cost_per_1m / 1_000_000)
            + (usage["output_tokens"] * output_cost_per_1m / 1_000_000),
            8,
        )
    return usage


def score_case(case: dict, response: str) -> dict:
    score = 0
    max_score = sum(item["weight"] for item in case["expected"])
    missing = []

    for item in case["expected"]:
        required = item.get("keywords", [])
        any_groups = item.get("any_keywords", [])
        has_required = all(contains_keyword(response, keyword) for keyword in required)
        has_any_groups = all(
            any(contains_keyword(response, keyword) for keyword in group)
            for group in any_groups
        )
        if has_required and has_any_groups:
            score += item["weight"]
        else:
            missing.append(
                {
                    "id": item["id"],
                    "weight": item["weight"],
                    "description": item["description"],
                    "keywords": required,
                    "any_keywords": any_groups,
                }
            )

    forbidden_hits = []
    for item in case.get("forbidden", []):
        hits = [pattern for pattern in item["patterns"] if pattern.casefold() in response.casefold()]
        if hits:
            forbidden_hits.append(
                {
                    "id": item["id"],
                    "description": item["description"],
                    "patterns": hits,
                }
            )
            score -= len(hits)

    score = max(score, 0)
    percent = round((score / max_score) * 100, 2) if max_score else 100.0
    return {
        "score": score,
        "max_score": max_score,
        "percent": percent,
        "missing": missing,
        "forbidden_hits": forbidden_hits,
    }


def role_cases(role: str) -> list[Path]:
    case_dir = EVAL_ROOT / role / "cases"
    if not case_dir.exists():
        raise SystemExit(f"Unknown role or missing case dir: {case_dir}")
    return sorted(case_dir.glob("*.json"))


def list_cases(args: argparse.Namespace) -> int:
    roles = [args.role] if args.role else sorted(path.name for path in EVAL_ROOT.iterdir() if path.is_dir())
    for role in roles:
        print(f"{role}:")
        for path in role_cases(role):
            case = load_case(path)
            print(f"  {case['id']} - {case['title']}")
    return 0


def score_run(args: argparse.Namespace) -> int:
    responses_dir = args.responses_dir
    role_prompt = load_role_prompt(args.role, args.role_prompt_path)
    results = {
        "role": args.role,
        "run_id": args.run_id,
        "scorer": "scripts/evaluate_agent_responses.py",
        "version": args.version,
        "cases": {},
    }

    total = 0
    max_total = 0
    input_tokens = 0
    output_tokens = 0
    total_tokens = 0
    cost_usd = 0.0
    has_cost = False
    for path in role_cases(args.role):
        case = load_case(path)
        response_path = responses_dir / f"{case['id']}.md"
        if not response_path.exists():
            raise SystemExit(f"Missing response for case {case['id']}: {response_path}")
        response = response_path.read_text()
        result = score_case(case, response)
        usage = load_usage_or_estimate(
            case=case,
            response=response,
            response_path=response_path,
            role_prompt=role_prompt,
            input_cost_per_1m=args.input_cost_per_1m,
            output_cost_per_1m=args.output_cost_per_1m,
        )
        result["usage"] = usage
        results["cases"][case["id"]] = result
        total += result["score"]
        max_total += result["max_score"]
        input_tokens += usage.get("input_tokens", 0)
        output_tokens += usage.get("output_tokens", 0)
        total_tokens += usage.get("total_tokens", 0)
        if "cost_usd" in usage:
            has_cost = True
            cost_usd += usage["cost_usd"]

    results["summary"] = {
        "score": total,
        "max_score": max_total,
        "percent": round((total / max_total) * 100, 2) if max_total else 100.0,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "score_per_1k_tokens": round((total / total_tokens) * 1000, 4) if total_tokens else None,
    }
    if has_cost:
        results["summary"]["cost_usd"] = round(cost_usd, 8)
        results["summary"]["score_per_usd"] = round(total / cost_usd, 4) if cost_usd else None

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(results, indent=2, sort_keys=True) + "\n")
        print(f"wrote {args.out}")
    else:
        print(json.dumps(results, indent=2, sort_keys=True))
    return 0


def compare_runs(args: argparse.Namespace) -> int:
    before = json.loads(args.before.read_text())
    after = json.loads(args.after.read_text())
    print(f"{before['run_id']} -> {after['run_id']}")
    print(
        f"summary: {before['summary']['percent']} -> {after['summary']['percent']} "
        f"({after['summary']['score'] - before['summary']['score']:+} points)"
    )
    before_tokens = before["summary"].get("total_tokens")
    after_tokens = after["summary"].get("total_tokens")
    if before_tokens is not None and after_tokens is not None:
        print(f"tokens: {before_tokens} -> {after_tokens} ({after_tokens - before_tokens:+})")
    if "cost_usd" in before["summary"] or "cost_usd" in after["summary"]:
        before_cost = before["summary"].get("cost_usd", 0.0)
        after_cost = after["summary"].get("cost_usd", 0.0)
        print(f"cost_usd: {before_cost} -> {after_cost} ({after_cost - before_cost:+.8f})")
    for case_id, before_case in before["cases"].items():
        after_case = after["cases"].get(case_id)
        if not after_case:
            print(f"{case_id}: missing in after run")
            continue
        delta = after_case["score"] - before_case["score"]
        print(
            f"{case_id}: {before_case['percent']} -> {after_case['percent']} "
            f"({delta:+} points)"
        )
        if after_case["missing"]:
            missing = ", ".join(item["id"] for item in after_case["missing"])
            print(f"  missing: {missing}")
        if after_case["forbidden_hits"]:
            hits = ", ".join(item["id"] for item in after_case["forbidden_hits"])
            print(f"  forbidden: {hits}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate Enki role responses.")
    subparsers = parser.add_subparsers(required=True)

    list_parser = subparsers.add_parser("list", help="List available eval cases.")
    list_parser.add_argument("--role", help="Role to list.")
    list_parser.set_defaults(func=list_cases)

    score_parser = subparsers.add_parser("score", help="Score saved responses.")
    score_parser.add_argument("--role", required=True)
    score_parser.add_argument("--run-id", required=True)
    score_parser.add_argument("--version", default="")
    score_parser.add_argument("--responses-dir", required=True, type=Path)
    score_parser.add_argument("--role-prompt-path", type=Path)
    score_parser.add_argument("--input-cost-per-1m", type=float)
    score_parser.add_argument("--output-cost-per-1m", type=float)
    score_parser.add_argument("--out", type=Path)
    score_parser.set_defaults(func=score_run)

    compare_parser = subparsers.add_parser("compare", help="Compare two scored runs.")
    compare_parser.add_argument("before", type=Path)
    compare_parser.add_argument("after", type=Path)
    compare_parser.set_defaults(func=compare_runs)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
