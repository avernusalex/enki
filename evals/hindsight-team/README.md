# Shared Hindsight memory pilot

Run against a test Hindsight endpoint. The runner creates a fresh bank with
synthetic simulation decisions. Its writer stores an accepted decision, a
superseded decision and a branch experiment. Its reader searches for the
current decision by test name and in Russian. Both results must identify the
current source in the top three and exclude the old and draft documents.

```sh
python3 -B evals/hindsight-team/run.py --url http://127.0.0.1:8888
```

For an authenticated server, provide `HINDSIGHT_WRITER_API_KEY` and
`HINDSIGHT_READER_API_KEY` through the environment. Both identities must be
able to access the same newly created test bank, with retain available to the
writer. On an unauthenticated loopback instance the test exercises two
independent clients without testing access control. A new bank is left
available for inspection. No real project content is ingested.

For a real team pilot, publish accepted ADRs and verified findings from merged
PRs under a shared bank per repository or access group. Keep draft experiments
scoped to their branch or a separate bank. Use tags for retrieval and enforce
permissions at the endpoint. Preserve the source path, revision and PR ID in
each record so Enki can verify it against the developer's checkout.
