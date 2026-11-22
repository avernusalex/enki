# External review fixtures

This extension adds 10 cases from each of four public benchmarks to the
Reviewer harness. The seven Enki-owned fixtures still run through the
existing comparisons. The external fixtures run through `compare-corpus`.

| Dataset | Selected references | Source scope |
|---|---|---|
| [Cross-Review Bench](https://github.com/lploc94/cross-review-bench) | Planted defects in six cases, plus two clean and two decoy cases | Full synthetic repository at the patched state |
| [Qodo PR-Review-Bench](https://huggingface.co/datasets/Qodo/PR-Review-Bench) | Functional findings, excluding repository rule-only findings | Full pinned patch and available changed files |
| [SWE-PRBench](https://huggingface.co/datasets/foundry-ai/swe-prbench) | Top-level, location-bearing review comments of at least 40 characters, filtered for common bot names | Dataset patch and available changed files at its recorded head |
| [GitHub ReviewBench](https://github.com/review-bench/ReviewBench) | True-positive correctness, reliability and performance findings introduced by the PR | Full pinned patch and available changed files |

[Selection](selection.json) records the 40 identifiers and upstream versions.
[Fixture lock](fixtures-lock.json) pins source references, patch checksums
and complete materialized fixture digests. Files come from their upstream
projects at preparation time. Benchmark answer keys are written separately
from the Reviewer fixture. Upstream tool instruction files are excluded
from the fixture file tree. Code and hidden tests are not executed.

## Reuse the archived suite

The default suite is [reviewer-external-40-v1](suites/reviewer-external-40-v1.json).
Its manifest contains two compressed object keys, their SHA-256 checksums,
and source revisions and attribution. Only metadata lives in Git. Pack and
extraction use the `zstd` command.

Run a dataset and grade it in separate steps:

```bash
python -B evals/reviewer-handoff/run.py compare-corpus "$runs/run-cross" \
  --dataset cross --repeats 1 --jobs 10
python -B evals/reviewer-handoff/external/score.py "$runs/run-cross" \
  cross "$runs/grades/cross.jsonl"
```

Omit `--dataset` to run all 40 cases, or set `--suite` on both commands to
select another manifest. Review resolves only the input object and scoring
resolves the answer object after checking the run's suite identity. The
run's `benchmark.json` records artifact hashes, Reviewer revisions, exact
prompt configuration hashes, model and effort. Within the review launch,
only the selected input fixture is copied into the working directory.
For isolation from answer files during adversarial evaluations, run review
and scoring under separate OS accounts or on separate workers.

The default artifact directory is `~/.local/share/enki/benchmarks/artifacts`.
Set `ENKI_BENCHMARK_ARTIFACT_STORE` to a mounted directory or HTTPS base URL
that serves the manifest's relative object keys. Scoring can use a different
location via `ENKI_BENCHMARK_ANSWERS_STORE`. The default cache directory is
`~/.cache/enki/benchmarks`, with an override in `ENKI_BENCHMARK_CACHE`.
Cache paths use archive hashes. Valid entries can be reused offline. Both
the archive and the extracted tree are verified on a cache miss. An
existing cache entry is verified on reuse.

## Prepare or package a suite

To reconstruct a suite from upstream, put the Cross-Review and GitHub ReviewBench checkouts under
`cross/` and `github/` in a scratch directory, using the commits in
`selection.json`. Download `git_code_review_bench_100_w_open_prs.jsonl` from
the pinned Qodo revision as `qodo.jsonl` and `dataset/prs.jsonl` from the
pinned SWE-PRBench revision as `swe.jsonl` in the same directory. From the
Enki repository root, use a signed-in Codex CLI and the project's Python
environment:

```bash
for dataset in cross qodo swe github; do
  python -B evals/reviewer-handoff/external/prepare.py "$dataset" "$sources" "$runs/fixtures"
  python -B evals/reviewer-handoff/run.py compare-corpus "$runs/run-$dataset" \
    --corpus "$runs/fixtures" --dataset "$dataset" --repeats 1 --jobs 10
  python -B evals/reviewer-handoff/external/score.py "$runs/fixtures" \
    "$runs/run-$dataset" "$dataset" "$runs/grades/$dataset.jsonl"
done
python -B evals/reviewer-handoff/external/summarize.py "$runs" --csv "$runs/results.csv"
```

To freeze the materialized inputs and answers in a local or mounted store:

```bash
python -B evals/reviewer-handoff/external/artifacts.py pack "$runs/fixtures" \
  --store "$artifact_directory" --version reviewer-external-40-v1 \
  --manifest evals/reviewer-handoff/external/suites/reviewer-external-40-v1.json
```

Keep both object keys when moving a suite to a shared store. Packing the
same version is idempotent for identical data and refuses a different
manifest at that version. A changed fixture selection gets a new suite
version. The benchmark dataset licenses in the manifest describe the
benchmark distributions. The original source repositories retain their
own attribution and license terms.

Each case gets the original Reviewer at high and the current Reviewer at
high and medium, all using the same model. The runner rotates the variant
order across cases and records elapsed time and native usage. The original
uses evidence references and its embedded instructions at Enki commit
`3d679b1`. The current variants use the installed implementation protocol
and the short-diff handoff where eligible. With the official test suites
and Enki boundary audit outside the external run, scores describe these
materialized fixtures.

A separate, arm-blind GPT-6.2 Astra judge matches each report to reference
findings by root cause and affected behavior. It also extracts the reported
verdict. Findings outside the reference list are left ungraded. The clean
and decoy Cross-Review cases provide a separate approval check. Time
and token cost cover Reviewer calls, including their tool reads.
