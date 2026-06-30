# Repository Audit Template

Template-Version: 4

This directory stores repository audit evidence used by LLM agents.

Auditor fills these files from repository evidence and explicit user answers.
Examples and `unset` values are not facts.

## Evidence routing

Auditor must use this table before writing evidence. Do not choose destination
paths from memory or convention.

| Evidence type | Target file | Notes |
|---------------|-------------|-------|
| Audit overview and confidence | `README.md` | Keep concise summary only. |
| Product purpose, primary users, domain concepts, user/API workflows | `product.md` | Capture user answers and repo evidence about what the product is for. |
| Repository layout, languages, frameworks, package/build systems, generated/vendor files | `codebase.md` | Describe what exists and where; avoid architecture detail. |
| Architecture, module boundaries, entry points, APIs/contracts, data flows, persistence, integrations | `architecture.md` | Store architectural evidence here. |
| Code health, complexity hotspots, duplication, coupling, dead paths, testability | `code-health.md` | Link to source paths and distinguish facts from judgments. |
| Tests, validation, lint/typecheck/static analysis, coverage gaps, flaky/slow tests | `quality.md` | Record commands only when verified by repo evidence or user answer. |
| Dependencies, lockfiles, package managers, external services, version pinning, supply-chain risks | `dependencies.md` | Do not invent update policy or service ownership. |
| Security/privacy surfaces, auth/authz, data exposure, injection risk, sensitive logs, sandboxing | `security.md` | Never record raw secret values. |
| Build/release/CI/deploy/runtime/observability summary and drift | `operations.md` | Summarize evidence; normative rules belong in `../ops/**`. |
| Infrastructure-as-code stack, modules/roles/charts, providers, state backends, disposable-target setup, IaC test infrastructure | `iac.md` | Record what IaC tools exist and how `tests/iac/**` runs; normative IaC rules belong in `../ops/iac.md`. |
| Operational rules for builds, deploys, environments, runtime, rollback, secrets, verification, IaC apply | `../ops/README.md` and related `../ops/*.md` (including `../ops/iac.md`) | Use the ops template structure to select the exact file. |
| Documentation/state drift, missing or stale docs, relevant decisions/milestones | `documentation.md` | Track doc-code mismatch and state drift. |
| Architecture/code/ops/security/docs risks, operational risk, recommended follow-ups | `risks.md` | Sync real limitations or workarounds to `../tech-debt.md` when applicable. |
| Missing context and user answers | `questions.md` | Keep questions targeted and mark answered items. |

## Read order

1. `README.md`
2. `product.md`
3. `codebase.md`
4. `architecture.md`
5. `code-health.md`
6. `quality.md`
7. `dependencies.md`
8. `security.md`
9. `operations.md`
10. `iac.md`
11. `documentation.md`
12. `risks.md`
13. `questions.md`
14. `../ops/README.md` and related ops files

## Audit overview

| Field | Value |
|-------|-------|
| Last audit date | unset |
| Audited by | unset |
| Repository purpose | unset |
| Primary users/workflows | unset |
| Main languages/frameworks | unset |
| Main architecture style | unset |
| Confidence | unset |

## Audit scope

- Codebase: unset
- Architecture: unset
- Tests/quality: unset
- Dependencies/supply chain: unset
- Build/release/CI: unset
- Deployment/runtime/ops: unset
- Infrastructure-as-code: unset
- Security/privacy/secrets: unset
- Documentation/state: unset

## Open questions

- unset
