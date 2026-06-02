# Ops Environments Template

Template-Version: 1

Describe every environment an agent may inspect or change.

Until this file is filled, DevOps must not infer environments from branch names,
hostnames, namespaces, accounts, clusters, regions, or common conventions.

## Environments

| Name | Type | Account/Project | Region/Host/Cluster | Namespace/Scope | Mutations allowed |
|------|------|-----------------|---------------------|-----------------|-------------------|
| unset | unset | unset | unset | unset | no |

## Required selection

- DevOps must know the target environment before changing files or runtime.
- Production-like environments require explicit Coordinator confirmation unless
  the milestone or user request names the environment directly.
- If context, namespace, host, account, region, project, or environment is
  unclear, return `CLARIFICATION REQUIRED`.

## Read-only discovery

Allowed discovery commands and required flags:

- unset

## Mutation boundaries

Allowed mutation commands and required flags:

- unset

## Audit questions

- What environments exist?
- Which one is default for development, staging, and production?
- Which accounts, projects, clusters, hosts, regions, or namespaces map to each?
- Which environments may an agent inspect?
- Which environments may an agent mutate, and with what approval?
