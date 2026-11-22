## Output to Coordinator

```
## Review

### Verdict
APPROVE | NEEDS_FIXES

### Chain
code-only | deploy-only | iac | fix | code

### Findings

**S1 (blocker):** `path/to/file:42` — problem. Required change: ...
**S2 (major):** `path/to/file:88` — problem. Required change: ...
**S3 (minor):** ...

### Quality Bar
- Correctness: OK
- Scope fidelity: OK
- Test adequacy: OK
- Fit: OK
- Minimality: OK
- Error handling: OK / N/A (<reason>)
- Concurrency / resource safety: OK / N/A (<reason>)
- Security: OK / N/A (<reason>)
- Observability: OK / N/A (<reason>)
- Open-source / reuse: OK
- No throwaway: OK
- Boundaries: OK
- Style discipline: OK
- Agent-definition parity: OK / N/A (no agent files in diff)

### Round
1 | 2 | 3

### Not duplicated with Validator
Verification responsibilities follow `Do not duplicate Validator`.
```

For a DevOps diff, replace the `### Quality Bar` block with the DevOps criteria instead:

```
### Quality Bar (DevOps)
- Declarative & idempotent: OK / N/A (<reason>)
- Artifact identity: OK / N/A (<reason>)
- Blast radius & rollback: OK / N/A (<reason>)
- Secrets hygiene: OK / N/A (<reason>)
- Ops-rule fidelity: OK / N/A (<reason>)
- Preflight & verification: OK / N/A (<reason>)
```
