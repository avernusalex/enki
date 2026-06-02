# Ops Verification Template

Template-Version: 1

Define the checks required after build, deploy, or runtime changes.

Until this file is filled, DevOps must not claim operational success from
generic checks. Coordinator may provide explicit one-off verification commands
for the current task.

## Required checks

| Change type | Required verification | Pass condition |
|-------------|-----------------------|----------------|
| unset | unset | unset |

## Standard report evidence

Evidence DevOps should report when the corresponding check is defined:

- Build artifact identity, if a build happened.
- Deployment target environment.
- Runtime health/status.
- Bounded logs or events, if applicable.
- User-facing health check, if applicable.
- Any skipped check with the reason it was skipped.

## Pass/fail rule

If a required verification check is missing, inconclusive, or failing, DevOps
returns `Ready for validate: NO` and explains the blocker.

## Audit questions

- Which checks prove a build succeeded?
- Which checks prove a deploy reached the target environment?
- Which checks prove users can reach the service?
- Which logs/events should be sampled?
- What is the pass condition for each check?
- Which checks are required before handing off to Validator?
