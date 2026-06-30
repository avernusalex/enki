# Ops Rules Template

Template-Version: 1

This directory is an empty template for project-specific infrastructure, build,
deployment, runtime, secret, rollback, and verification rules.

Enki installs these files without knowing the target repository's real
operations. The Coordinator fills them after auditing the repository and asking
the user concrete questions.

## Template rules

- `unset`, empty tables, and examples are not permissions.
- Template files have a `Template-Version`, but no status field. Do not encode
  whether a user has filled the file; local project content is authoritative.
- Examples show possible values only; they do not authorize commands, paths,
  services, registries, environments, or providers.
- If a required fact is still `unset`, unknown, or contradictory, agents must
  return `CLARIFICATION REQUIRED` instead of guessing.
- Once filled, these files are normative for agent work in this repository.
- Update these files when the repository's build, deployment, runtime, or
  operational process changes.

## Audit workflow

1. Inspect repository files for existing build, deploy, runtime, and CI signals.
2. Identify missing operational facts.
3. Ask the user only the questions needed to close those gaps.
4. Replace `unset` values with verified facts.
5. Keep unknowns as `unset` and record the blocking question.

## Infrastructure type

```text
Infrastructure type: unset
```

Possible values include `none`, `docker-compose`, `kubernetes`, `helm`,
`terraform`, `systemd`, `serverless`, `static-hosting`, `ci-only`, `custom`, or
`mixed`.

## Read order

DevOps must read these files before build, deploy, runtime, or operational
changes:

1. `README.md`
2. `environments.md`
3. `builds.md`
4. `deployment.md`
5. `runtime.md`
6. `secrets.md`
7. `rollback.md`
8. `verification.md`
9. `iac.md` — only when the project ships IaC (terraform/ansible/puppet/helm/k8s/pulumi/cloudformation). Defines disposable-target story for the `iac` chain and apply procedure for IaC artifacts.

## Project-specific docs

| Purpose | Path or URL | Notes |
|---------|-------------|-------|
| Runtime inventory | unset | unset |
| Deployment runbook | unset | unset |
| Incident/runbook docs | unset | unset |
| CI/build docs | unset | unset |

## Open questions

- unset
