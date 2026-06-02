# Ops Secrets Template

Template-Version: 1

Define how secrets and sensitive operational data are handled.

Until this file is filled, DevOps must not read, print, create, rotate, or
provision secret values unless the Coordinator gives explicit instructions for
the current task.

## Secret sources

| Name | System | Scope | Agent may read value | Notes |
|------|--------|-------|----------------------|-------|
| unset | unset | unset | no | unset |

## Rules

- Do not write raw secret values to git.
- Do not paste raw secret values into reports, logs, tickets, PR comments, or
  generated docs.
- Prefer references such as secret name/key, external secret identifier, sealed
  secret, or documented secret manager path.
- If a change requires a new secret value and the approved provisioning process
  is not documented, return `CLARIFICATION REQUIRED`.
- If a command would reveal secret values, use a safer metadata-only command or
  stop and ask for guidance.

## Approved secret provisioning

- unset

## Audit questions

- Where are secrets stored?
- Which secret references appear in deployment/runtime config?
- May agents inspect secret metadata?
- Are agents ever allowed to read secret values?
- How are new secrets provisioned or rotated?
- Which commands are known to leak secret values and must be avoided?
