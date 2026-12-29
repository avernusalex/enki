# Reliability checks for 0.1.26 development

The comparison uses the working copy from the Python review and the same
inputs after the milestone 08 changes. Both include the milestone 07
Coordinator on top of `v0.1.25` (2ffc207). The actual 0.1.25 installer
is used separately to test the transition. These observations measure local
functions. The [earlier paired workflow study](results-0.1.26.md) measures
model behavior on a different revision.

## Local measurements

macOS, Python 3.14.10. Median elapsed time from three calls per case using
`time.perf_counter`. A separate call measures peak Python allocations using
`tracemalloc`. Inputs are prepared before timing. The measurements exclude
subprocess memory, resident set size, human waits and model execution.

| Operation | Before, ms | After, ms | Before, MiB | After, MiB |
|---|---:|---:|---:|---:|
| Inventory with one ignored 32 MiB file | 31.06 | 29.84 | 32.003 | 0.379 |
| Read 100 workflow events | 0.61 | 0.32 | 0.154 | 0.221 |
| Read 800 workflow events | 22.38 | 2.04 | 0.832 | 0.810 |
| Read 3,200 workflow events | 325.14 | 8.65 | 3.327 | 2.839 |
| Capture initial session window | 46.527 | 35.369 | 55.265 | 0.134 |
| Collect after appending 2,492 bytes | 45.920 | 0.264 | 55.279 | 0.135 |

The small journal now has a slightly higher allocation peak. The indexes
save work on long histories. Streaming reduces the peak for large files,
while the guard still reads the bytes to verify them. Reusing the audited
after-state saves a further inventory for source handoffs. Candidate checks
before recording a role and the subsequent snapshot still need independent
observations to catch intervening changes.

### Reproduction inputs

- Initialize an empty temporary Git repository, ignore `build.cache` and
  write 32 MiB of the byte `x` to it. Measure `boundaries.inventory`.
- Use `run_report.journal` on LF-separated JSON with 50, 400 or 1,600 pairs
  of developer invocations and completions, unique invocation and event IDs,
  coordinator parent and fixed timestamp. Include the same keys in each arm.
- For `run_report.baseline` and `collect`, use the synthetic root session
  fixtures in `tests/test_run_report.py`. Start with one response and
  16,000 message events, each with a 900-character ASCII text field, for a
  total of 15,457,225 bytes including the session header. Append a repeat of
  the old response, two copies of one new response and the completion.
  Both arms counted exactly 10 input and 4 output tokens once, including 3
  cached input tokens and 2 reasoning output tokens in those totals. These
  are fixture values. No live token or cost inference follows from them.

## Regression contracts

The unchanged product failed 42 checks. One control for decision export in
the Enki source repository passed. The original evaluation harness failed
14 checks. The final harness selection includes an additional successful
predecessor case. Review added six failing product cases for damaged helpers,
equivalent approval replays and Git snapshot consistency. It also exposed
eight failing harness cases. The next review exposed two failures in
approval and replay of a retained proposal without `--file`. Both project
suites then passed 33 tests. Replaying a file-backed approval still requires
its file. An equivalent task key or dependency order can differ.

The final harness selection passed 33 tests. Both pilot runners persist
an explicit cleanup error if a timed-out process group cannot be confirmed
stopped. In end-to-end runs, `--after-cases` blocks the dependent case if
the predecessor's reader reports a cleanup failure. Independent rounds in
planning-discovery can continue. In a local probe the group leader exited
on SIGTERM and a child ignored it. With
a 0.1-second timeout and 1.5-second grace, the group was gone after 1.71 s.

The native pilot now uses the CLI in its pinned checkout for setup and
binding. Its old `--enki` override selected a separate implementation and
has been removed. The native and end-to-end collectors export `source.json`
and keep complete events from transcripts with a truncated final record.

An additional Git probe changed one executable file of 27,262,976 bytes.
The captured blob matched the raw content and mode. Peak Python allocations
were 2,364,158 bytes. A temporary copy holds one changed file during verification.
Run the new tests together from the repository root.

```sh
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/src"
.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/test_reliability_*.py tests/test_sync_file.py
.venv/bin/python -B -m pytest -p no:cacheprovider -q tests/test_coordinator_scenarios.py tests/test_runtime.py tests/test_process_context.py
.venv/bin/python -B -m enki.standalone --check
```

The installer matrix needs the exact historical commit. In a shallow
checkout, set `ENKI_TEST_RELEASE_REPO` to an existing local repository that
contains it. The released script can copy its replacement during the first
pass but still omit both helpers. Complete the documented second pass with
the verified replacement. The upgraded lock, cached member bytes, installed
helper bytes and isolated context selection were checked locally. The
offline wheel and source build included all 22 package modules and excluded
evaluation, test and local runtime state. Package version changes remain
with the release owner.

## Coverage limits

- Language and path conventions come from the project ownership fixture.
  Git paths with brackets, both file/directory substitutions and the same
  candidate built by two public paths exercise that boundary.
- File locks and process groups were exercised on one POSIX host. PostgreSQL
  schema contents, Parquet batches, shutdown faults and provider responses
  use synthetic adapters. No live restore, production operations, SWE-bench
  or provider benchmark was run.
- The routing suite exercises all 13 variants of the nine commands using
  simulated receipts. A scripted pass cannot establish provider latency,
  host adoption or model quality.
