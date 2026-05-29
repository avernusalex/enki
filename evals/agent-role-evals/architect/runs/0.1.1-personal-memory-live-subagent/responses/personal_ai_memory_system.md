ADR: docs/llm/decisions/0001-personal-ai-memory-architecture.md

Summary: Decision: use a local-first personal memory service with a small memory API boundary, SQLite or equivalent embedded structured metadata store as source of truth, a derived local vector index for semantic recall, and an explicit opt-in sync layer for cloud replication. This satisfies offline/private recall while keeping the MVP maintainable by one developer and avoiding a full distributed database.

Key assumptions:
- Repository evidence: only the eval requirements are available; there is no existing memory-system code or prior ADR to fit.
- Assumption: a single-user, multi-tool local-first store is enough for the initial version.
- Assumption: p95 under 300ms local recall is achievable with local metadata filters plus a local vector index, but this must be verified with representative memory volume and embedding/index sizes.
- Assumption: cloud sync is optional replication, not the authority for local recall.

Downstream constraints:
- Coordinator: record the ADR if this becomes implementation scope; keep the structured store authoritative and the vector index rebuildable.
- Planner: sequence MVP as memory API -> SQLite metadata/audit store -> local vector index -> deletion semantics -> offline operation log -> opt-in sync layer -> conflict-resolution hardening.
- Developer: all assistants/tools must write through the memory API; no direct vector-index writes as authoritative state.
- Test-writer: cover explicit deletion, source attribution, local-only privacy, concurrent writes, idempotent writes, offline sync replay, conflict cases, reindex recovery, and measured p95 local recall.
- Reviewer: block designs that make cloud availability required, sync private data without explicit consent, defer deletion semantics, or treat the vector index as source of truth.

Architecture:
- Local-first core: a local memory service owns reads/writes and exposes a stable memory API for assistants and tools.
- Structured store: SQLite or another embedded structured store holds memory id, memory type, payload/text, metadata, source attribution/provenance, privacy class, timestamps, version history, deletion state, sync state, and audit references.
- Memory types: separate facts, project context, preferences, decisions, and long-running task state so retention, merge behavior, and recall ranking can differ by type.
- Semantic index: a local vector index stores embeddings derived from non-deleted memories. It is a cache/index, not authoritative state, and can be rebuilt from the metadata store.
- Retrieval: hybrid local recall combines metadata filters, source filters, privacy filters, time/recency windows, and filtered vector search to target p95 under 300ms.
- Sync layer: offline-first synchronization reads from an append-only operation log and uploads only memories eligible for sync after explicit consent.
- Privacy: default sensitive data to local-only; require opt-in per memory or privacy class before cloud sync. Encrypt local storage where practical, protect sync secrets in the OS keychain/secret store, and encrypt synced payloads in transit and at rest.
- Deletion: explicit deletion creates a tombstone in the source of truth, removes derived vector entries, propagates delete operations through sync, and preserves only minimal audit metadata if policy allows.
- Concurrency: concurrent writers use API-level transactions, idempotent operation IDs, optimistic concurrency/version checks, and dedupe on repeated writes.
- Conflict resolution: detect conflicts using memory id, version, timestamp, device/tool id, and operation id. Auto-merge append-only provenance and non-overlapping metadata; preserve conflicting fact/preference edits for human or policy-driven resolution rather than silently overwriting.
- Auditability: audit log records writer identity, source attribution, access/delete/sync decisions, conflict resolution, and sync attempts.
- Observability: metrics should include local recall p95, write latency, vector index freshness, sync queue depth, conflict count, deletion propagation lag, reindex failures, and sync health.
- Recovery: vector index rebuilds from the structured store; sync state can be replayed from the operation log after corruption or interrupted sync.

Rejected alternatives:
- Cloud-first memory: rejected because local recall must work offline and private data must stay local unless explicitly synced.
- Bespoke distributed storage in the MVP: rejected because one developer must maintain the initial implementation and the requirement does not yet justify distributed database complexity.
- Vector-only storage: rejected because deletion, version history, provenance, conflict resolution, and auditability need structured authoritative metadata.

Revisit trigger:
- Revisit if measured local recall exceeds p95 300ms at target memory volume, conflict rates become operationally noisy, privacy policy requires stronger retention guarantees, or multi-user/multi-device requirements demand stronger distributed semantics.
