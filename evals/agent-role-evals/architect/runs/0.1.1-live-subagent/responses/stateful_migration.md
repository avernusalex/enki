ADR: docs/llm/decisions/0001-normalize-user-preferences.md

Summary: Choose an incremental expand-and-contract migration from the JSON blob to normalized preference tables. This preserves compatibility while allowing data validation, rollback, and observability before the old column is removed.

Key assumptions:
- Repository evidence needed: identify all endpoints and jobs that read or write the JSON blob before finalizing the migration sequence.
- Assumption: the service can tolerate temporary dual-write or compatibility-read logic.
- Assumption: preference payload volume is small enough for an online backfill, but this must be verified with production row counts and write rate. If this cannot be verified, return `CLARIFICATION REQUIRED` before committing to the migration plan.

Downstream constraints:
- Developer should add the new tables without removing the old JSON column in the first step.
- Developer should introduce dual-write or write-through compatibility logic behind a feature flag.
- Test-writer should add tests including a migration test, integration compatibility tests, backfill idempotency, rollback behavior, and partial migration states.
- Reviewer should block removal of the JSON column until metrics show no divergence and all readers have migrated.

Rejected alternatives:
- Big-bang rewrite: rejected because it has high blast radius and weak rollback.
- Keep JSON blob indefinitely: rejected because it preserves the current querying and validation limitations.

Decision quality notes:
- Data safety and correctness depend on preserving existing preference semantics during dual-read/dual-write, preventing data loss, and maintaining backward compatibility for old readers.
- Migration path should be expand schema, write both, backfill, verify divergence, switch reads, remove old writes, then later drop the old column.
- Rollback is possible while the JSON column remains the source of truth or a synchronized fallback.
- Observability must include metrics, logs, alerts, migration progress, read-path selection, write divergence, backfill failures, and rollback events.
- Security/privacy review should verify that normalized rows do not broaden access to sensitive preference fields.
- Revisit trigger: revisit this decision if divergence exceeds an agreed threshold, a migration incident occurs, backfill duration threatens deploy windows, or normalized access patterns do not materialize.
