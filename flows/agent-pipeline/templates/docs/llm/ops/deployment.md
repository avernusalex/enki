# Ops Deployment Template

Template-Version: 1

Define how infrastructure and application changes are applied.

Until this file is filled, DevOps must not apply deployment changes unless the
Coordinator gives an explicit command, target environment, and approval for the
current task.

## Deployment mechanism

```text
Deployment mechanism: unset
```

Possible values include `ci-only`, `kubectl`, `helm`, `kustomize`,
`docker compose`, `terraform`, `systemd`, `serverless`, `static-hosting`,
`manual`, or `custom`.

## Deployment paths

Repository paths DevOps may edit for deployment/runtime/build configuration:

- unset

Operational docs DevOps may update after changes:

- unset

## Allowed deploy commands

Include required context, namespace, environment, account, project, host, or
profile flags.

- unset

## Preflight requirements

Required checks before applying changes:

- unset

## Apply rules

- Apply only by the mechanism documented here or explicitly approved by the
  Coordinator.
- Do not assume Kubernetes, Docker, Terraform, a cloud provider, hostnames,
  ports, service names, or config paths from conventions.
- Do not perform actions with expected downtime unless the plan or user request
  explicitly allows downtime.
- Do not run destructive commands unless the exact object, scope, and recovery
  path are documented and approved.

## Audit questions

- What deployment mechanism does the project actually use?
- Which files represent deployment state?
- Which commands are safe for dry-run, diff, plan, or preview?
- Which command applies changes, and what flags are required?
- Are deploys performed locally, by CI, or by an external platform?
- Which actions require explicit human approval?
