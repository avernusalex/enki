# Reviewer handoff comparison

Three intentionally small, synthetic cases modeled on Enki development cover a
local task ID fix, a CLI/library contract spanning two files, and round two
after a partial correction. Each case has a frozen contract, plan, diff, source
and a passing targeted test with a deliberately incomplete coverage surface.
The expected verdicts and findings are in [rubric.json](rubric.json).

Run both variants from the Enki checkout with Python 3.11+ and a signed-in Codex
CLI with access to the model pinned in the Reviewer adapter:

```bash
python3 -B evals/reviewer-handoff/run.py baseline /tmp/enki-review-before
python3 -B evals/reviewer-handoff/run.py compact /tmp/enki-review-after
```

The baseline puts the plan, contract and diff in the call. The compact handoff
includes acceptance criteria and evidence references, with the previous round's
finding IDs and author response available in a local file. Each trial starts a
fresh read-only CLI session in a disposable copy of the same fixture. Both use
the same Reviewer instructions and model settings. The fixtures omit real
boundary audits to isolate context delivery. The runner records native Codex
usage and wall time for the full invocation, including file reads, and saves
the final review transcript. Score verdicts and findings manually against the
rubric. A passing targeted test is evidence, not the expected review verdict.

This measures the **Reviewer invocation** including its tools. It leaves out
Coordinator preparation, author calls and installed-project guard overhead.
Run several pairs in both orders before making a general claim about latency or
cache behavior.
