# Enki Role Evals

Development-only evaluation data for Enki agent roles.

This directory is intentionally **not** part of `flows/*/templates`, so it is
not installed into target repositories by `enki install` or `enki update`.

## Goals

- Compare role prompt versions across releases.
- Keep stable benchmark scenarios and golden answers in git history.
- Score candidate agent outputs against explicit rubrics.
- Preserve historical results under `evals/**/history/`.

## Workflow

1. Pick a role and case, for example:

   ```bash
   python3 scripts/evaluate_agent_responses.py list
   ```

2. Run the role manually or with your agent runner using the case prompt.
3. Save the answer as:

   ```text
   evals/agent-role-evals/<role>/runs/<run-id>/responses/<case-id>.md
   ```

4. Score that run:

   ```bash
   python3 scripts/evaluate_agent_responses.py score \
     --role architect \
     --run-id 0.1.1-candidate \
     --responses-dir evals/agent-role-evals/architect/runs/0.1.1-candidate/responses \
     --out evals/agent-role-evals/architect/history/0.1.1-candidate.json
   ```

5. Compare two historical runs:

   ```bash
   python3 scripts/evaluate_agent_responses.py compare \
     evals/agent-role-evals/architect/history/0.1.1-golden.json \
     evals/agent-role-evals/architect/history/0.1.2-candidate.json
   ```

The scorer is deterministic and intentionally simple. It does not replace human
review or LLM-as-judge; it provides a stable regression signal that explains
which expected criteria were present or missing.

The active Architect eval currently uses one broad architecture prompt:
`personal_ai_memory_system`. Narrow older prompts are archived so release scores
focus on a realistic system-design task.

## Token and Cost Accounting

`score` also records token economics for each case and for the whole run.

By default, tokens are estimated deterministically from:

- the role prompt (`flows/agent-pipeline/templates/.codex/agents/<role>.toml`);
- the fixed case prompt (`cases/*.json`);
- the saved response (`responses/<case-id>.md`).

The default estimator is `ceil(chars / 4)`. It is intentionally simple and
stable for release-to-release comparisons. It is not a provider billing source
of truth.

For exact accounting, save a sidecar file next to a response:

```text
responses/<case-id>.usage.json
```

Example:

```json
{
  "source": "provider_usage",
  "input_tokens": 5000,
  "output_tokens": 900,
  "total_tokens": 5900,
  "cost_usd": 0.04
}
```

If you do not have exact cost from the provider, pass rates explicitly:

```bash
python3 scripts/evaluate_agent_responses.py score \
  --role architect \
  --run-id 0.1.1-candidate \
  --responses-dir evals/agent-role-evals/architect/runs/0.1.1-candidate/responses \
  --input-cost-per-1m 0 \
  --output-cost-per-1m 0
```

Do not hardcode live provider prices into eval cases. Prices change; historical
runs should store either exact provider usage/cost or the explicit rates used
for that run.

## Reviewer handoff

The [Reviewer handoff comparison](reviewer-handoff/README.md) measures paired
read-only Codex calls with identical fixtures and different context delivery.
