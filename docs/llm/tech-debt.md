# Technical Debt

Long-lived known limitations and intentionally deferred work.

## Active

### TD-001 — `mode <preset>` syntax reserved, semantics not implemented

- Introduced: 2026-06-30, milestone 01 (rename commands and reserve `mode`
  syntax), version 0.1.10.
- Owner/context: the Enki command grammar now accepts
  `enki <command> [mode <preset>] <prompt>` with the preset whitelist
  `{default, cost-efficient, quality, fast}`. Only `default` has implemented
  semantics; the other three names parse successfully but produce a hard
  error `preset '<name>' reserved, not yet implemented`.
- Impact: users cannot yet tune model tiers, role-level policy,
  Reviewer-loop bounds, or Architect invocation via a single preset
  argument. Behavior is the current per-role configuration regardless of
  invocation.
- Exit criteria: introduce `docs/llm/models.md` (five-tier mapping:
  `top / xhigh / high / mid / cheap` × tool → model), refactor the 39
  agent files to reference tiers, extend `scripts/check_agent_parity.py`
  and the sync tooling to resolve tiers, and assign calibrated semantics
  (model tier per role group, junior policy, Reviewer-loop bounds,
  Architect invocation) to each non-default preset based on observed
  behavior on the current default chain.

Use this format when adding debt:

```markdown
### TD-001 — Short title

- Introduced: YYYY-MM-DD, milestone/link
- Owner/context: why this exists
- Impact: what can go wrong or what remains limited
- Exit criteria: what must happen to close it
```

## History

Closed entries move here with the closing date and milestone/link.
