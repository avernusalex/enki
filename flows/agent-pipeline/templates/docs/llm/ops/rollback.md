# Ops Rollback Template

Template-Version: 1

Define allowed rollback and recovery actions.

Until this file is filled, DevOps must not perform rollback actions unless the
Coordinator gives explicit approval and the exact command/scope for the current
task.

## Rollback strategy

```text
Rollback strategy: unset
```

Possible values include previous deployment revision, immutable artifact
redeploy, git revert through CI, database restore, feature flag disable, manual
operator action, or custom.

## Allowed rollback commands

- unset

## Approval requirements

- unset

## Stateful/high-risk changes

Rollback requirements for storage, databases, migrations, DNS, TLS, auth,
secret rotation, and stateful workloads:

- unset

## Failure handling

- If rollout or health verification fails, collect bounded status, events, logs,
  and changed artifact identifiers.
- Do not improvise a rollback path that is not documented here or approved by
  the Coordinator.
- Report the current state and the safest documented next action.

## Audit questions

- What rollback mechanism exists for each deployment type?
- Which rollback actions are safe for agents?
- Which rollback actions require human approval?
- What stateful changes need special recovery plans?
- How should agents report failed verification when rollback is not allowed?
