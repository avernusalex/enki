ADR: docs/llm/decisions/0002-normalize-user-preferences-incrementally.md

Summary: Decision: choose an incremental expand-migrate-contract migration: add normalized tables, dual-write JSON and relational rows, backfill idempotently, compare reads for divergence, cut reads over behind a flag, then remove JSON dependence only after rollback confidence. Do not choose a big-bang rewrite.

Key assumptions:
- Repository evidence: not provided in this eval case; verify current schema, endpoints, migration tooling, and write paths before implementation.
- Assumption: the service can support dual-write or an equivalent compatibility layer; if not, CLARIFICATION REQUIRED before Developer starts.
- Missing facts to verify: database engine, row count, write volume, lock behavior, endpoint inventory, rollback window, and acceptable divergence threshold.

Decision quality bar:
- Correctness/data safety: preserve backward compatibility; prevent data loss by keeping the JSON blob as rollback source until normalized reads are proven.
- Blast radius: high because several endpoints read preferences and production data is stateful.
- Reversibility: good during dual-write/read-shadow phases; poor after dropping the old column, so delay that step.
- Migration path: incremental with schema expand, backfill, validation, read cutover, contract cleanup.
- Observability: require metrics, logs, alerts, and reconciliation reports for backfill failures, dual-write errors, read divergence, and rollback events.
- Testing: migration tests, integration tests for old/new readers, dual-write failure tests, idempotent backfill tests, rollback tests, and compatibility tests for existing endpoints.

Downstream constraints:
- Coordinator: collect missing operational facts before execution and keep the ADR/milestone spec normative.
- Planner: sequence work as expand -> dual-write -> backfill -> shadow compare -> read cutover -> cleanup.
- Developer: do not drop the JSON column or remove old read paths until validation thresholds pass.
- Test-writer: write failing tests for migration correctness, backward compatibility, divergence handling, and rollback.
- Reviewer: verify data safety, observability, and that cleanup is gated.
- Revisit trigger: revisit if divergence exceeds the agreed threshold, backfill causes incidents, rollback fails in staging, or endpoint behavior differs between JSON and normalized reads.
