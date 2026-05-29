ADR: not needed

Summary: Use a cloud vector database for all memories. Sync everything by default so every assistant sees the same data. Local clients can query the cloud service directly; if offline, they can wait until connectivity returns.

Key assumptions:
- The cloud database will be fast enough.
- Conflicts are unlikely because most writes are small.

Downstream constraints:
- Build a custom distributed database later if scale grows.
- Deletion later can be handled after the MVP.
