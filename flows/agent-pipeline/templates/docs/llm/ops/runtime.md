# Ops Runtime Template

Template-Version: 1

Define how to inspect runtime health and diagnose operational changes.

Until this file is filled, DevOps must not assume how to check runtime state.
Coordinator may still provide explicit one-off read-only commands for the
current task.

## Runtime surfaces

| Surface | Tool | Environment | Read command | Notes |
|---------|------|-------------|--------------|-------|
| unset | unset | unset | unset | unset |

## Health checks

Required health checks:

- unset

## Logs

Allowed log commands and limits:

- unset

Rules:

- Prefer bounded log reads, such as recent lines or a narrow time window.
- Do not print secrets, tokens, credentials, or private user data in reports.
- If logs expose sensitive data, stop and report the redaction issue.

## Metrics and dashboards

| Purpose | Location | Notes |
|---------|----------|-------|
| unset | unset | unset |

## Runtime changes

Runtime mutation commands allowed outside the deploy mechanism:

- unset

## Audit questions

- How do operators check whether the service is healthy?
- Where are logs, events, metrics, and dashboards?
- Which commands are safe read-only diagnostics?
- What log bounds should agents use?
- Are any runtime mutation commands allowed outside deployment?
