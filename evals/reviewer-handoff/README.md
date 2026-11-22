# Reviewer handoff comparison

Seven synthetic cases cover a local task ID fix, a CLI/library contract,
round two after a partial correction, a clean change, a standalone review
with an unavailable module, an unpinned deployment artifact and a test that
contradicts the acceptance contract. See [rubric.json](rubric.json) for
expected findings, verdicts and coverage.

The [external suite](external/README.md) adds 40 pinned cases from four
public benchmarks for an original/current high/current medium comparison.

Run the paired comparisons with an eligible signed-in Codex CLI:

```bash
python3 -B evals/reviewer-handoff/run.py compare /tmp/enki-review-compare --repeats 2 --jobs 7
python3 -B evals/reviewer-handoff/run.py compare-native /tmp/enki-review-native --repeats 1 --jobs 7
python3 -B evals/reviewer-handoff/run.py compare-report /tmp/enki-review-report --repeats 2 --jobs 7
```

`compare` uses three variants: the original 0.1.19 embedded prompt with
references, the current split prompt with the same references, and the split
prompt with a hybrid handoff. The hybrid handoff includes the full diff,
contract, plan and prior finding evidence for diffs up to 6,000 bytes.
Larger diffs use the reference handoff. Project review keeps the project
handoff for every variant. Each fixture receives every variant in every
repeat, with their order rotated across fixtures and repeats.

`compare-native` holds the hybrid handoff fixed and compares the combined
stdin prompt against passing the stable portion through Codex's
`developer_instructions` configuration. This tests instruction placement.
The runner uses ordinary CLI telemetry and does not set API cache breakpoints.

`compare-report` fixes the short-diff handoff and the Reviewer model, then
compares the full implementation report at high effort, the concise
implementation report at high effort, and the concise report at medium effort.
The project fixture uses its standalone format in every arm. The historical
handoff and placement comparisons use [the full output format](protocols/full-output.md).
To replay the first concise-report candidate, pass
`--report-output evals/reviewer-handoff/protocols/summary-output.md`.

Use new or empty output directories. Every result is recorded in
`comparison.jsonl` alongside per-repeat and per-variant transcripts.
Rate each transcript against the rubric before comparing cost and time.

The original single-variant commands remain available:

```bash
python3 -B evals/reviewer-handoff/run.py baseline /tmp/enki-review-inline --full-report --effort high
python3 -B evals/reviewer-handoff/run.py compact /tmp/enki-review-references --full-report --effort high
```

The baseline puts the plan, contract and diff in the call. The compact handoff
includes acceptance criteria and evidence references, with the previous round's
finding IDs and author response available in a local file. Each trial starts a
fresh read-only CLI session in a disposable copy of the same fixture. Both use
the same Reviewer instructions and model settings. The fixtures omit real
boundary audits to isolate context delivery. The runner records native Codex
usage and wall time for the full invocation, including file reads, and saves
the final review transcript. Score verdicts and findings manually against the
rubric. The project fixture uses the same handoff in both variants.

To compare the embedded Reviewer prompt from 0.1.19 with the split prompt,
hold the handoff variant, model and effort fixed:

```bash
git show 3d679b1:flows/agent-pipeline/templates/.codex/agents/reviewer.toml > /tmp/enki-reviewer-019.toml
python3 -B evals/reviewer-handoff/run.py compact /tmp/enki-review-019 --role-file /tmp/enki-reviewer-019.toml --embedded-protocol
python3 -B evals/reviewer-handoff/run.py compact /tmp/enki-review-020 --full-report --effort high
```

By default the runner includes the single protocol for each fixture. Compare
verdicts, confirmed findings, unsupported findings, submitted prompt bytes,
native usage and elapsed time.

This measures the **Reviewer invocation** including its tools. It leaves out
Coordinator preparation, author calls and installed-project guard overhead.
Run several pairs in both orders before making a general claim about latency or
cache behavior.
