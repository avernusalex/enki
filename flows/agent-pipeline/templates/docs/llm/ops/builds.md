# Ops Builds Template

Template-Version: 1

Define how deployable artifacts are built, identified, verified, and published.

Until this file is filled, DevOps must not build or push artifacts unless the
Coordinator gives an explicit command, target, and approval for the current
task.

## Build system

```text
Build system: unset
```

Possible values include `ci-only`, `docker`, `buildx`, `buildkit`, `nix`,
`bazel`, `make`, `npm`, `python-package`, `static-site`, `none`, or `custom`.

## Repository signals found during audit

| Signal | Path | Meaning |
|--------|------|---------|
| unset | unset | unset |

## Allowed build commands

Only commands listed here are allowed as routine build commands.

- unset

## Forbidden build actions

- Do not build locally if this project requires CI or a remote builder.
- Do not push to a registry, package index, bucket, or release store unless the
  target and auth source are documented below or explicitly approved.
- Do not use mutable artifact identifiers such as `latest` unless explicitly
  allowed below.
- Do not embed secrets in artifacts, image layers, logs, or build args.

## Artifact identity

Accepted artifact identifiers:

- unset

Mutable identifiers allowed:

- unset

## Registries and release stores

| Purpose | Location | Auth source | Push allowed | Notes |
|---------|----------|-------------|--------------|-------|
| unset | unset | unset | no | unset |

## Build verification

Required checks after a build:

- unset

## Audit questions

- Is this project built locally, in CI, by a remote builder, or not at all?
- Which command creates the deployable artifact?
- What artifact identifier is required for releases or deploys?
- Where are artifacts published, and who/what may push them?
- Which credentials are required, and where are they managed?
- Which checks prove the artifact is usable?
