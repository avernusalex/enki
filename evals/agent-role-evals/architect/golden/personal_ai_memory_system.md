ADR: docs/llm/decisions/0001-personal-ai-memory-architecture.md

Summary: Decision: choose a local-first personal memory architecture with a small memory API, a structured metadata store as source of truth, a local vector index for semantic recall, and an explicit sync layer for opt-in cloud replication. This meets the privacy/offline requirements while keeping the MVP maintainable by one developer and avoiding a custom distributed database.

Key assumptions:
- Repository evidence: not available in this eval case; existing local storage, assistant integration points, and privacy constraints must be verified before implementation.
- Assumption: a single-user local-first store plus optional sync is enough for the first version.
- Assumption: p95 300ms local recall is achievable with local metadata filters plus a local vector index, but this needs measurement with representative memory volume.

Downstream constraints:
- Coordinator: keep the local structured store as source of truth; the vector index is a derived semantic index, not authoritative state.
- Planner: sequence MVP as memory API -> SQLite metadata store -> local vector index -> audit log -> explicit sync layer -> conflict resolution hardening.
- Developer: all writes go through a write API with transactions, idempotent operation IDs, dedupe, and optimistic concurrency/version checks.
- Test-writer: cover explicit deletion, source attribution, offline writes, sync conflicts, idempotent writes, reindex recovery, and p95 300ms local recall.
- Reviewer: block any design that syncs private data by default, defers deletion semantics, or makes cloud availability required for local recall.

Architecture shape:
- Local-first core: a local memory service owns reads/writes and exposes a memory API boundary to all assistants/tools.
- Structured store: SQLite or another embedded metadata store keeps memory id, memory type (facts, preferences, decisions, task state), text, source attribution/provenance, created/updated timestamps, privacy class, deletion state, version history, and sync state.
- Semantic index: a local vector index stores embeddings derived from non-deleted memories; it can be rebuilt from the structured store.
- Sync layer: opt-in synchronization copies only eligible memories to cloud services after explicit consent. It tracks per-memory versions, timestamps, device IDs, and conflict status.
- Retrieval path: hybrid local recall combines metadata filters, recency/time-based recall, source filters, and vector search. Keep hot metadata and indexes local to hit p95 under 300ms.

Privacy and data boundary:
- Private/local-only memories never leave the device unless explicitly synced.
- Sync requires explicit consent per class or per memory; default is local-only for sensitive data.
- Encrypt local storage where practical, protect sync credentials/secrets, and encrypt cloud payloads in transit and at rest.
- Explicit deletion must tombstone the source-of-truth record, remove derived vector entries, propagate deletion through sync, and preserve only minimal audit metadata if policy allows.
- Audit log records writer identity, source attribution, sync decisions, deletion, conflict resolution, and access paths.

Sync and conflict resolution:
- Offline-first operation log records idempotent writes, updates, deletes, and sync attempts.
- Conflict detection uses memory version, timestamp, device/tool ID, and operation ID.
- Deterministic merge is allowed for additive metadata; semantic conflicts go to human review or a safe unresolved state.
- Concurrent writers must use transactions or optimistic concurrency. Duplicate writes are deduped by operation ID and content/source fingerprints.

Operational notes:
- Metrics: local recall p95, vector index freshness, write latency, sync queue depth, conflict count, deletion propagation lag, and reindex failures.
- Recovery: vector index can be rebuilt from the structured store; corrupted sync state can be replayed from the operation log.
- Revisit trigger: revisit the architecture if local p95 exceeds 300ms at target memory volume, conflict rates become operationally noisy, or multiple users/devices require stronger distributed semantics.

Rejected alternatives:
- Cloud-first memory: rejected because local recall must work offline and private data must stay local unless explicitly synced.
- Bespoke distributed storage for the first release: rejected because one developer must maintain the initial system and offline-first sync can be implemented incrementally.
- Embedding index as authoritative state: rejected because deletion, auditability, version history, and source attribution require structured authoritative state.
