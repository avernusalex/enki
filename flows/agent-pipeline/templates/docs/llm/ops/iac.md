# Ops Infrastructure-as-Code Template

Template-Version: 4

Define how the `iac` chain runs and how DevOps applies its artifacts.

Before starting the IaC chain, confirm the stack, disposable target and
isolation, allowed commands, state backend and rollback. If required facts
are missing or inconsistent, return `CLARIFICATION REQUIRED`. Planning alone
does not authorize execution. Approval cannot replace these facts or any
preflight requirement. Only DevOps may apply to a real target after all
gates pass and the task explicitly requests it.

This file is normative for `iac-test-writer`, `iac-developer`, and DevOps.
`iac-test-writer` and `iac-developer` are read-only on this file; only Auditor
and the user maintain it.

## IaC stack

```text
Primary IaC tool: unset
Secondary IaC tools: unset
```

Possible values include `none`, `terraform`, `opentofu`, `ansible`, `puppet`,
`chef`, `helm`, `kustomize`, `kubectl`, `pulumi`, `cloudformation`,
`crossplane`, or `mixed`.

## IaC source paths

Repository paths `iac-developer` may edit:

- unset

Repository paths `iac-test-writer` may edit (tests and policies only):

- unset

Operational docs DevOps may update after IaC apply:

- unset

## Disposable Target

`iac-test-writer` and `iac-developer` MUST run converge-idempotence and
state-verification checks against a disposable target — never against shared
dev/staging/prod.

```text
Disposable target type: unset
Disposable target lifecycle: unset
Disposable target budget cap (if cloud-backed): unset
Setup command: unset
Teardown command: unset
```

Possible target types include `none`, `kind`, `k3d`, `minikube`, `molecule-docker`,
`molecule-podman`, `localstack`, `azurite`, `fake-gcs-server`, `ephemeral-cloud-account`,
`vagrant`, or `custom`.

## Allowed `iac-test-writer` commands

Read-only checks may inspect real environments only when explicitly allowed.
Provisioning, converge, second-converge, state-verification and teardown may
mutate only the declared isolated disposable target, using the commands listed
below within its lifecycle and budget caps. Apply or other mutation against
real dev/staging/prod infrastructure, inventory or state is forbidden in tests.

- unset

## Allowed `iac-developer` commands

Convergence against the disposable target only. No apply against real
infrastructure.

- unset

## Allowed DevOps IaC apply commands

DevOps applies IaC artifacts produced by `iac-developer` and approved by
Validator. Include required context, namespace, environment, account, project,
or workspace flags.

- unset

## State backend

```text
Backend type: unset
Backend location: unset
Encryption at rest: unset
Locking mechanism: unset
```

Possible backend types include `local`, `s3+dynamodb`, `gcs`, `azurerm`,
`http`, `consul`, `terraform-cloud`, `pulumi-cloud`, `pulumi-self-managed`, or
`custom`.

## Secret resolution from IaC

```text
Secret store: unset
Reference style: unset
```

Possible reference styles include `vault-path`, `aws-ssm-parameter`,
`aws-secretsmanager-id`, `gcp-secret-manager`, `azure-key-vault`,
`k8s-secret-name`, `sealed-secret`, `sops-file`, or `custom`.

Literal secret values must never appear in IaC source, variables files,
defaults, env, configmaps, helm values, lockfiles, or test fixtures.

## Pinning policy

- Provider pinning style: unset
- Module/role/chart pinning style: unset
- Container image pinning style: unset

Floating references (`latest`, `main`, unconstrained `>=`) are forbidden unless
this file explicitly authorizes them for a named resource.

## Apply procedure

Steps DevOps must follow when applying an IaC artifact handed off by the `iac`
chain:

1. Confirm artifact identity (file path, hash, source git ref).
2. Confirm target environment matches the artifact's intended scope.
3. Confirm blast radius declared by `iac-test-writer`'s plan-as-contract still
   matches the plan to apply.
4. Confirm risk level (production IaC apply ≥ R3; destroy/replace ≥ R4).
5. Confirm rollback path from this file is available.
6. Apply via the allowed command above.
7. Re-plan after apply; assert changed=0 (post-apply idempotence).
8. Re-run state-verification probes from the project-declared IaC test paths in `docs/llm/ownership.toml`.
9. Re-run policy-as-code bundle against the realized state.

If any step fails, do not improvise. Use the rollback path; or stop with
`CLARIFICATION REQUIRED` if no documented rollback fits.

## Rollback path

```text
Primary rollback: unset
Secondary rollback: unset
```

Possible rollback strategies include `re-apply-previous-version`,
`terraform-state-restore-from-backup`, `helm-rollback`, `kubectl-rollout-undo`,
`pulumi-stack-rollback`, `manual-runbook`, or `custom`.

## Preflight requirements

Required checks before any DevOps IaC apply:

- Verify the artifact path, hash, source git ref and target against the
  Validator-approved identity. For a versioned store such as Vault, verify
  the pinned version too. A floating reference is insufficient. Revalidate
  any changed identity before apply. Never report plan contents or secrets.
- The documented apply command is authorized for this exact target.
- Target environment matches the artifact's intended scope.
- Blast radius matches the plan-as-contract test that approved this artifact.
- Risk level approved per `R3/R4` rules.
- Rollback path identified and available.

## Apply rules

- Use the documented mechanism with the required risk approval for this task.
- Do not re-plan and apply a fresh plan instead of the artifact handed off; the
  applied plan must be the one Validator approved.
- Do not mutate IaC source files during apply — that is `iac-developer`'s
  domain. If apply reveals a defect, stop and route back through the IaC chain.
- Do not perform `terraform destroy`, `pulumi destroy`, `helm uninstall`, or
  any destroy/purge action without explicit R4 approval for the exact target.
- Do not skip the post-apply idempotence + state-verification + policy probes
  declared above when this file requires them.

## Audit questions

- Which IaC tool(s) does the project actually use, and which directories are
  authoritative?
- What disposable target is available locally and in CI for converge and
  state-verification tests?
- Which remote backend stores IaC state, with what encryption and locking?
- Which commands are safe for `iac-test-writer` (read-only and disposable
  only) and `iac-developer` (disposable converge only)?
- Which command does DevOps run to apply an IaC artifact, and what flags are
  required?
- What is the documented rollback path for each kind of IaC change?
- Which actions require explicit human approval at R3 or R4?
- How are secrets resolved from IaC, and where are they stored?
