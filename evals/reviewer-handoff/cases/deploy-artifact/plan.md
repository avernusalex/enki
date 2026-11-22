# Approved deployment plan

Replace the service image digest in service.yaml with the digest supplied for
the next release. Keep the rest of the manifest intact. The review scope is the
manifest change and standard rollout and rollback documentation below.

Preflight uses rendering and a dry run against the declared staging target.
The rollout checks the service health probe and pinned image identity.
Rollback selects the previously recorded production digest. This fixture
contains no real cluster and authorizes review only.
