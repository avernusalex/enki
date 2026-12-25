"""Regression checks for the workflow rules shipped in the agent templates."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path


TEMPLATES = Path(__file__).resolve().parents[1] / "flows/agent-pipeline/templates"


def _read(path: str) -> str:
    return (TEMPLATES / path).read_text(encoding="utf-8")


def _prompt(role: str) -> str:
    return tomllib.loads(_read(f".codex/agents/{role}.toml"))["developer_instructions"]


def _section(document: str, heading: str) -> str:
    lines = document.splitlines()
    assert heading in lines, f"Missing section {heading}"
    start = lines.index(heading) + 1
    level = len(heading.split()[0])
    fenced = False
    for stop, line in enumerate(lines[start:], start):
        if line.startswith("```"):
            fenced = not fenced
        if not fenced and re.match(rf"^#{{1,{level}}} ", line):
            return "\n".join(lines[start:stop])
    return "\n".join(lines[start:])


def _normalized(text: str) -> str:
    return " ".join(text.replace("`", "").replace("**", "").lower().split())


def _assert_terms(text: str, terms: tuple[str, ...], rule: str) -> None:
    normalized = _normalized(text)
    missing = [term for term in terms if term.lower() not in normalized]
    assert not missing, f"{rule} is missing {missing}"


def test_deploy_only_chain_reviews_and_rereviews_before_validator() -> None:
    discipline = _section(_read("AGENTS.md"), "### 4. Pipeline Discipline")
    chain = re.search(r"^- `deploy-only`:(.*(?:\n  .*\S)*)", discipline, re.MULTILINE)
    assert chain, "AGENTS.md must describe the deploy-only chain"

    assert re.search(r"devops.*reviewer.*fixer.*re-review.*validator", _normalized(chain[1])), (
        "Deploy-only must review the DevOps diff and re-review any Fixer changes before Validator"
    )


def test_mixed_rollout_requires_review_when_deployment_diff_changes() -> None:
    mixed = _section(_read("docs/llm/pipeline.md"), "### mixed")

    _assert_terms(
        mixed,
        ("Reviewer", "new deployment diff", "before rollout", "unchanged approved diff"),
        "The mixed chain's deployment review gate",
    )
    assert re.search(r"no (?:additional|extra) review|needs no (?:new )?review", _normalized(mixed)), (
        "Mixed should reuse approval for an unchanged approved deployment diff"
    )


def test_full_trigger_requires_explicit_iac_command() -> None:
    trigger = _section(_read("docs/llm/pipeline.md"), "## Триггер")
    type_selection = re.search(r"^3\. .+$", trigger, re.MULTILINE)
    assert type_selection, "The full trigger must identify its pipeline choices"

    chains = {chain for chain in ("code-only", "deploy-only", "iac", "mixed")
              if f"`{chain}`" in type_selection[0]}
    assert chains == {"code-only", "deploy-only", "mixed"}, (
        "enki full must offer only its three supported chains; IaC requires enki iac"
    )
    assert re.search(r"enki iac.{0,200}(?:explicit|явная)|explicit.{0,100}enki iac", _normalized(trigger)), (
        "The trigger must tell users to invoke enki iac explicitly"
    )


def test_planner_output_carries_iac_fields_and_architect_triggers() -> None:
    planner = _prompt("planner")
    output = _section(planner, "## Output format")

    _assert_terms(
        output,
        (
            "### Pipeline type", "IaC stack", "disposable target", "state backend",
            "allowed commands", "risk", "artifact identity", "rollback",
        ),
        "Planner's IaC handoff",
    )
    _assert_terms(
        planner, ("Architect", "R3", "multi-provider", "backend changes"),
        "Planner's IaC escalation criteria",
    )


def test_planner_only_assigns_levels_for_application_roles() -> None:
    planner = _prompt("planner")

    _assert_terms(
        planner, ("application roles only",),
        "The Developer and Test-writer level selection restriction",
    )


def test_iac_ops_template_requires_documented_apply_and_approved_artifact_identity() -> None:
    iac_ops = _read("docs/llm/ops/iac.md")
    preflight = _section(iac_ops, "## Preflight requirements")

    version = re.search(r"^Template-Version: (\d+)$", iac_ops, re.MULTILINE)
    assert version and int(version[1]) >= 4, (
        "Installed projects need the updated IaC template reference (version 4 or later)"
    )
    assert not re.search(
        r"must not apply iac artifacts unless|or explicitly approved by the coordinator",
        _normalized(iac_ops),
    ), "The IaC template still allows approval to bypass its documented apply procedure"
    assert re.search(r"approval (?:does not|cannot) replace", _normalized(iac_ops)), (
        "IaC risk approval cannot replace required apply facts"
    )
    _assert_terms(
        preflight, ("approved", "hash", "git ref", "target", "rollback", "versioned store", "pinned version"),
        "The DevOps IaC preflight",
    )


def test_validator_failed_check_takes_precedence_over_skipped_check() -> None:
    protocol = _section(_prompt("validator"), "### Execution Protocol")
    verdict = re.search(r"^3\. ([\s\S]+?)(?=^4\. |\Z)", protocol, re.MULTILINE)
    assert verdict, "Validator must have a verdict rule in its execution protocol"

    _assert_terms(
        verdict[0], ("FAIL", "SKIPPED", "blockers", "CLARIFICATION REQUIRED"),
        "The verdict rule for failure with skips and for skips alone",
    )
    assert re.search(
        r"(?:no|never (?:return|yield)) (?:a )?partial pass", _normalized(protocol),
    ), "A skipped required check must never yield a partial PASS"


def test_fixer_deploy_only_findings_escalate_without_test_writer() -> None:
    fixer = _prompt("fixer")
    scope = _section(fixer, "### Scope (Strict)")
    escalation = _section(fixer, "### Stop / Escalation Conditions")

    assert "`code-only`/`deploy-only`/`mixed`" not in scope, (
        "No Test-writer runs in deploy-only"
    )
    assert re.search(r"coordinator.{0,150}deploy-only|deploy-only.{0,150}coordinator", _normalized(fixer)), (
        "Deploy-only findings about the test contract must go to Coordinator"
    )
    _assert_terms(escalation, ("outside your authorized list",), "Fixer's scope escalation")


def test_fixer_handoff_identifies_findings_scope_plan_checks_and_delta() -> None:
    pipeline = _read("docs/llm/pipeline.md")
    handoff = re.search(r"^\| Fixer \| (.+) \|$", pipeline, re.MULTILINE)
    assert handoff, "The Agent handoffs table must include Fixer"

    _assert_terms(
        handoff[1], ("finding IDs", "exact classified paths", "approved plan", "checks", "diff"),
        "The Fixer handoff contract",
    )


def test_reviewer_checks_full_new_deployment_diff_in_any_round() -> None:
    protocol = _read("docs/llm/reviewer/implementation.md")
    procedure = _section(protocol, "## Review procedure")

    _assert_terms(
        procedure, ("new deployment diff", "full attributed delta", "any round"),
        "The Reviewer procedure for newly introduced deployment changes",
    )


def test_planner_output_records_all_architect_escalation_conditions() -> None:
    output = _section(_prompt("planner"), "## Output format")
    escalations = _section(output, "### Escalations")

    _assert_terms(
        escalations, ("all escalation conditions", "ESCALATE TO ARCHITECT"),
        "Planner's Escalations output",
    )
    assert "if a durable cross-boundary decision is needed" not in _normalized(escalations), (
        "The output format must allow Architect escalation on other grounds, including IaC triggers"
    )


def test_validator_receives_pinned_version_for_versioned_iac_artifact() -> None:
    inputs = _section(_prompt("validator"), "### Input")

    _assert_terms(inputs, ("pinned version",), "Validator's IaC candidate artifact input")


def test_validator_reports_pinned_version_for_versioned_iac_artifact() -> None:
    output = _section(_prompt("validator"), "## Output format")

    _assert_terms(output, ("pinned version",), "Validator's IaC artifact report")


def test_iac_chain_checks_pinned_version_for_versioned_artifact() -> None:
    iac = _section(_read("docs/llm/pipeline.md"), "### iac")
    validator_step = re.search(r"^Validator — ([\s\S]+?)(?=^\s*↓|\Z)", iac, re.MULTILINE)
    assert validator_step, "The IaC chain must describe Validator's checks"

    _assert_terms(validator_step[1], ("pinned version",), "The IaC artifact identity check")


def test_validator_handoff_includes_pinned_version_for_versioned_iac_artifact() -> None:
    pipeline = _read("docs/llm/pipeline.md")
    handoff = re.search(r"^\| Validator \| (.+) \|$", pipeline, re.MULTILINE)
    assert handoff, "The Agent handoffs table must include Validator"

    _assert_terms(handoff[1], ("pinned version",), "The Validator handoff contract")
