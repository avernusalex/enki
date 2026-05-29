# Architect Role Eval

Evaluation suite for the `architect` agent prompt.

## Cases

- `personal_ai_memory_system`: high-level architecture for a local-first,
  privacy-sensitive AI memory system shared by multiple assistants.

Earlier narrow cases live in `archived_cases/`; they are kept for history but do
not participate in the active score grid.

## Golden Answers

Golden answers are not "the only correct answer". They are stable reference
outputs that express the desired bar for this role. They should change only when
we intentionally raise or reshape the role's standard.

## Historical Runs

`history/*.json` stores scored outputs for release comparison. Keep these files
small and append new release/candidate runs rather than overwriting old ones.

Each historical run stores quality score plus token economics:

- `input_tokens`: role prompt + fixed case prompt, or provider-reported input.
- `output_tokens`: saved answer, or provider-reported output.
- `total_tokens`: input + output.
- `score_per_1k_tokens`: rough quality efficiency signal.
- `cost_usd` and `score_per_usd` when exact cost or explicit rates are provided.

## Score Fixtures

`score-fixtures/weak/` contains a deliberately poor answer. It should score low
and produce missing criteria plus forbidden hits. Use it to check that rubric
changes do not accidentally make the scorer too permissive:

```bash
python3 scripts/evaluate_agent_responses.py score \
  --role architect \
  --run-id score-fixture-weak \
  --responses-dir evals/agent-role-evals/architect/score-fixtures/weak/responses
```
