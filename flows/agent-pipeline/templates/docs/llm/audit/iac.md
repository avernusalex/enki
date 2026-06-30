# Infrastructure-as-Code Audit Template

Template-Version: 1

This file summarizes the project's infrastructure-as-code surface. Normative
IaC rules (allowed apply commands, disposable-target story, R-gate for apply)
belong in `docs/llm/ops/iac.md`. This file is read-only summary evidence.

Auditor records what exists. Examples and `unset` values are not facts.

## IaC stack

- Primary IaC tools used in this repo: unset
- IaC source directories present: unset
- IaC sources absent that the project claims to use: unset

Possible IaC tool values include `none`, `terraform`, `opentofu`, `ansible`,
`puppet`, `chef`, `helm`, `kustomize`, `kubectl`, `pulumi`, `cloudformation`,
`crossplane`, or `mixed`.

## Modules / roles / charts / manifests

- Inventory of managed IaC units (module name, path, purpose): unset
- Community modules/roles/charts in use, with pinned versions: unset
- Internal-only IaC units (no community equivalent considered): unset

## Providers and backends

- Cloud / on-prem providers configured: unset
- Provider versions and pinning style: unset
- Remote state backend (terraform/pulumi/cloudformation): unset
- Backend encryption: unset
- Backend locking mechanism: unset
- Local state files found in the repo (a smell if a remote backend is declared): unset

## Secret references in IaC

- Secret store referenced from IaC: unset
- Reference style (vault path, SSM parameter, secret manager id, sealed-secret, sops, k8s Secret): unset
- Literal secrets found in IaC source (must be zero — record finding and route to `risks.md` if any): unset

## IaC test infrastructure

- IaC test directories present (`tests/iac/**`, `policies/**`, kitchen suites, molecule scenarios, inspec profiles): unset
- Test frameworks used (terratest, kitchen-terraform, molecule, inspec, testinfra, goss, conftest, OPA, checkov, tfsec, tflint, ansible-lint, kube-linter, kubesec): unset
- Disposable-target story available locally (kind, k3d, minikube, localstack, azurite, fake-gcs-server, molecule docker/podman, ephemeral cloud account): unset
- Idempotence check evidence (second-converge runs documented or in CI): unset
- Policy-as-code bundles present and their scope: unset

## CI integration

- Where IaC tests run in CI: unset
- Which IaC artifacts CI produces for DevOps to apply (`terraform plan -out`, helm chart, kubectl diff, change-set): unset
- Whether CI applies IaC autonomously or hands off to DevOps: unset

## IaC drift

- Repo evidence of out-of-band changes (state-vs-repo mismatch noted in docs or commit history): unset
- Manual operations performed against managed resources (one-off `kubectl edit`, console clicks): unset
- IaC paths managed declaratively but routinely overridden: unset

## Operational drift

- Repo evidence that conflicts with `docs/llm/ops/iac.md`: unset
- Missing IaC rules (apply procedure, rollback path, disposable-target spec): unset
- IaC facts that need user confirmation: unset

## Audit questions

- Which IaC tool(s) are authoritative for this project?
- Which directories contain IaC source code and which contain IaC tests?
- What disposable target does `iac-test-writer` use for converge-idempotence and state-verification?
- Which remote backend stores terraform/pulumi/cloudformation state, with what encryption and locking?
- Which community modules/roles/charts are in use, at which pinned versions?
- How are secrets referenced from IaC, and which secret store resolves them?
- Where does CI run IaC tests, and what artifact does it hand to DevOps for apply?
- Are there known cases of out-of-band drift, and how were they reconciled?
