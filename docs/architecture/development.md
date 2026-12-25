# Enki development and experiment rules

All three rules apply to changes to Enki itself, including prototypes, prompts,
schemas, CLI tools and evaluation designs. Preserve them in design and review.

1. **Language agnostic.** Express core decisions in terms of project contracts,
   declared checks, semantic ownership and evidence. Keep language, framework,
   test runner and file naming conventions in project inputs or adapters.
2. **Environment agnostic.** Let the project or host supply paths, commands,
   targets, permissions and available capabilities. Keep OS, infrastructure,
   CI, storage and vendor assumptions out of shared policy. Report missing
   evidence explicitly. Never infer success from an unavailable check.
3. **Runtime agnostic.** Enki defines orchestration through roles, transitions,
   authority and evidence. The host owns agent creation, sessions, model
   execution, scheduling, retries and waits. Local helpers may process inputs
   and exit. Core workflows must work without a separate agent launcher, daemon,
   model API or queue service. Keep optional integrations behind adapters.

For each change, identify the portable decision and the inputs supplied by its
adapters. Review whether replacing the language, environment or host changes
that decision when the facts are identical. Record limitations and follow the
[experiment checks](../../evals/README.md#portability-checks) before recommending
adoption. A successful single-stack benchmark alone cannot establish portability.
